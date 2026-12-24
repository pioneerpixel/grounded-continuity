#!/usr/bin/env python3
"""Build the Grounded Continuity static site into dist/.

Usage: python build.py [--today YYYY-MM-DD] [--out PATH]

Loading, validation and date logic are plain functions so the tests and the
add-deadline skill reuse exactly the same rules (SPEC.md sections 3.5, 5.3).
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent
PACIFIC = ZoneInfo("America/Los_Angeles")
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
VENDOR_PAGE_MIN = 3
KIND_LABELS = {"stops_working": "Stops working", "support_ends": "Support ends"}


class BuildError(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("\n".join(errors))
        self.errors = errors


# ---------------------------------------------------------------- dates

def today_pacific() -> date:
    return datetime.now(PACIFIC).date()


def parse_day(s: str) -> date:
    """Strict YYYY-MM-DD -> date (ValueError if not a real calendar date)."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        raise ValueError(f"not YYYY-MM-DD: {s!r}")
    return date.fromisoformat(s)


def parse_flexible(s: str) -> date:
    """YYYY-MM-DD or YYYY-MM -> first day of that period."""
    if re.fullmatch(r"\d{4}-\d{2}", s):
        return date.fromisoformat(s + "-01")
    return parse_day(s)


def period_end(s: str) -> date:
    """Last calendar day covered by a day or month date string."""
    start = parse_flexible(s)
    if len(s) == 10:
        return start
    nxt = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return nxt - timedelta(days=1)


def is_passed(entry: dict, today: date) -> bool:
    return today > period_end(entry["date"])


def status_of(entry: dict, today: date) -> str:
    return "passed" if is_passed(entry, today) else "upcoming"


def fmt_day(d: date) -> str:
    return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"


def fmt_date(s: str, with_note: bool = False) -> str:
    d = parse_flexible(s)
    if len(s) == 10:
        return fmt_day(d)
    text = f"{MONTHS[d.month - 1]} {d.year}"
    return f"{text} (no exact day given)" if with_note else text


def time_tag(s: str, inner: str) -> str:
    return f'<time datetime="{esc(s)}">{inner}</time>'


