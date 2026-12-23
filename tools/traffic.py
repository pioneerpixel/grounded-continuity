#!/usr/bin/env python3
"""Weekly traffic report from Cloudflare Web Analytics. Standard library only.

Usage: python tools/traffic.py [--days 7] [--csv traffic.csv]

Needs CLOUDFLARE_API_TOKEN (Account Analytics: Read only) and CLOUDFLARE_ACCOUNT_ID.
"""
import argparse
import csv
import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.cloudflare.com/client/v4/graphql"
LIMIT = 10000
QUERY = """
query($account:String!,$host:String!,$since:Time!,$until:Time!){
  viewer{accounts(filter:{accountTag:$account}){
    rumPageloadEventsAdaptiveGroups(limit:10000,orderBy:[count_DESC],
      filter:{datetime_geq:$since,datetime_leq:$until,bot:0,requestHost:$host}){
      count sum{visits} avg{sampleInterval}
      dimensions{date requestPath refererHost refererPath deviceType countryName}
    }}}}
"""
DIMENSIONS = ["date", "requestPath", "refererHost", "refererPath", "deviceType", "countryName"]
COLUMNS = DIMENSIONS + ["count", "visits", "sampleInterval"]

NO_REFERRER = "No referrer (typed, bookmarked, or opened from an app)"
# whole host names, without a leading "www."
AI_HOSTS = {"chatgpt.com": "ChatGPT", "copilot.microsoft.com": "Copilot", "perplexity.ai": "Perplexity",
            "claude.ai": "Claude", "gemini.google.com": "Gemini"}
SEARCH_HOSTS = [
    ("Google", r"google\.(com|[a-z]{2}|com?\.[a-z]{2})|.*googlequicksearchbox.*"),
    ("Bing", r"(cn\.)?bing\.com"),
    ("DuckDuckGo", r"((html|lite)\.)?duckduckgo\.com"),
    ("Yahoo", r"([a-z]{2}\.|r\.)?search\.yahoo\.com"),
    ("Ecosia", r"ecosia\.org"),
    ("Brave Search", r"search\.brave\.com"),
]
VIA = re.compile(r"/via/([^/]+)(/.*)")

SETUP = """Set both variables, then run this again.
  CLOUDFLARE_API_TOKEN   a token with only the Account Analytics: Read permission
                         (Cloudflare dashboard, My Profile, API Tokens, Create Custom Token)
  CLOUDFLARE_ACCOUNT_ID  the account ID shown in the Cloudflare dashboard
PowerShell:  $env:CLOUDFLARE_ACCOUNT_ID = "..."
bash:        export CLOUDFLARE_ACCOUNT_ID=...
Keep both out of the repository."""


class ReportError(Exception):
    pass


# ---------------------------------------------------------------- fetching

def windows(days: int, now: datetime) -> list[tuple[datetime, datetime]]:
    """The last `days` whole UTC days and today so far, at most 7 days each.

    Whole days, so that a date saved to the CSV is replaced by a fuller one, never a partial one.
    """
    now = now.replace(microsecond=0)
    start = now.replace(hour=0, minute=0, second=0) - timedelta(days=days)
    out = []
    while start <= now:
        end = start + timedelta(days=7)
        out.append((start, min(end - timedelta(seconds=1), now)))
        start = end
    return out


