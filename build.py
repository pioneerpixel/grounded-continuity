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
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent
PACIFIC = ZoneInfo("America/Los_Angeles")
MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]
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


def paras(text: str) -> str:
    chunks = [c.strip() for c in re.split(r"\n\s*\n", text) if c.strip()]
    return "\n".join(f"<p>{esc(c)}</p>" for c in chunks)


def charrefs(s: str) -> str:
    return "".join(f"&#{ord(c)};" for c in s)


def host_of(url: str) -> str:
    return urlsplit(url).hostname or url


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
    crumbs = [("All deadlines", abs_url(site, "/")), (e.get("search_title") or e["title"], url)]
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
          ("og:image", abs_url(site, "/og.png"))]
    if path is not None:
        og.append(("og:url", abs_url(site, path)))
    tags += [f'<meta property="{k}" content="{esc(v)}">' for k, v in og]
    tags += ['<meta name="twitter:card" content="summary_large_image">',
             '<meta name="color-scheme" content="light dark">']
    for engine, meta in (("google", "google-site-verification"), ("bing", "msvalidate.01")):
        if site["verification"].get(engine):
            tags.append(f'<meta name="{meta}" content="{esc(site["verification"][engine])}">')
    tags += ['<link rel="icon" href="/favicon.ico" sizes="48x48">',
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


def shell(site: dict, today: date, title: str, description: str, body: str,
          path: str | None = None, og_type: str = "website", ld: str = "") -> str:
    email = site["email"]
    mail = f'<a href="{charrefs("mailto:" + email)}">{charrefs(email)}</a>'
    corrections = esc(site["corrections"]).replace("{email}", mail)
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
<header class="site-header">
<p class="site-name"><a href="/">{esc(site["name"])}</a></p>
<p class="tagline">{esc(site["tagline"])}</p>
</header>
<main>
{body}
</main>
<footer class="site-footer">
<p>{esc(site["disclaimer"])}</p>
<p>{about}</p>
<p>{corrections}</p>
<p>Data: <a href="/deadlines.json">deadlines.json</a></p>
<p>Page last built on {fmt_day(today)}.</p>
</footer>
</body>
</html>
"""


# ---------------------------------------------------------------- pages

def home_row(e: dict, today: date, site: dict) -> str:
    out = [f'<li data-id="{esc(e["id"])}" data-sort-date="{parse_flexible(e["date"]).isoformat()}" '
           f'data-status="{status_of(e, today)}">']
    out.append(f'<p class="date">{esc(fmt_date(e["date"], with_note=True))}</p>')
    if e["time"]:
        out.append(f'<p class="time">{esc(fmt_time_line(e, site))}</p>')
    out.append(f'<h3><a href="/deadlines/{esc(e["id"])}/">{esc(e["title"])}</a></h3>')
    out.append(f'<p class="meta">{esc(e["vendor"])} &middot; {esc(e["product"])}</p>')
    labels = kind_label(e)
    if e["source_url"] is None:
        labels += ' <span class="tag" data-missing="source">Source not yet added</span>'
    out.append(f'<p class="labels">{labels}</p>')
    for od in e["other_dates"]:
        out.append(f'<p class="also">Also: {esc(fmt_date(od["date"]))} for {esc(od["applies_to"])}</p>')
    if e["changes"]:
        out.append(f'<p class="changed">Changed {esc(fmt_day(parse_day(e["changes"][-1]["changed_on"])))}</p>')
    out.append("</li>")
    return "\n".join(out)


def render_home(site: dict, entries: list[dict], today: date) -> str:
    up, gone = ordered(entries, today)

    def section(heading: str, sid: str, items: list[dict]) -> str:
        if not items:
            return f'<section>\n<h2>{heading}</h2>\n<p class="none">None right now.</p>\n</section>'
        rows = "\n".join(home_row(e, today, site) for e in items)
        return f'<section>\n<h2>{heading}</h2>\n<ol class="deadlines" id="{sid}">\n{rows}\n</ol>\n</section>'

    body = (f'<h1>{esc(site["home_heading"])}</h1>\n'
            f'<p class="intro">{esc(site["home_intro"])}</p>\n'
            + section("Upcoming", "upcoming", up) + "\n"
            + section("Already passed", "passed", gone))
    return shell(site, today, site["home_title"], site["home_description"], body,
                 path="/", ld=home_ld(site, entries))


def render_entry(site: dict, e: dict, today: date) -> str:
    parts: list[str] = []
    parts.append(f'<h1>{esc(e["title"])}</h1>')
    parts.append(f'<p class="labels">{kind_label(e)}</p>')

    # date line
    if e["time"]:
        date_line = fmt_time_line(e, site)
    elif e["date_precision"] == "month":
        date_line = f"{fmt_date(e['date'])}. No exact day given."
    else:
        date_line = fmt_date(e["date"])
    parts.append(f'<p class="date-line">{esc(date_line)}</p>')
    if e["date_as_stated"]:
        if e["source_url"]:
            parts.append(f'<p>{esc(e["vendor"])} says: "{esc(e["date_as_stated"])}"</p>')
        else:
            parts.append(f'<p>Listed as "{esc(e["date_as_stated"])}" (not yet confirmed on a vendor page).</p>')
    if e["date_note"]:
        parts.append(f'<p class="date-note">{esc(e["date_note"])}</p>')
    if is_passed(e, today):
        parts.append('<p class="passed-note">This date has passed.</p>')
    for od in e["other_dates"]:
        parts.append(f'<p class="also">Also: {esc(fmt_date(od["date"]))} for {esc(od["applies_to"])}</p>')

    # changes
    for ch in e["changes"]:
        link = (f'<a href="{esc(ch["source_url"])}">Vendor page ({esc(host_of(ch["source_url"]))})</a>'
                if ch["source_url"] else "(source link not yet added)")
        parts.append('<div class="change">\n'
                     f'<p><strong>Changed on {esc(fmt_day(parse_day(ch["changed_on"])))}:</strong> {esc(ch["summary"])}</p>\n'
                     f'<p>{link}</p>\n</div>')

    # facts
    parts.append("<h2>What changes</h2>\n" + paras(e["what_breaks"]))
    parts.append("<h2>Who this affects</h2>")
    if e["who_is_affected"]:
        parts.append(paras(e["who_is_affected"]))
    else:
        parts.append('<p class="pending"><em>Not yet summarized. See the <a href="#source">vendor\'s notice</a>.</em></p>')
    parts.append("<h2>What the vendor says to do</h2>")
    if e["what_to_do"]:
        parts.append(paras(e["what_to_do"]))
    else:
        parts.append('<p class="pending"><em>See the <a href="#source">vendor\'s notice</a> for the steps it recommends.</em></p>')
    parts.append(f'<p class="ask-it">{esc(site["ask_it_line"])}</p>')

    # evidence
    if e["evidence"]:
        parts.append("<h2>In the vendor's words</h2>")
        shown = set()
        for ev in e["evidence"]:
            # one quote can back several fields; show it once
            if (ev["quote"], ev["url"]) in shown:
                continue
            shown.add((ev["quote"], ev["url"]))
            label = e["source_title"] if (e["source_title"] and ev["url"] == e["source_url"]) else host_of(ev["url"])
            when = (f"page last updated {fmt_day(parse_day(ev['page_last_updated']))}, "
                    if ev["page_last_updated"] else "")
            reading = " (our reading, not a direct statement)" if ev["status"] == "INFERRED" else ""
            parts.append(f'<blockquote><p>{esc(ev["quote"])}</p></blockquote>\n'
                         f'<p class="cite">From <a href="{esc(ev["url"])}">{esc(label)}</a>, {when}'
                         f'retrieved {esc(fmt_day(parse_day(ev["retrieved_on"])))}.{reading}</p>')

    # source
    src = ['<section id="source">', "<h2>Source</h2>"]
    if e["source_url"]:
        text = e["source_title"] or f"Vendor notice on {host_of(e['source_url'])}"
        src.append(f'<p>Vendor notice: <a href="{esc(e["source_url"])}">{esc(text)}</a></p>')
        if e["source_last_updated"]:
            src.append(f'<p>Vendor page last updated: {esc(fmt_day(parse_day(e["source_last_updated"])))}</p>')
        if e["last_checked"]:
            src.append(f'<p>Last checked by us: {esc(fmt_day(parse_day(e["last_checked"])))}</p>')
    else:
        src.append('<p class="missing" data-missing="source"><strong>Source link not yet added.</strong> '
                   'This entry has not been linked to the vendor\'s notice yet.</p>')
    src.append("</section>")
    parts.append("\n".join(src))
    parts.append('<p class="back"><a href="/">&larr; All deadlines</a></p>')

    return shell(site, today, entry_title(site, e), entry_description(e), "\n".join(parts),
                 path=entry_path(e), og_type="article", ld=entry_ld(site, e))


def render_404(site: dict, today: date) -> str:
    body = ('<h1>That page isn\'t here.</h1>\n'
            '<p class="back"><a href="/">&larr; All deadlines</a></p>')
    return shell(site, today, f"Page not found | {site['name']}", "That page isn't here.", body)


# ---------------------------------------------------------------- build

def build_site(root: Path, out: Path, today: date) -> dict:
    site = load_site(root)
    entries, errors = load_all(root, today)
    if errors:
        raise BuildError(errors)

    up, gone = ordered(entries, today)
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

    write("index.html", render_home(site, entries, today))
    for e in entries:
        write(f"deadlines/{e['id']}/index.html", render_entry(site, e, today))
    write("404.html", render_404(site, today))
    shutil.copyfile(root / "static" / "style.css", out / "style.css")
    published = [dict(e, status=status_of(e, today)) for e in up + gone]
    write("deadlines.json", json.dumps(
        {"schema_version": "1", "generated_on": today.isoformat(), "site": site["name"],
         "entries": published}, indent=2, ensure_ascii=False) + "\n")
    (out / "schema").mkdir()
    schema = load_schema(root)
    schema["$id"] = abs_url(site, "/schema/entry.schema.json")
    write("schema/entry.schema.json", json.dumps(schema, indent=2, ensure_ascii=False) + "\n")
    pages = [("/", latest_mod(entries))] + [(entry_path(e), lastmod(e)) for e in up + gone]
    write("sitemap.xml", render_sitemap(site, pages))
    write("robots.txt", f"User-agent: *\nAllow: /\n\nSitemap: {abs_url(site, '/sitemap.xml')}\n")
    write("_redirects", "/deadlines / 301\n/deadlines/ / 301\n")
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