def vendor_slug(vendor: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", vendor.lower()).strip("-")


def vendor_pages(entries: list[dict]) -> list[str]:
    """Vendors with enough entries for a page of their own; fewer would be too thin."""
    names = [e["vendor"] for e in entries]
    return sorted(v for v in set(names) if names.count(v) >= VENDOR_PAGE_MIN)


def fmt_clock(t: str) -> str:
    h, m, s = (int(x) for x in t.split(":"))
    suffix = "AM" if h < 12 else "PM"
    return f"{(h % 12) or 12}:{m:02d}:{s:02d} {suffix}"


def fmt_time_line(entry: dict, site: dict) -> str:
    """e.g. 9:00:00 AM Pacific time (March 3, 2027, 17:00:00 UTC)"""
    zone = entry["time_zone"]
    local = datetime.combine(parse_day(entry["date"]), dtime.fromisoformat(entry["time"]),
                             tzinfo=ZoneInfo(zone))
    utc = local.astimezone(timezone.utc)
    label = site["zone_labels"].get(zone, zone)
    return (f"{fmt_day(local.date())}, {fmt_clock(entry['time'])} {label} "
            f"({fmt_day(utc.date())}, {utc:%H:%M:%S} UTC)")


def sort_key(entry: dict):
    return (parse_flexible(entry["date"]), entry["title"])


def ordered(entries: list[dict], today: date) -> tuple[list[dict], list[dict]]:
    up = sorted((e for e in entries if not is_passed(e, today)), key=sort_key)
    gone = sorted((e for e in entries if is_passed(e, today)), key=lambda e: e["title"])
    gone.sort(key=lambda e: parse_flexible(e["date"]), reverse=True)
    return up, gone


# ---------------------------------------------------------------- proof

_MONTH = r"\b(" + "|".join(f"{m}|{m[:3]}" for m in MONTHS) + r"|Sept)\b\.?"
_MONTH_DAY = re.compile(_MONTH + r"\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b", re.I)
_DAY_MONTH = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MONTH + r",?\s+(\d{4})\b", re.I)
_MONTH_ONLY = re.compile(_MONTH + r",?\s+(?:of\s+)?(\d{4})\b", re.I)
_ISO_DAY = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_SLASHED = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_CLOCK = re.compile(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?(?:\s*([ap])\.?m\b)?", re.I)

# how a vendor's page names each zone a time may be listed in; add a zone here before using it
ZONE_WORDS = {"America/Los_Angeles": r"\b(?:P[SD]?T|Pacific)\b", "America/Denver": r"\b(?:M[SD]?T|Mountain)\b",
              "America/Chicago": r"\b(?:C[SD]?T|Central)\b", "America/New_York": r"\b(?:E[SD]?T|Eastern)\b",
              "UTC": r"\b(?:UTC|GMT)\b"}
CONFLICT_DAYS = 31  # two end dates this close are one deadline, given differently


def dates_in(text: str) -> set[str]:
    """Every date written in the text: YYYY-MM-DD, or YYYY-MM where it gives no day.

    A date such as 03/04/2027 can be read two ways, so it proves nothing and is left out.
    """
    def month(name: str) -> int:
        return next(i for i, m in enumerate(MONTHS, 1) if m[:3].lower() == name[:3].lower())

    found = {f"{m[3]}-{month(m[1]):02d}-{int(m[2]):02d}" for m in _MONTH_DAY.finditer(text)}
    found |= {f"{m[3]}-{month(m[2]):02d}-{int(m[1]):02d}" for m in _DAY_MONTH.finditer(text)}
    found |= {m[0] for m in _ISO_DAY.finditer(text)}
    for m in _SLASHED.finditer(text):
        a, b = int(m[1]), int(m[2])
        if a == b or max(a, b) > 12:
            mm, dd = (a, b) if a <= 12 else (b, a)
            found.add(f"{m[3]}-{mm:02d}-{dd:02d}")
    # "31 January 2027" also reads as "January 2027", which would hide that a day was given
    rest = _DAY_MONTH.sub(" ", _MONTH_DAY.sub(" ", text))
    return found | {f"{m[2]}-{month(m[1]):02d}" for m in _MONTH_ONLY.finditer(rest)}


def times_in(text: str) -> set[str]:
    """Every clock time written in the text, as HH:MM:SS."""
    found = set()
    for m in _CLOCK.finditer(text):
        hour = int(m[1])
        if m[4]:
            hour = hour % 12 + (12 if m[4].lower() == "p" else 0)
        found.add(f"{hour:02d}:{m[2]}:{m[3] or '00'}")
    return found


def proof_problems(entry: dict) -> list[str]:
    """What the entry states without a confirmed vendor quote that says it.

    Whether each quote is really on the vendor's page is checked by tools/check_quotes.py.
    """
    errs = []
    quotes: dict[str, list[str]] = {}
    for ev in entry["evidence"]:
        if ev["status"] == "CONFIRMED":
            # wording the vendor has replaced can date a change, but proves nothing about today
            quotes.setdefault("replaced" if ev.get("replaced") else ev["field"], []).append(ev["quote"])

    def said(find, *fields: str) -> set[str]:
        return set().union(*(find(q) for f in fields for q in quotes.get(f, [])))

    stated = ["date", "what_breaks"]
    stated += [f for f in ("time", "other_dates", "who_is_affected", "what_to_do", "changes") if entry[f]]
    errs += [f"{f} has no CONFIRMED quote in evidence" for f in stated if f not in quotes]

    if "date" in quotes and entry["date"] not in said(dates_in, "date"):
        errs.append(f"date {entry['date']} is not written in any CONFIRMED date quote")
    elif len(entry["date"]) == 10:
        listed = parse_day(entry["date"])
        others = {od["date"] for od in entry["other_dates"]}
        errs += [f"a date quote gives {d}, earlier than date {entry['date']}: list the earliest, or put it in other_dates"
                 for d in sorted(said(dates_in, "date") - others)
                 if len(d) == 10 and 0 < (listed - parse_day(d)).days <= CONFLICT_DAYS]
    if entry["time"] and "time" in quotes:
        zone = ZONE_WORDS.get(entry["time_zone"], r"(?!)")
        if not any(entry["time"] in times_in(q) and re.search(zone, q) for q in quotes["time"]):
            errs.append(f"time {entry['time']} {entry['time_zone']} is not written, time zone included, "
                        "in one CONFIRMED time quote")
    names = [n.strip() for n in re.split(r"[()]", entry["vendor"]) if n.strip()]
    if entry["what_to_do"] and not any(n in entry["what_to_do"] for n in names):
        errs.append(f"what_to_do doesn't name {entry['vendor']}, so it reads as our own advice")
    if "other_dates" in quotes:
        known = said(dates_in, "date", "other_dates")
        errs += [f"other_dates: {od['date']} is not written in any CONFIRMED date or other_dates quote"
                 for od in entry["other_dates"] if od["date"] not in known]
    if entry["date_as_stated"] and not any(
            entry["date_as_stated"].casefold() in q.casefold() for q in quotes.get("date", [])):
        errs.append(f"date_as_stated {entry['date_as_stated']!r} is not in any CONFIRMED date quote")

    # our own sentences may only mention dates that a quote, or the vendor's page, gives
    known = said(dates_in, *(f for f in quotes if f != "replaced")) | {entry["source_last_updated"]}
    known |= {ev["page_last_updated"] for ev in entry["evidence"]}
    known = {d for d in known if d}
    known |= {d[:7] for d in known}
    old = said(dates_in, "replaced")
    old |= {d[:7] for d in old}  # replaced wording: only the account of a change may repeat its dates
    ours = {k: entry.get(k) for k in ("title", "search_title", "summary", "date_note", "what_breaks",
                                      "who_is_affected", "what_to_do")}
    ours |= {f"other_dates[{i}].applies_to": od["applies_to"] for i, od in enumerate(entry["other_dates"])}
    ours |= {f"changes[{i}].summary": ch["summary"] for i, ch in enumerate(entry["changes"])}
    for name, text in ours.items():
        errs += [f"{name} mentions {d}, which no CONFIRMED quote gives"
                 for d in sorted(dates_in(text or "") - known - (old if name.startswith("changes") else set()))]
    return errs


# ---------------------------------------------------------------- loading and validation

def load_site(root: Path = ROOT) -> dict:
    return json.loads((root / "site.json").read_text(encoding="utf-8"))


def load_schema(root: Path = ROOT) -> dict:
    return json.loads((root / "schema" / "entry.schema.json").read_text(encoding="utf-8"))


def url_problem(url: str, site: dict) -> str | None:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host:
        return f"{url} is not an https:// URL"
    if not any(host == d or host.endswith("." + d) for d in site["vendor_domains"]):
        return f"{url} is not on a vendor domain listed in site.json"
    key = host + parts.path.lower()
    for pattern in site["excluded_url_patterns"]:
        if re.search(pattern, key):
            return f"{url} is a community or Q&A page, which is not an official vendor source"
    return None


def archive_problem(archive_url: str, url: str) -> str | None:
    """An archived copy must be of the quoted page itself (another locale of it is fine)."""
    def page(u: str) -> tuple:
        parts = urlsplit(u)
        return parts.hostname, re.sub(r"^/[a-z]{2}-[a-z]{2}(?=/)", "", parts.path), parts.query

    copied = archive_url.split("/", 5)[5]
    return None if page(copied) == page(url) else f"{archive_url} is not a copy of {url}"


def validate_entry(name: str, data, validator: Draft202012Validator, site: dict,
                   today: date) -> list[str]:
    """Return a list of problems for one entry (empty list = valid)."""
    errs: list[str] = []

    def bad(msg: str) -> None:
        errs.append(f"{name}: {msg}")

    if not isinstance(data, dict):
        return [f"{name}: top level must be a JSON object"]
    for e in sorted(validator.iter_errors(data), key=lambda e: list(map(str, e.absolute_path))):
        where = "/".join(map(str, e.absolute_path)) or "(entry)"
        bad(f"{where}: {e.message[:200]}")
    if errs:
        return errs

    if data["id"] != Path(name).stem:
        bad(f"id {data['id']!r} does not match the filename")

    def check_date(label: str, value: str | None, flexible: bool = False) -> date | None:
        if value is None:
            return None
        try:
            return parse_flexible(value) if flexible else parse_day(value)
        except ValueError:
            bad(f"{label} {value!r} is not a real calendar date")
            return None

    check_date("date", data["date"], flexible=True)
    for i, od in enumerate(data["other_dates"]):
        check_date(f"other_dates[{i}].date", od["date"], flexible=True)
    check_date("source_last_updated", data["source_last_updated"])

    if data["time_zone"] is not None:
        try:
            ZoneInfo(data["time_zone"])
        except (ZoneInfoNotFoundError, ValueError):
            bad(f"time_zone {data['time_zone']!r} is not a known time zone")

    lc = check_date("last_checked", data["last_checked"])
    if lc and lc > today:
        bad(f"last_checked {data['last_checked']} is later than the build date {today}")
    for i, ev in enumerate(data["evidence"]):
        ro = check_date(f"evidence[{i}].retrieved_on", ev["retrieved_on"])
        if ro and ro > today:
            bad(f"evidence[{i}].retrieved_on {ev['retrieved_on']} is later than the build date {today}")
        check_date(f"evidence[{i}].page_last_updated", ev["page_last_updated"])
        p = url_problem(ev["url"], site)
        if p:
            bad(f"evidence[{i}].url: {p}")
        if "archive_url" in ev:
            p = archive_problem(ev["archive_url"], ev["url"])
            if p:
                bad(f"evidence[{i}].archive_url: {p}")

    prev = None
    for i, ch in enumerate(data["changes"]):
        d = check_date(f"changes[{i}].changed_on", ch["changed_on"])
        if d and prev and d < prev:
            bad("changes are not in date order (oldest first)")
        prev = d or prev
        if ch["source_url"]:
            p = url_problem(ch["source_url"], site)
            if p:
                bad(f"changes[{i}].source_url: {p}")

    if data["source_url"]:
        p = url_problem(data["source_url"], site)
        if p:
            bad(f"source_url: {p}")
    for p in proof_problems(data):
        bad(p)
    return errs


def load_all(root: Path, today: date) -> tuple[list[dict], list[str]]:
    """Load and validate every entries/*.json. Returns (entries, errors)."""
    site = load_site(root)
    schema = load_schema(root)
    validator = Draft202012Validator(schema)
    entries: list[dict] = []
    errors: list[str] = []
    seen: dict[str, str] = {}
    for path in sorted((root / "entries").glob("*.json")):
        rel = f"entries/{path.name}"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"{rel}: not valid JSON ({exc})")
            continue
        problems = validate_entry(rel, data, validator, site, today)
        errors.extend(problems)
        if isinstance(data, dict) and isinstance(data.get("id"), str):
            if data["id"] in seen:
                errors.append(f"{rel}: id {data['id']!r} is also used by {seen[data['id']]}")
            seen[data["id"]] = rel
        if not problems:
            entries.append(data)
    return entries, errors