def post(token: str, payload: dict) -> dict:
    req = urllib.request.Request(API, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Authorization": f"Bearer {token}",
                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        raise ReportError(f"Cloudflare answered HTTP {exc.code}. Check the token and its permission.")
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise ReportError(f"could not read from Cloudflare: {exc}")


def flatten(group: dict) -> dict:
    row = {key: group["dimensions"].get(key) or "" for key in DIMENSIONS}
    row.update(count=group["count"], visits=group["sum"]["visits"],
               sampleInterval=group["avg"]["sampleInterval"])
    return row


def fetch(token: str, account: str, host: str, spans: list, send=post) -> list[dict]:
    rows = []
    for since, until in spans:
        variables = {"account": account, "host": host,
                     "since": f"{since:%Y-%m-%dT%H:%M:%SZ}", "until": f"{until:%Y-%m-%dT%H:%M:%SZ}"}
        answer = send(token, {"query": QUERY, "variables": variables})
        if answer.get("errors"):
            raise ReportError("Cloudflare refused the query: "
                              + "; ".join(str(e.get("message")) for e in answer["errors"]))
        accounts = answer["data"]["viewer"]["accounts"]
        if not accounts:
            raise ReportError("no such account. Check CLOUDFLARE_ACCOUNT_ID.")
        groups = accounts[0]["rumPageloadEventsAdaptiveGroups"]
        if len(groups) >= LIMIT:
            print(f"Warning: the week from {since:%Y-%m-%d} hit the {LIMIT}-row limit, so it is incomplete.",
                  file=sys.stderr)
        rows += [flatten(g) for g in groups]
    return rows


# ---------------------------------------------------------------- grouping

def split_via(path: str) -> tuple[str | None, str]:
    """('share-email', '/deadlines/x/') for a tagged path, else (None, path)."""
    m = VIA.fullmatch(path)
    return (m[1], m[2]) if m else (None, path)


def source_of(row: dict, host: str) -> str | None:
    """Where a visit started, or None if the view came from one of our own pages."""
    tag, _ = split_via(row["requestPath"])
    if tag:
        return tag
    referrer = row["refererHost"].lower()
    if referrer == host:
        return None
    if not referrer:
        return NO_REFERRER
    name = referrer.removeprefix("www.")
    if name in AI_HOSTS:  # before search, so that Gemini isn't counted as Google
        return f"AI assistant: {AI_HOSTS[name]}"
    for engine, pattern in SEARCH_HOSTS:
        if re.fullmatch(pattern, name):
            return f"Search: {engine}"
    return f"Other site: {referrer}"


def summarize(rows: list[dict], host: str) -> dict[str, Counter]:
    found = {key: Counter() for key in ("starts", "landings", "pages", "next", "devices", "countries")}
    for row in rows:
        _, page = split_via(row["requestPath"])
        source = source_of(row, host)
        if source and row["visits"]:
            found["starts"][source] += row["visits"]
            found["landings"][source, page] += row["visits"]
        found["pages"][page] += row["count"]
        if row["refererHost"].lower() == host:
            tag, before = split_via(row["refererPath"])
            found["next"][before + (f" (via {tag})" if tag else ""), page] += row["count"]
        found["devices"][row["deviceType"] or "unknown"] += row["count"]
        found["countries"][row["countryName"] or "unknown"] += row["count"]
    return found


def clean(value) -> str:
    """Paths and referrers come from visitors: keep control characters off the terminal."""
    return "".join(c if c.isprintable() else "?" for c in str(value))


def report(rows: list[dict], host: str, first: str, last: str) -> str:
    found = summarize(rows, host)
    out = [f"{host}, {first} to {last} (UTC days, the last one so far)",
           f"{sum(r['count'] for r in rows)} page views, {sum(r['visits'] for r in rows)} visits"]
    if any(r["sampleInterval"] > 1 for r in rows):
        out.append("Cloudflare sampled some of this data, so the figures are estimates.")

    def table(title: str, counts: Counter, label=lambda key: key) -> None:
        out.extend(["", title])
        if not counts:
            out.append("  none")
        for key, n in sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0]))):
            out.append(f"  {n:>6}  {clean(label(key))}")

    table("1. Where visits started (visits)", found["starts"])
    table("2. Which page each source brought people to (visits)",
          found["landings"], lambda k: f"{k[0]} -> {k[1]}")
    table("3. Pages read (page views)", found["pages"])
    table("4. What they opened next (page views)", found["next"], lambda k: f"{k[0]} -> {k[1]}")
    table("5. Device (page views)", found["devices"])
    table("   Country (page views)", found["countries"])
    out.extend(["", "Counts under about 30 are too small to compare."])
    return "\n".join(out)


# ---------------------------------------------------------------- the long-term record

def save_csv(path: Path, rows: list[dict]) -> None:
    """Add the rows, replacing any dates the file already holds."""
    kept = []
    if path.exists():
        with path.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames and reader.fieldnames != COLUMNS:
                raise ReportError(f"{path} is not a traffic CSV, so it was left alone")
            fresh = {r["date"] for r in rows}
            kept = [r for r in reader if r["date"] not in fresh]
    temp = path.with_name(path.name + ".tmp")
    with temp.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, COLUMNS)
        writer.writeheader()
        writer.writerows(sorted(kept + rows, key=lambda r: r["date"]))
    os.replace(temp, path)


# ---------------------------------------------------------------- command

def main(argv: list[str] | None = None, send=post, now: datetime | None = None) -> int:
    ap = argparse.ArgumentParser(description="Traffic report from Cloudflare Web Analytics.")
    ap.add_argument("--days", type=int, default=7, help="whole days before today to include (default: 7)")
    ap.add_argument("--csv", type=Path, help="also add the rows to this file, such as traffic.csv")
    args = ap.parse_args(argv)
    if args.days < 1:
        ap.error("--days must be 1 or more")
    token = os.environ.get("CLOUDFLARE_API_TOKEN")
    account = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    if not (token and account):
        print(SETUP, file=sys.stderr)
        return 1
    site = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
    host = urlsplit(site["base_url"]).hostname
    spans = windows(args.days, now or datetime.now(timezone.utc))
    try:
        rows = fetch(token, account, host, spans, send)
        print(report(rows, host, f"{spans[0][0]:%Y-%m-%d}", f"{spans[-1][1]:%Y-%m-%d}"))
        if args.csv:
            save_csv(args.csv, rows)
    except (ReportError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.exit(main())