# ---------------------------------------------------------------- html helpers

def esc(s: str) -> str:
    return html.escape(s, quote=True)


def points(text: str) -> str:
    """One sentence per line, so a paragraph can be scanned."""
    found = [s.strip() for s in re.split(r'(?<=[.])\s+|(?<=[.]")\s+', text) if s.strip()]
    if len(found) == 1:
        return f"<p>{esc(found[0])}</p>"
    return '<ul class="points">' + "".join(f"<li>{esc(s)}</li>" for s in found) + "</ul>"


def charrefs(s: str) -> str:
    return "".join(f"&#{ord(c)};" for c in s)


def host_of(url: str) -> str:
    return urlsplit(url).hostname or url


def highlight_url(url: str, words: str) -> str:
    """Link that opens a page at these exact words, highlighted (a browser "text fragment").

    The browser reads the part after #:~:text= and never sends it to the vendor. If the
    words are gone, the page opens at the top as usual.
    """
    def enc(s: str) -> str:
        return quote(s, safe="").replace("-", "%2D")

    text = " ".join(words.split("...")[0].split()).strip(" |")
    text = re.sub(r"^\w+: ", "", text)  # a label such as "Warning:" is its own block on the page
    cells = [c.strip() for c in text.split("|")]
    parts = text.split()
    if len(cells) > 1:
        # a table row: match the dates that directly follow the row's first cell
        target = f"{enc(cells[0])}-,{enc(cells[1])}"
        if len(cells) > 2:
            target += f",{enc(cells[-1])}"
    elif len(parts) > 24 or (len(parts) > 8 and re.search(r"[:.\u2014] |\d [A-Z]", text)):
        # one match can't cross paragraphs, so long or multi-part quotes go from first words to last
        target = f"{enc(' '.join(parts[:4]))},{enc(' '.join(parts[-4:]))}"
    else:
        target = enc(text)
    return f"{url}{'' if '#' in url else '#'}:~:text={target}"


def first_sentence(text: str) -> str:
    return re.split(r"(?<=[.!?])\s", text.strip(), maxsplit=1)[0]


def kind_label(entry: dict) -> str:
    cls = "kind-stops" if entry["kind"] == "stops_working" else "kind-support"
    return f'<span class="kind {cls}">{KIND_LABELS[entry["kind"]]}</span>'


# ---------------------------------------------------------------- search

def abs_url(site: dict, path: str) -> str:
    """Every absolute URL comes from base_url, so a new domain is a one-line change."""
    return site["base_url"].rstrip("/") + path


def entry_path(entry: dict) -> str:
    return f"/deadlines/{entry['id']}/"


def page_paths(entries: list[dict]) -> list[str]:
    """Every page the build writes, apart from the 404."""
    return (["/"] + [entry_path(e) for e in entries]
            + [f"/vendors/{vendor_slug(v)}/" for v in vendor_pages(entries)] + ["/about/"])


def entry_name(e: dict) -> str:
    return e.get("search_title") or e["title"]


def entry_summary(e: dict) -> str:
    return e.get("summary") or first_sentence(e["what_breaks"])


def entry_title(site: dict, e: dict) -> str:
    """The date comes from the data, so the title can't drift from it."""
    if e.get("search_title"):
        return f"{e['search_title']}: {fmt_date(e['date'])}"
    return f"{e['title']} | {site['name']}"


def entry_description(e: dict) -> str:
    if e.get("summary"):
        return f"{fmt_date(e['date'])}. {e['summary']}"
    return first_sentence(e["what_breaks"])


def lastmod(entry: dict) -> str | None:
    """When the entry's content last changed, from its own data, never the build date."""
    days = [ev["retrieved_on"] for ev in entry["evidence"]]
    days += [ch["changed_on"] for ch in entry["changes"]]
    return max(days, default=None)


def latest_mod(entries: list[dict]) -> str | None:
    return max(filter(None, map(lastmod, entries)), default=None)


def source_urls(entry: dict) -> list[str]:
    urls = [entry["source_url"]]
    urls += [ev["url"] for ev in entry["evidence"]]
    urls += [ch["source_url"] for ch in entry["changes"]]
    return list(dict.fromkeys(u for u in urls if u))


def json_ld(graph: list[dict]) -> str:
    text = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False)
    text = text.replace("<", "\\u003c")  # nothing inside can close the script element
    return f'<script type="application/ld+json">{text}</script>'


def breadcrumbs(site: dict, e: dict) -> list[tuple[str, str | None]]:
    """(name, path) pairs; the last one is the page itself and has no path."""
    crumbs: list[tuple[str, str | None]] = [("All deadlines", "/")]
    if e["vendor"] in site.get("vendor_pages", []):
        crumbs.append((e["vendor"], f"/vendors/{vendor_slug(e['vendor'])}/"))
    crumbs.append((entry_name(e), None))
    return crumbs


def home_ld(site: dict, entries: list[dict]) -> str:
    home = abs_url(site, "/")
    dataset = {
        "@type": "Dataset",
        "name": f"{site['name']} deadlines",
        "description": site["home_description"],
        "url": home,
        "creator": {"@type": "Organization", "name": site["name"], "url": home},
        "distribution": {"@type": "DataDownload", "encodingFormat": "application/json",
                         "contentUrl": abs_url(site, "/deadlines.json")},
    }
    if latest_mod(entries):
        dataset["dateModified"] = latest_mod(entries)
    if site["data_license_url"]:
        dataset["license"] = site["data_license_url"]
    return json_ld([{"@type": "WebSite", "name": site["name"], "url": home,
                     "description": site["home_description"]}, dataset])


def entry_ld(site: dict, e: dict) -> str:
    url = abs_url(site, entry_path(e))
    crumbs = [(name, abs_url(site, path or entry_path(e))) for name, path in breadcrumbs(site, e)]
    page = {"@type": "WebPage", "name": entry_title(site, e), "url": url,
            "description": entry_description(e), "citation": source_urls(e)}
    if lastmod(e):
        page["dateModified"] = lastmod(e)
    return json_ld([
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i, "name": name, "item": item}
            for i, (name, item) in enumerate(crumbs, 1)]},
        page])


def head_tags(site: dict, title: str, description: str, path: str | None, og_type: str) -> str:
    """Canonical, Open Graph and icon tags. path=None means the page is not to be indexed."""
    tags = [f'<title>{esc(title)}</title>',
            f'<meta name="description" content="{esc(description)}">']
    if path is None:
        tags.append('<meta name="robots" content="noindex">')
    else:
        tags.append(f'<link rel="canonical" href="{esc(abs_url(site, path))}">')
    og = [("og:site_name", site["name"]), ("og:title", title),
          ("og:description", description), ("og:type", og_type),
          ("og:image", abs_url(site, "/og.png")),
          ("og:image:width", "1200"), ("og:image:height", "630"),
          ("og:image:alt", f"{site['name']}: {site['home_heading']}")]
    if path is not None:
        og.append(("og:url", abs_url(site, path)))
    tags += [f'<meta property="{k}" content="{esc(v)}">' for k, v in og]
    tags += ['<meta name="twitter:card" content="summary_large_image">',
             '<meta name="color-scheme" content="light dark">']
    for engine, meta in (("google", "google-site-verification"), ("bing", "msvalidate.01")):
        if site["verification"].get(engine):
            tags.append(f'<meta name="{meta}" content="{esc(site["verification"][engine])}">')
    tags += [f'<link rel="alternate" type="application/atom+xml" title="{esc(site["name"])}" href="/feed.xml">',
             '<link rel="icon" href="/favicon.ico" sizes="48x48">',
             '<link rel="apple-touch-icon" href="/apple-touch-icon.png">']
    return "\n".join(tags)


def render_sitemap(site: dict, pages: list[tuple[str, str | None]]) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path, mod in pages:
        stamp = f"<lastmod>{mod}</lastmod>" if mod else ""
        out.append(f"<url><loc>{esc(abs_url(site, path))}</loc>{stamp}</url>")
    out.append("</urlset>")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- links from elsewhere

def tagged_url(site: dict, path: str, source: str, medium: str, campaign: str) -> str:
    """A link into the site from elsewhere. Cloudflare records the path; other tools read the UTMs."""
    for value in (source, medium, campaign):
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", value):
            raise ValueError(f"use lowercase letters, digits and hyphens: {value!r}")
    if not (path.startswith("/") and path.endswith("/")):
        raise ValueError(f"path must start and end with /: {path!r}")
    query = f"utm_source={source}&utm_medium={medium}&utm_campaign={campaign}"
    return abs_url(site, f"/via/{source}{path}?{query}")


def mail_href(address: str, subject: str, body: str) -> str:
    """A ready-made email, as an attribute value. Only "mailto:" and the address are obscured."""
    query = f"?subject={quote(subject, safe='')}&body={quote(body, safe='')}"
    return charrefs("mailto:" + address) + esc(query)


def share_href(site: dict, e: dict) -> str:
    link = tagged_url(site, entry_path(e), "share-email", "email", "site-links")
    body = f"{fmt_date(e['date'], with_note=True)}\r\n\r\n{entry_summary(e)}\r\n\r\n{link}"
    return mail_href("", e["title"], body)


def corrections_line(site: dict, name: str | None = None, path: str | None = None) -> str:
    """Without a page (the 404) the link is the bare address."""
    email = site["email"]
    if path is None:
        href = charrefs("mailto:" + email)
    else:
        # untagged: the one who opens this link is the owner
        href = mail_href(email, f"Correction: {name}", f"Page: {abs_url(site, path)}\r\n\r\n")
    mail = f'<a href="{href}">{charrefs(email)}</a>'
    return esc(site["corrections"]).replace("{email}", mail)


def site_nav(site: dict, path: str | None) -> str:
    links = [("All deadlines", "/")]
    links += [(v, f"/vendors/{vendor_slug(v)}/") for v in site.get("vendor_pages", [])]
    links.append(("About", "/about/"))
    items = ""
    for name, href in links:
        current = ' aria-current="page"' if href == path else ""
        items += f'<li><a href="{href}"{current}>{esc(name)}</a></li>'
    return f'<nav aria-label="Main"><ul>{items}</ul></nav>'


def shell(site: dict, today: date, title: str, description: str, body: str,
          path: str | None = None, og_type: str = "website", ld: str = "",
          name: str | None = None) -> str:
    plain_url = f'\n<p class="print-url">{esc(abs_url(site, path))}</p>' if path else ""
    history = f'<a href="{esc(site["repo_url"])}/commits/main">full history</a>'
    about = esc(site["about"]).replace("full history", history)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{head_tags(site, title, description, path, og_type)}
<link rel="stylesheet" href="/style.css">{ld and chr(10) + ld}
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<header class="site-header">
<p class="site-name"><a href="/">{esc(site["name"])}</a></p>
{site_nav(site, path)}
</header>
<main id="main">
{body}
</main>
<footer class="site-footer">
<p>{esc(site["tagline"])}</p>
<p>{esc(site["disclaimer"])}</p>
<p>{about}</p>
<p>{corrections_line(site, name, path)}</p>
<p>Data: <a href="/deadlines.json">deadlines.json</a></p>
<p><a href="/feed.xml">Atom feed</a></p>
<p>Page last built on {fmt_day(today)}.</p>{plain_url}
</footer>
</body>
</html>
"""


# ---------------------------------------------------------------- pages

def row_date(e: dict, passed: bool) -> str:
    """The large date beside a row. Upcoming rows sit under a month heading that gives the year."""
    d = parse_flexible(e["date"])
    month = MONTHS[d.month - 1]
    if len(e["date"]) == 10:
        inner = f'<span class="month">{month[:3]}</span> <span class="day">{d.day}</span>'
    else:
        inner = f'<span class="whole">{month}</span> <span class="note">no exact day given</span>'
    if passed:
        inner += f' <span class="note">{d.year}</span>'
    return f'<p class="date">{time_tag(e["date"], inner)}</p>'


def home_row(e: dict, today: date) -> str:
    out = [f'<li data-id="{esc(e["id"])}" data-sort-date="{parse_flexible(e["date"]).isoformat()}" '
           f'data-status="{status_of(e, today)}">',
           row_date(e, is_passed(e, today)),
           '<div class="what">',
           f'<h3><a href="{esc(entry_path(e))}">{esc(e["title"])}</a></h3>',
           f'<p class="summary">{esc(e.get("summary") or first_sentence(e["what_breaks"]))}</p>']
    facts = f'{kind_label(e)} <span class="vendor">{esc(e["vendor"])}</span>'
    n = len(e["other_dates"])
    if n:
        facts += f' <span class="more">+ {n} other date{"s" if n > 1 else ""}</span>'
    if e["source_url"] is None:
        facts += ' <span class="tag" data-missing="source">Source not yet added</span>'
    out.append(f'<p class="facts">{facts}</p>')
    if e["changes"]:
        out.append(f'<p class="changed">Changed {esc(fmt_day(parse_day(e["changes"][-1]["changed_on"])))}</p>')
    out.append("</div>\n</li>")
    return "\n".join(out)


def month_groups(entries: list[dict]) -> list[tuple[date, list[dict]]]:
    groups: dict[date, list[dict]] = {}
    for e in entries:
        groups.setdefault(parse_flexible(e["date"]).replace(day=1), []).append(e)
    return list(groups.items())


def deadline_lists(entries: list[dict], today: date) -> str:
    """Jump links, then upcoming deadlines by month, then the ones already passed."""
    up, gone = ordered(entries, today)

    def rows(items: list[dict]) -> str:
        return '<ol class="deadlines">\n' + "\n".join(home_row(e, today) for e in items) + "\n</ol>"

    jumps, sections, year = [], [], None
    for month, items in month_groups(up):
        name = MONTHS[month.month - 1]
        anchor = f"m-{month:%Y-%m}"
        short = name[:3] if month.year == year else f"{name[:3]} {month.year}"
        year = month.year
        jumps.append(f'<li><a href="#{anchor}">{short}</a></li>')
        sections.append(f'<section>\n<h2 id="{anchor}">{name} {month.year}</h2>\n{rows(items)}\n</section>')
    if not up:
        sections.append('<section>\n<h2>Upcoming</h2>\n<p class="none">None right now.</p>\n</section>')
    passed = rows(gone) if gone else '<p class="none">None right now.</p>'
    sections.append(f'<section>\n<h2 id="passed">Already passed</h2>\n{passed}\n</section>')
    nav = f'<nav class="jump" aria-label="Months"><ul>{"".join(jumps)}</ul></nav>\n' if jumps else ""
    return nav + "\n".join(sections)


def render_home(site: dict, entries: list[dict], today: date) -> str:
    body = (f'<h1>{esc(site["home_heading"])}</h1>\n'
            f'<p class="intro">{esc(site["home_intro"])}</p>\n'
            + deadline_lists(entries, today)
            + "\n" + follow_section(site))
    return shell(site, today, site["home_title"], site["home_description"], body,
                 path="/", ld=home_ld(site, entries), name=site["home_heading"])


def follow_section(site: dict) -> str:
    address = abs_url(site, "/deadlines.ics")
    webcal = "webcal://" + address.split("://", 1)[1]
    return f"""<section class="follow">
<h2>Calendar and feed</h2>
<p><a href="{esc(webcal)}">Subscribe to the calendar</a></p>
<p>Or paste this address into a calendar app:<br><span class="address">{esc(address)}</span></p>
<p><a href="/feed.xml">Atom feed</a></p>
</section>"""


def render_vendor(site: dict, vendor: str, entries: list[dict], today: date) -> str:
    title = f"{vendor} shutdown and end-of-support dates"
    description = (f"Dates when {vendor} shuts something down or ends support, "
                   f"each linked to {vendor}'s own notice.")
    body = (f'<h1>{esc(title)}</h1>\n<p class="intro">{esc(description)}</p>\n'
            + deadline_lists(entries, today))
    return shell(site, today, title, description, body, path=f"/vendors/{vendor_slug(vendor)}/",
                 name=title)


def render_about(site: dict, today: date) -> str:
    history = f'<a href="{esc(site["repo_url"])}/commits/main">public change history</a>'
    body = f"""<h1>About this list</h1>
<h2>What this is</h2>
<p>{esc(site["name"])} is a free list of upcoming tech deadlines for small offices with no IT person, such as law, accounting, title, real estate and dental offices. Each entry is something a vendor is retiring or changing: it stops working, or its support ends.</p>
<p>{esc(site["disclaimer"])}</p>
<h2>How an entry gets on the list</h2>
<ul>
<li>The date comes from the vendor's own page. News articles, blogs, community forums and Q&amp;A pages don't count.</li>
<li>The vendor's exact words are stored with the entry, with the page's address and the date we read it.</li>
<li>Each entry with a source shows the date it was last checked against the vendor's page.</li>
<li>Where the vendor's own pages give different dates, we list the earliest and say so.</li>
<li>A fact we haven't found on a vendor page is left blank, not guessed.</li>
</ul>
<h2>What the two labels mean</h2>
<dl class="labels-key">
<dt><span class="kind kind-stops">{KIND_LABELS["stops_working"]}</span></dt>
<dd>The vendor says something stops working or is removed.</dd>
<dt><span class="kind kind-support">{KIND_LABELS["support_ends"]}</span></dt>
<dd>The vendor says updates, security fixes or support stop. The product keeps running.</dd>
</dl>
<h2>How page views are counted</h2>
<p>Cloudflare Web Analytics counts page views. It sets no cookies. It shows which pages are read, which sites link here, and whether a visit came through one of our own tagged links, such as the calendar, the feed or a shared email. It does not show who you are.</p>
<h2>Corrections</h2>
<p>{corrections_line(site, "About this list", "/about/")}</p>
<h2>Data files</h2>
<ul>
<li><a href="/deadlines.json">deadlines.json</a>: every entry, with its quotes and sources.</li>
<li><a href="/schema/entry.schema.json">entry.schema.json</a>: the format of an entry.</li>
<li>Every change to an entry is in the {history}.</li>
</ul>"""
    return shell(site, today, f"About this list | {site['name']}",
                 f"How an entry gets on the {site['name']} list, what the two labels mean, "
                 "how page views are counted and where the data files are.",
                 body, path="/about/", name="About this list")


def key_facts(e: dict, today: date, site: dict) -> str:
    def row(term: str, value: str, attrs: str = "") -> str:
        return f"<div{attrs}><dt>{term}</dt><dd>{value}</dd></div>"

    shown = esc(fmt_date(e["date"]))
    if len(e["date"]) == 7:
        shown += ' <span class="note">(no exact day given)</span>'
    when = time_tag(e["date"], shown)
    if is_passed(e, today):
        when += '<p class="passed-note">This date has passed.</p>'
    rows = [row("Date", when, ' class="when"')]
    if e["time"]:
        rows.append(row("Time", esc(fmt_time_line(e, site))))
    rows.append(row("Kind", kind_label(e)))
    rows.append(row("Product", esc(e["product"])))
    if e["source_url"]:
        text = e["source_title"] or f"Vendor notice on {host_of(e['source_url'])}"
        notice = f'<a class="notice" href="{esc(e["source_url"])}">{esc(text)}</a>'
        if e["source_last_updated"]:
            notice += (f'<p class="updated">Vendor page last updated '
                       f'{esc(fmt_day(parse_day(e["source_last_updated"])))}</p>')
    else:
        notice = ('<p class="missing" data-missing="source"><strong>Source link not yet added.</strong> '
                  "This entry has not been linked to the vendor's notice yet.</p>")
    rows.append(row("Vendor notice", notice, ' id="source"'))
    if e["other_dates"]:
        items = "".join(f'<li>{time_tag(od["date"], esc(fmt_date(od["date"])))}: {esc(od["applies_to"])}</li>'
                        for od in e["other_dates"])
        rows.append(row("Other dates", f"<ul>{items}</ul>"))
    if e["source_url"] and e["last_checked"]:
        rows.append(row("Last checked", esc(fmt_day(parse_day(e["last_checked"])))))
    return '<dl class="key-facts">\n' + "\n".join(rows) + "\n</dl>"


def site_label(url: str) -> str:
    return host_of(url).removeprefix("www.")


def archived_copy(ev: dict) -> str:
    stamp = ev["archive_url"].split("/")[4]
    day = fmt_day(date(int(stamp[:4]), int(stamp[4:6]), int(stamp[6:8])))
    return f'<a href="{esc(highlight_url(ev["archive_url"], ev["quote"]))}">Archived copy from {day}</a>'


def proof(e: dict, *fields: str) -> str:
    """The vendor's words behind one part of the page.

    A link straight to the words on the vendor's page, then every quote, folded away.
    """
    by_url: dict[str, dict[str, dict]] = {}
    for ev in e["evidence"]:
        if ev["field"] in fields:
            by_url.setdefault(ev["url"], {}).setdefault(ev["quote"], ev)
    if not by_url:
        return ""
    first = next(ev for quotes in by_url.values() for ev in quotes.values() if not ev.get("replaced"))
    see = (f'<a href="{esc(highlight_url(first["url"], first["quote"]))}">'
           f'See it on {esc(site_label(first["url"]))}</a>')
    if "archive_url" in first:
        see += f' <a class="copy" href="{esc(highlight_url(first["archive_url"], first["quote"]))}">Archived copy</a>'
    out = [f'<p class="see">{see}</p>']
    n = sum(map(len, by_url.values()))
    out.append(f'<details><summary>{"Read the quote" if n == 1 else f"Read all {n} quotes"} here</summary>')
    for url, quotes in by_url.items():
        items = list(quotes.values())
        for ev in items:
            reading = ('<p class="reading">(our reading, not a direct statement)</p>'
                       if ev["status"] == "INFERRED" else "")
            words = f'<a href="{esc(highlight_url(url, ev["quote"]))}">{esc(ev["quote"])}</a>'
            if ev.get("replaced"):  # a link to the page would find nothing
                words = esc(ev["quote"])
                reading = f'<p class="reading">Earlier wording, since changed. {archived_copy(ev)}</p>'
            out.append(f'<blockquote><p>{words}</p></blockquote>{reading}')

        def days(key: str) -> str:
            found = sorted({ev[key] for ev in items if ev[key]})
            return " and ".join(fmt_day(parse_day(d)) for d in found)

        label = e["source_title"] if (e["source_title"] and url == e["source_url"]) else site_label(url)
        updated = days("page_last_updated")
        cite = f'From {esc(label)}, {f"page last updated {updated}, " if updated else ""}read {days("retrieved_on")}.'
        kept = next((ev for ev in items if "archive_url" in ev and not ev.get("replaced")), None)
        if kept:
            cite += f" {archived_copy(kept)}"
        out.append(f'<p class="cite">{cite}<span class="print-url">{esc(url)}</span></p>')
    out.append("</details>")
    return "\n".join(out)


def onward_links(e: dict, entries: list[dict], today: date) -> str:
    def link(other: dict) -> str:
        return (f'<a href="{esc(entry_path(other))}">'
                f'<span class="when">{esc(fmt_date(other["date"]))}</span> {esc(other["title"])}</a>')

    out = []
    up, _ = ordered(entries, today)
    more = [o for o in up if o["vendor"] == e["vendor"] and o["id"] != e["id"]][:3]
    if more:
        items = "".join(f"<li>{link(o)}</li>" for o in more)
        out.append(f'<section class="more-from">\n<h2>More from {esc(e["vendor"])}</h2>\n'
                   f"<ul>{items}</ul>\n</section>")
    by_date = sorted(entries, key=sort_key)
    i = next(n for n, o in enumerate(by_date) if o["id"] == e["id"])
    steps = []
    for label, j in (("Previous deadline", i - 1), ("Next deadline", i + 1)):
        if 0 <= j < len(by_date):
            steps.append(f'<li><span class="step">{label}</span> {link(by_date[j])}</li>')
    if steps:
        out.append('<nav class="steps" aria-label="Previous and next deadline">'
                   f'<ul>{"".join(steps)}</ul></nav>')
    return "\n".join(out)


def actions_row(site: dict, e: dict, today: date) -> str:
    links = []
    days = [e["date"]] + [od["date"] for od in e["other_dates"]]
    if any(period_end(d) >= today for d in days):
        links.append(f'<a href="{esc(entry_path(e))}deadline.ics">Add to calendar</a>')
    links.append(f'<a href="{share_href(site, e)}">Email this to whoever manages your computers</a>')
    return f'<p class="actions">{" ".join(links)}</p>'


def render_entry(site: dict, e: dict, entries: list[dict], today: date) -> str:
    crumbs = "".join(
        f'<li><a href="{esc(path)}">{esc(name)}</a></li>' if path
        else f'<li aria-current="page">{esc(name)}</li>'
        for name, path in breadcrumbs(site, e))
    parts = [f'<nav class="breadcrumb" aria-label="Breadcrumb"><ol>{crumbs}</ol></nav>',
             f'<h1>{esc(e["title"])}</h1>']
    if e.get("summary"):
        parts.append(f'<p class="lead">{esc(e["summary"])}</p>')
    parts.append(key_facts(e, today, site))
    parts.append(actions_row(site, e, today))

    # changes
    for i, ch in enumerate(e["changes"]):
        link = (f'<a href="{esc(ch["source_url"])}">Vendor page ({esc(site_label(ch["source_url"]))})</a>'
                if ch["source_url"] else "(source link not yet added)")
        words = proof(e, "changes") if i == len(e["changes"]) - 1 else ""
        parts.append('<div class="change">\n'
                     f'<p><strong>Changed on {esc(fmt_day(parse_day(ch["changed_on"])))}:</strong> {esc(ch["summary"])}</p>\n'
                     f'{words or f"<p>{link}</p>"}\n</div>')

    # facts, each with the vendor's words behind it
    pending_who = ('<p class="pending"><em>Not yet summarized. See the '
                   '<a href="#source">vendor\'s notice</a>.</em></p>')
    pending_do = ('<p class="pending"><em>See the <a href="#source">vendor\'s notice</a> '
                  'for the steps it recommends.</em></p>')
    for heading, field, pending in (("What changes", "what_breaks", ""),
                                    ("Who this affects", "who_is_affected", pending_who),
                                    ("What the vendor says to do", "what_to_do", pending_do)):
        parts.append(f"<h2>{heading}</h2>\n{points(e[field]) if e[field] else pending}\n{proof(e, field)}")
    parts.append(f'<p class="ask-it">{esc(site["ask_it_line"])}</p>')

    dates = []
    if e["date_as_stated"]:
        if e["source_url"]:
            dates.append(f'<p>{esc(e["vendor"])} says: "{esc(e["date_as_stated"])}"</p>')
        else:
            dates.append(f'<p>Listed as "{esc(e["date_as_stated"])}" (not yet confirmed on a vendor page).</p>')
    if e["date_note"]:
        dates.append(points(e["date_note"]))
    dates.append(proof(e, "date", "time", "other_dates"))
    if any(dates):
        parts.append("<h2>Where the dates come from</h2>\n" + "\n".join(filter(None, dates)))
    parts.append(onward_links(e, entries, today))

    return shell(site, today, entry_title(site, e), entry_description(e), "\n".join(parts),
                 path=entry_path(e), og_type="article", ld=entry_ld(site, e), name=entry_name(e))


def render_404(site: dict, today: date) -> str:
    body = ('<h1>That page isn\'t here.</h1>\n'
            '<p class="back"><a href="/">&larr; All deadlines</a></p>')
    return shell(site, today, f"Page not found | {site['name']}", "That page isn't here.", body)


# ---------------------------------------------------------------- calendar

def ics_text(s: str) -> str:
    for old, new in (("\\", "\\\\"), (";", "\\;"), (",", "\\,"), ("\r\n", "\\n"), ("\n", "\\n")):
        s = s.replace(old, new)
    return s


def ics_fold(line: str) -> str:
    """Lines of 75 octets at most; a character is never split."""
    out, chunk, size = [], "", 0
    for char in line:
        n = len(char.encode("utf-8"))
        if size + n > 75:
            out.append(chunk)
            chunk, size = " ", 1
        chunk += char
        size += n
    return "\r\n".join(out + [chunk])


def calendar_events(site: dict, e: dict, source: str, today: date, remind: bool) -> list[tuple[str, list[str]]]:
    """(UID, lines) for the main date and each other date of one entry."""
    link = tagged_url(site, entry_path(e), source, "calendar", "site-links")
    stamp = parse_day(lastmod(e)) if lastmod(e) else today
    dates = [("main", e["date"], e["title"], e["time"])]
    dates += [(od["date"], od["date"], f"{e['product']}: {od['applies_to']}", None) for od in e["other_dates"]]
    events = []
    for key, value, title, at in dates:
        start = parse_flexible(value)
        if len(value) == 7:
            title += f" ({fmt_date(value)}, no exact day given)"
        notes = [entry_summary(e)]
        if at:
            notes.append(fmt_time_line(e, site))
        if e["source_url"]:
            notes.append(f"Vendor notice: {e['source_url']}")
        notes.append(link)
        uid = f"{e['id']}-{key}@grounded-continuity"
        lines = ["BEGIN:VEVENT",
                 f"UID:{uid}",
                 f"DTSTAMP:{stamp:%Y%m%d}T000000Z",
                 f"SEQUENCE:{len(e['changes'])}",
                 f"DTSTART;VALUE=DATE:{start:%Y%m%d}",
                 f"DTEND;VALUE=DATE:{start + timedelta(days=1):%Y%m%d}",
                 f"SUMMARY:{ics_text(title)}",
                 f"DESCRIPTION:{ics_text(chr(10).join(notes))}",
                 "TRANSP:TRANSPARENT"]
        # 9 AM, 14 days before; a reminder already past can show up as overdue on import
        if remind and start - timedelta(days=14) > today:
            lines += ["BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{ics_text(title)}",
                      "TRIGGER:-P13DT15H", "END:VALARM"]
        events.append((uid, lines + ["END:VEVENT"]))
    return events


def render_calendar(events: list[tuple[str, list[str]]], name: str | None = None) -> str:
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Grounded Continuity//Deadlines//EN",
             "CALSCALE:GREGORIAN"]
    if name:
        lines += [f"X-WR-CALNAME:{ics_text(name)}", "REFRESH-INTERVAL;VALUE=DURATION:P1D"]
    lines += [line for _, event in events for line in event]
    lines.append("END:VCALENDAR")
    return "".join(ics_fold(line) + "\r\n" for line in lines)


def calendar_uid_errors(site: dict, entries: list[dict], today: date) -> list[str]:
    seen: set[str] = set()
    errors = []
    for e in entries:
        for uid, _ in calendar_events(site, e, "calendar-feed", today, False):
            if uid in seen:
                errors.append(f"entries/{e['id']}.json: two calendar events share the UID {uid}")
            seen.add(uid)
    return errors


# ---------------------------------------------------------------- feed

def render_feed(site: dict, entries: list[dict], today: date) -> str:
    def stamp(day: str | None) -> str:
        return f"{day or today.isoformat()}T00:00:00Z"

    def link(path: str) -> str:
        return esc(tagged_url(site, path, "atom-feed", "feed", "site-links"))

    newest = sorted(sorted(entries, key=lambda e: e["title"]), key=lambda e: lastmod(e) or "", reverse=True)
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<feed xmlns="http://www.w3.org/2005/Atom">',
           f"<id>{esc(abs_url(site, '/feed.xml'))}</id>",
           f"<title>{esc(site['name'])}</title>",
           f"<subtitle>{esc(site['home_description'])}</subtitle>",
           f"<updated>{stamp(latest_mod(entries))}</updated>",
           f"<author><name>{esc(site['name'])}</name></author>",
           f'<link rel="self" type="application/atom+xml" href="{esc(abs_url(site, "/feed.xml"))}"/>',
           f'<link rel="alternate" type="text/html" href="{link("/")}"/>']
    for e in newest:
        out += ["<entry>",
                f"<id>{esc(abs_url(site, entry_path(e)))}</id>",
                f"<title>{esc(e['title'])}</title>",
                f"<updated>{stamp(lastmod(e))}</updated>",
                f'<link rel="alternate" type="text/html" href="{link(entry_path(e))}"/>',
                f"<summary>{esc(fmt_date(e['date'], with_note=True) + '. ' + entry_summary(e))}</summary>",
                "</entry>"]
    out.append("</feed>")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- build

def build_site(root: Path, out: Path, today: date) -> dict:
    site = load_site(root)
    entries, errors = load_all(root, today)
    if errors:
        raise BuildError(errors)

    up, gone = ordered(entries, today)
    errors = calendar_uid_errors(site, entries, today)
    if errors:
        raise BuildError(errors)
    out = out.resolve()
    if out == root.resolve() or out in root.resolve().parents or (out / "entries").exists():
        raise BuildError([f"refusing to delete {out}: it holds the project, not build output"])
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    def write(rel: str, text: str) -> None:
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")

    site["vendor_pages"] = vendor_pages(entries)
    write("index.html", render_home(site, entries, today))
    for e in entries:
        write(f"deadlines/{e['id']}/index.html", render_entry(site, e, entries, today))
        write(f"deadlines/{e['id']}/deadline.ics",
              render_calendar(calendar_events(site, e, "calendar-add", today, True)))
    every = [event for e in up + gone for event in calendar_events(site, e, "calendar-feed", today, False)]
    write("deadlines.ics", render_calendar(every, site["name"]))
    write("feed.xml", render_feed(site, entries, today))
    by_vendor = {v: [e for e in entries if e["vendor"] == v] for v in site["vendor_pages"]}
    for vendor, items in by_vendor.items():
        write(f"vendors/{vendor_slug(vendor)}/index.html", render_vendor(site, vendor, items, today))
    write("about/index.html", render_about(site, today))
    write("404.html", render_404(site, today))
    # comments stay in the source: every page counts the stylesheet towards its 32 KB
    css = (root / "static" / "style.css").read_text(encoding="utf-8")
    write("style.css", re.sub(r"\s*/\*.*?\*/", "", css, flags=re.S).lstrip())
    published = [dict(e, status=status_of(e, today)) for e in up + gone]
    write("deadlines.json", json.dumps(
        {"schema_version": "1", "generated_on": today.isoformat(), "site": site["name"],
         "entries": published}, indent=2, ensure_ascii=False) + "\n")
    (out / "schema").mkdir()
    schema = load_schema(root)
    schema["$id"] = abs_url(site, "/schema/entry.schema.json")
    write("schema/entry.schema.json", json.dumps(schema, indent=2, ensure_ascii=False) + "\n")
    pages = [("/", latest_mod(entries))] + [(entry_path(e), lastmod(e)) for e in up + gone]
    pages += [(f"/vendors/{vendor_slug(v)}/", latest_mod(items)) for v, items in by_vendor.items()]
    pages.append(("/about/", None))
    write("sitemap.xml", render_sitemap(site, pages))
    write("robots.txt", f"User-agent: *\nAllow: /\n\nSitemap: {abs_url(site, '/sitemap.xml')}\n")
    # /via/ serves the real page under a tagged path (a 200, not a redirect); keep it last
    write("_redirects", "/deadlines / 301\n/deadlines/ / 301\n/via/:source/* /:splat 200\n")
    for image in ("favicon.ico", "apple-touch-icon.png", "og.png"):
        shutil.copyfile(root / "static" / image, out / image)
    return {"total": len(entries), "upcoming": len(up), "passed": len(gone)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the Grounded Continuity site.")
    ap.add_argument("--today", help="override the build date (YYYY-MM-DD), for tests")
    ap.add_argument("--out", default="dist", help="output folder (default: dist)")
    args = ap.parse_args(argv)
    try:
        today = parse_day(args.today) if args.today else today_pacific()
    except ValueError as exc:
        print(f"--today: {exc}", file=sys.stderr)
        return 1
    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    try:
        n = build_site(ROOT, out, today)
    except BuildError as exc:
        for line in exc.errors:
            print(line, file=sys.stderr)
        return 1
    print(f"Built {n['total']} entries ({n['upcoming']} upcoming, {n['passed']} passed) "
          f"into {args.out}/ (today = {today})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
