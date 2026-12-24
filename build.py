#!/usr/bin/env python3
"""Build the Grounded Continuity static site into dist/.

Usage: python build.py [--today YYYY-MM-DD] [--out PATH] [--drafts]

Loading, validation and date logic are plain functions so the tests and the
add-deadline skill reuse exactly the same rules (SPEC.md sections 3.5, 5.3).
"""
from __future__ import annotations

import argparse
import difflib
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

import guide_format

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


# ---------------------------------------------------------------- guides

# {name} alone on a line of a guide: the box's label, and the evidence fields behind it
BLOCK_LABELS = {"what_breaks": ("What changes", ("what_breaks",)),
                "who_is_affected": ("Who this affects", ("who_is_affected",)),
                "what_to_do": ("What the vendor says to do", ("what_to_do",)),
                "other_dates": ("Other dates", ("other_dates",)),
                "date_note": ("About the date", ("date", "time"))}
GUIDE_TITLE_MAX, GUIDE_DESCRIPTION_MAX = 60, 160
_FULL_MONTH = "January|February|April|June|July|August|September|October|November|December"
_ANY_MONTH = "(?:" + "|".join(f"{m}|{m[:3]}" for m in MONTHS) + r"|Sept)\b\.?"
# March and May are also ordinary words, and "Office 2019" is a product, so those need a clue beside them
_TYPED_DATE = re.compile(
    rf"(?i:\b(?:{_FULL_MONTH})\b(?:\s+\d[\d, ]*\d|\s+\d)?)"
    rf"|\b{_ANY_MONTH}\s+(?:of\s+)?\d{{1,4}}\b"
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_ANY_MONTH}"
    r"|\b(?:[Ii]n|[Bb]y|[Uu]ntil|[Ss]ince|[Bb]efore|[Aa]fter|[Dd]uring|[Ee]arly|[Ll]ate|[Ee]nd of"
    r"|[Ff]rom|[Ss]tarting|[Mm]onth of)\s+(?:March|May|20\d\d)\b(?:\s+\d[\d, ]*\d|\s+\d)?"
    r"|\b(?i:march|may)\s+20\d\d\b"
    r"|\b(?:[Ii]n|[Bb]y|[Uu]ntil|[Bb]efore|[Aa]fter|[Ff]rom|[Dd]ue|[Oo]n)\s+\d{1,2}/\d{1,2}\b"
    r"|\b(?:Q[1-4]|(?i:spring|summer|autumn|fall|winter))\s+(?:of\s+)?20\d\d\b"
    r"|\b\d{1,2}\.\d{1,2}\.20\d\d\b"
    r"|\b\d{1,2}\s?(?i:[ap]\.?m)\b"
    r"|\b20\d\d-\d\d(?:-\d\d)?\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b"
    r"|\b\d{1,2}:\d{2}\b")


def guide_path(g: dict) -> str:
    return f"/guides/{g['slug']}/"


def guide_fact(name: str, entries: list[dict]) -> tuple[dict, str]:
    """The entry and field that {name}, or {entry-id.name}, stands for. ValueError says what is wrong."""
    entry_id, _, key = name.strip().rpartition(".")
    if key not in guide_format.INLINE_FACTS + guide_format.BLOCK_FACTS:
        raise ValueError(f"{{{name}}} isn't a fact. In a sentence, use: "
                         + ", ".join(guide_format.INLINE_FACTS) + ". Alone on a line, use: "
                         + ", ".join(guide_format.BLOCK_FACTS))
    found = [e for e in entries if e["id"] == entry_id] if entry_id else entries
    if not found:
        raise ValueError(f"{{{name}}}: " + (f"{entry_id} is not in this guide's entries: line" if entry_id else
                                            "this guide names no entry to take it from"))
    if len(found) > 1:
        raise ValueError(f"{{{name}}} could mean any of this guide's entries. Say which: "
                         + " or ".join(f"{{{e['id']}.{key}}}" for e in found))
    e = found[0]
    if key == "other_date" and len(e["other_dates"]) != 1:
        n = len(e["other_dates"])
        raise ValueError(f"{{{name}}}: {e['id']} has {n or 'no'} other dates"
                         + (", so put {other_dates} alone on a line to show them all" if n else ""))
    if key != "other_date" and not e[key]:
        raise ValueError(f"{{{name}}}: {e['id']} doesn't give this")
    return e, key


def fact_words(site: dict, name: str, entries: list[dict]) -> tuple[str, str | None]:
    """A fact for use in a sentence, and the date it gives if it is one."""
    e, key = guide_fact(name, entries)
    if key in guide_format.BLOCK_FACTS:
        raise ValueError(f"{{{name}}} is whole sentences, so put it alone on a line")
    if key == "time":
        return fmt_time_line(e, site), None
    if key in ("vendor", "product"):
        return e[key], None
    day = e["date"] if key == "date" else e["other_dates"][0]["date"]
    return fmt_date(day), day


def fill_words(site: dict, text: str, entries: list[dict]) -> str:
    """A header line as plain text, with its facts filled in."""
    out = ""
    for part in guide_format.inline(text):
        if part[0] not in ("text", "fact", "kept"):
            raise ValueError("only plain words and {facts} here, no **bold** or links")
        out += fact_words(site, part[1], entries)[0] if part[0] == "fact" else part[1]
    return out


def stored_quote(words: str, entries: list[dict]) -> tuple[dict | None, str]:
    """The entry's evidence with exactly these words. If there is none, the closest words it has."""
    evidence = {" ".join(ev["quote"].split()): ev for e in entries for ev in e["evidence"]
                if ev["status"] == "CONFIRMED" and not ev.get("replaced")}
    if words in evidence:
        return evidence[words], words
    return None, max(evidence, key=lambda q: difflib.SequenceMatcher(None, words, q).ratio(), default="")


def link_problem(url: str, site: dict, pages: set[str], drafts: set[str]) -> str | None:
    if url in pages:
        return None
    if url in drafts:
        return f"{url} is only a draft, so the link would lead nowhere"
    if url.startswith(site["base_url"]):
        return f"{url}: leave out {site['base_url']}, so the link still works if the address changes"
    if url.startswith("/"):
        return f"{url} is not a page of this site. A page's address starts and ends with /"
    return url_problem(url, site)


def check_guide(raw: guide_format.Guide, by_id: dict[str, dict], site: dict, today: date,
                pages: set[str], drafts: set[str]) -> tuple[dict, list[str]]:
    """What the pages need from one guide, and everything wrong with it."""
    header, bad = raw.header, raw.bad
    ids = [i.strip() for i in header["entries"].split(",") if i.strip()]
    entries = [by_id[i] for i in ids if i in by_id]
    topics = site["guide_topics"]
    if header["topic"] not in topics:
        bad(raw.lines["topic"], f"topic is {header['topic']!r}, but must be one of guide_topics in site.json: "
                                + ", ".join(topics))
    if raw.slug in topics:
        raw.errors.append(f"{raw.file}: /guides/{raw.slug}/ is kept free for a page about that topic, "
                          "so use another filename")
    if not ids and header["topic"] == "vendor-changes":
        bad(raw.lines["entries"], "a guide about vendor changes names at least one entry, by its id")
    for i in dict.fromkeys(ids):
        if i not in by_id:
            near = difflib.get_close_matches(i, by_id, 1, 0.3)
            bad(raw.lines["entries"], f"there is no entry {i!r}" + (f". Did you mean {near[0]}?" if near else ""))
        elif ids.count(i) > 1:
            bad(raw.lines["entries"], f"{i} is listed twice")
    known = len(entries) == len(ids)  # otherwise every fact would fail for the same reason
    if header["status"] not in ("draft", "published"):
        bad(raw.lines["status"], f"status is {header['status']!r}, but must be draft or published")

    def day(line: int, label: str, value: str) -> None:
        try:
            if parse_day(value) > today:
                bad(line, f"{label} {value} is later than the build date {today}")
        except ValueError:
            bad(line, f"{label} {value!r} is not a real date written YYYY-MM-DD")

    if header["reviewed"]:
        day(raw.lines["reviewed"], "reviewed", header["reviewed"])
    g = {"slug": raw.slug, "topic": header["topic"], "published": raw.published, "entries": entries,
         "reviewed": header["reviewed"] or None, "blocks": raw.blocks, "quotes": {}}
    for key, most in (("title", GUIDE_TITLE_MAX), ("description", GUIDE_DESCRIPTION_MAX), ("for", None)):
        g[key] = header[key]
        if known:
            try:
                g[key] = fill_words(site, header[key], entries)
            except ValueError as exc:
                bad(raw.lines[key], f"{key}: {exc}")
        if most and len(g[key]) > most:
            bad(raw.lines[key], f"{key} is {len(g[key])} characters long, and the most is {most}")

    if not raw.published:
        pages, drafts = pages | drafts, set()  # a draft may link to another one
    in_header = [(raw.lines[k], header[k]) for k in ("title", "description", "for")]
    for line, text in in_header + raw.texts():
        words = ""
        for part in guide_format.walk(guide_format.inline(text)):
            words += part[1] if part[0] == "text" else " \ufffc " if part[0] in ("fact", "kept") else ""
            if part[0] == "link" and (problem := link_problem(part[2], site, pages, drafts)):
                bad(line, problem)
            if part[0] == "fact" and known and (line, text) not in in_header:
                try:
                    fact_words(site, part[1], entries)
                except ValueError as exc:
                    bad(line, str(exc))
        if m := _TYPED_DATE.search(words):
            bad(line, f"{m[0].strip()!r} is a date or time typed by hand, which goes wrong when the entry changes. "
                      "Use {date}, {other_date} or {time}, or quote the vendor with >. "
                      "If it isn't a date from the vendor, write {keep: the words}")

    own = {ev["field"]: ev for ev in raw.own_quotes()}
    for b in raw.blocks:
        if b.kind == "fact" and known:
            try:
                guide_fact(b.text, entries)
            except ValueError as exc:
                bad(b.line, str(exc))
        if b.kind != "quote" or not b.text:
            continue
        if b.source:
            g["quotes"][b.line] = own[f"line {b.line}"]
            if problem := url_problem(b.source, site):
                bad(b.line, f"source: {problem}")
            day(b.line, "read:", b.read)
            if b.archive and not re.fullmatch(r"https://web\.archive\.org/web/\d{14}/https://\S+", b.archive):
                bad(b.line, f"archive: {b.archive} is not a Wayback Machine copy")
            elif b.archive and (problem := archive_problem(b.archive, b.source)):
                bad(b.line, f"archive: {problem}")
        elif known:
            g["quotes"][b.line], near = stored_quote(b.text, entries)
            if g["quotes"][b.line] is None:
                bad(b.line, "no linked entry stores this quote. " + (f'Closest: "{near}". ' if near else "")
                            + "For a quote from another page, add a > source: line and a > read: line under it")

    if raw.published:
        for key in ("title", "description", "for", "reviewed"):
            if not header[key]:
                bad(raw.lines[key], f"{key} is empty, so this can't be published yet")
        for line, text in in_header + raw.texts():
            if re.search(r"\btodo\b", text, re.I):
                bad(line, "a TODO is left, so this can't be published yet")
        for b, after in zip(raw.blocks, raw.blocks[1:] + [None]):
            if b.kind == "heading" and (after is None or after.kind == "heading"):
                bad(b.line, f"nothing under the heading {b.text!r}, so this can't be published yet")
        if not any(b.kind == "heading" for b in raw.blocks):
            raw.errors.append(f"{raw.file}: no ## headings, so this can't be published yet")
    g["title"] = g["title"] or f"{raw.slug} (no title yet)"
    return g, raw.errors


def load_guides(root: Path, entries: list[dict], site: dict, today: date) -> tuple[list[dict], list[str]]:
    """Load and validate every guides/*.md, drafts too, latest review first. Returns (guides, errors)."""
    parsed, errors = guide_format.read_guides(root)
    live = {f"/guides/{g.slug}/" for g in parsed if g.published}
    drafts = {f"/guides/{g.slug}/" for g in parsed if not g.published}
    (live or drafts).add("/guides/")
    pages = set(page_paths(entries)) | {"/deadlines.json", "/deadlines.ics", "/feed.xml"} | live
    by_id = {e["id"]: e for e in entries}
    taken = {"title": {entry_title(site, e): f"entries/{e['id']}.json" for e in entries},
             "description": {entry_description(e): f"entries/{e['id']}.json" for e in entries}}
    guides = []
    for raw in parsed:
        if set(raw.header) != set(guide_format.HEADER):
            errors += raw.errors
            continue
        g, problems = check_guide(raw, by_id, site, today, pages, drafts)
        if raw.published:
            for key, seen in taken.items():
                if g[key] in seen:
                    raw.bad(raw.lines[key], f"its {key} is the same as the one of {seen[g[key]]}")
                seen.setdefault(g[key], raw.file)
        errors += problems
        guides.append(g)
    guides.sort(key=lambda g: g["title"])
    guides.sort(key=lambda g: g["reviewed"] or "", reverse=True)
    return guides, errors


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


def page_paths(entries: list[dict], guides: list[dict] = ()) -> list[str]:
    """Every page the build writes, apart from the 404. Pass only the guides it shows."""
    return (["/"] + [entry_path(e) for e in entries]
            + [f"/vendors/{vendor_slug(v)}/" for v in vendor_pages(entries)]
            + (["/guides/"] if guides else []) + [guide_path(g) for g in guides] + ["/about/"])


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
    crumbs: list[tuple[str, str | None]] = [("Deadlines", "/")]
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


def breadcrumb_ld(site: dict, crumbs: list[tuple[str, str | None]], own_path: str) -> dict:
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": name, "item": abs_url(site, path or own_path)}
        for i, (name, path) in enumerate(crumbs, 1)]}


def breadcrumb_nav(crumbs: list[tuple[str, str | None]]) -> str:
    items = "".join(f'<li><a href="{esc(path)}">{esc(name)}</a></li>' if path
                    else f'<li aria-current="page">{esc(name)}</li>' for name, path in crumbs)
    return f'<nav class="breadcrumb" aria-label="Breadcrumb"><ol>{items}</ol></nav>'


def entry_ld(site: dict, e: dict) -> str:
    url = abs_url(site, entry_path(e))
    page = {"@type": "WebPage", "name": entry_title(site, e), "url": url,
            "description": entry_description(e), "citation": source_urls(e)}
    if lastmod(e):
        page["dateModified"] = lastmod(e)
    return json_ld([breadcrumb_ld(site, breadcrumbs(site, e), entry_path(e)), page])


def guide_crumbs(site: dict, g: dict) -> list[tuple[str, str | None]]:
    """The topic is a level of the menu, not of the address, so a guide can move without breaking links."""
    return [("Guides", "/guides/"), (site["guide_topics"][g["topic"]], f"/guides/#{g['topic']}"), (g["title"], None)]


def guide_ld(site: dict, g: dict) -> str:
    cited = [e["source_url"] for e in g["entries"]] + [ev["url"] for ev in g["quotes"].values()]
    page = {"@type": "WebPage", "name": g["title"], "url": abs_url(site, guide_path(g)),
            "description": g["description"], "audience": {"@type": "Audience", "audienceType": g["for"]},
            "citation": list(dict.fromkeys(u for u in cited if u))}
    if g["reviewed"]:
        page["lastReviewed"] = g["reviewed"]
    return json_ld([breadcrumb_ld(site, guide_crumbs(site, g), guide_path(g)), page])


def head_tags(site: dict, title: str, description: str, path: str | None, og_type: str) -> str:
    """Canonical, Open Graph and icon tags. path=None means the page is not to be indexed."""
    tags = [f'<title>{esc(title)}</title>',
            f'<meta name="description" content="{esc(description)}">']
    if path is None or site.get("preview"):
        tags.append('<meta name="robots" content="noindex">')
    if path is not None:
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


def questions_line(site: dict, name: str, path: str) -> str:
    href = mail_href(site["email"], f"Question: {name}", f"Page: {abs_url(site, path)}\r\n\r\n")
    mail = f'<a href="{href}">{charrefs(site["email"])}</a>'
    return esc(site["questions"]).replace("{email}", mail)


def site_nav(site: dict, path: str | None) -> str:
    """The sections of the site, with the one this page belongs to marked."""
    links = [("Deadlines", "/", ("/deadlines/", "/vendors/"))]
    if site.get("guides"):
        links.append(("Guides", "/guides/", ("/guides/",)))
    links.append(("About", "/about/", ()))
    items = ""
    for name, href, inside in links:
        current = (' aria-current="page"' if href == path else
                   ' aria-current="true"' if path and path.startswith(inside) else "")
        items += f'<li><a href="{href}"{current}>{esc(name)}</a></li>'
    return f'<nav aria-label="Main"><ul>{items}</ul></nav>'


def shell(site: dict, today: date, title: str, description: str, body: str,
          path: str | None = None, og_type: str = "website", ld: str = "",
          name: str | None = None, tagline: str | None = None) -> str:
    preview = ('\n<p class="missing">Preview with drafts, only for checking on this computer.</p>'
               if site.get("preview") else "")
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
{site_nav(site, path)}{preview}
</header>
<main id="main">
{body}
</main>
<footer class="site-footer">
<p>{esc(tagline or site["tagline"])}</p>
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
            + "\n" + vendor_section(entries) + follow_section(site))
    return shell(site, today, site["home_title"], site["home_description"], body,
                 path="/", ld=home_ld(site, entries), name=site["home_heading"])


def vendor_section(entries: list[dict]) -> str:
    names = [e["vendor"] for e in entries]
    links = "".join(f'<p><a href="/vendors/{vendor_slug(v)}/">{esc(v)}: {names.count(v)} deadlines</a></p>\n'
                    for v in vendor_pages(entries))
    return f'<section class="follow">\n<h2>By vendor</h2>\n{links}</section>\n' if links else ""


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
    guides = f"""
<h2>What the guides are</h2>
<p>The <a href="/guides/">guides</a> are our own plain-language help for the same offices. They are kept apart from the entries: an entry holds only facts backed by the vendor's words, and a guide is our explanation. {esc(site["guide_authority"])}</p>
<ul>
<li>A guide about a deadline links to its entry, and takes the dates from it.</li>
<li>A quote in a guide is the vendor's exact words, with a link to the page it is on.</li>
<li>Each guide shows who it is for and when it was last reviewed.</li>
</ul>""" if site.get("guides") else ""
    body = f"""<h1>About this site</h1>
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
</dl>{guides}
<h2>How page views are counted</h2>
<p>Cloudflare Web Analytics counts page views. It sets no cookies. It shows which pages are read, which sites link here, and whether a visit came through one of our own tagged links, such as the calendar, the feed or a shared email. It does not show who you are.</p>
<h2>Questions and corrections</h2>
<p>{questions_line(site, "About this site", "/about/")}</p>
<p>{corrections_line(site, "About this site", "/about/")}</p>
<h2>Data files</h2>
<ul>
<li><a href="/deadlines.json">deadlines.json</a>: every entry, with its quotes and sources.</li>
<li><a href="/schema/entry.schema.json">entry.schema.json</a>: the format of an entry.</li>
<li>Every change to an entry is in the {history}.</li>
</ul>"""
    return shell(site, today, f"About this site | {site['name']}",
                 f"How an entry gets on the {site['name']} list, what the two labels mean, "
                 "how page views are counted and where the data files are.",
                 body, path="/about/", name="About this site")


def other_dates_list(e: dict) -> str:
    items = "".join(f'<li>{time_tag(od["date"], esc(fmt_date(od["date"])))}: {esc(od["applies_to"])}</li>'
                    for od in e["other_dates"])
    return f"<ul>{items}</ul>"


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
        rows.append(row("Other dates", other_dates_list(e)))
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
    parts = [breadcrumb_nav(breadcrumbs(site, e)),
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
    ours = [g for g in site.get("guides", []) if e in g["entries"]]
    if ours:
        items = "".join(f"<li>{guide_link(g)}</li>" for g in ours)
        parts.append(f'<section class="more-from">\n<h2>Our guide{"s" if len(ours) > 1 else ""}</h2>\n'
                     f'<p>{esc(site["guide_on_entry"])}</p>\n<ul>{items}</ul>\n</section>')
    parts.append(onward_links(e, entries, today))

    return shell(site, today, entry_title(site, e), entry_description(e), "\n".join(parts),
                 path=entry_path(e), og_type="article", ld=entry_ld(site, e), name=entry_name(e))


def guide_link(g: dict) -> str:
    return f'<a href="{esc(guide_path(g))}">{esc(g["title"])}{"" if g["published"] else " (draft)"}</a>'


def guide_words(site: dict, text: str, entries: list[dict]) -> str:
    """A line of a guide's own wording as HTML, with its facts filled in."""
    def html_of(parts: list[tuple]) -> str:
        out = ""
        for part in parts:
            if part[0] in ("text", "kept"):
                out += esc(part[1])
            elif part[0] == "bold":
                out += f"<strong>{html_of(part[1])}</strong>"
            elif part[0] == "link":
                out += f'<a href="{esc(part[2])}">{html_of(part[1])}</a>'
            else:
                words, day = fact_words(site, part[1], entries)
                out += time_tag(day, esc(words)) if day else esc(words)
        return out

    return html_of(guide_format.inline(text))


def guide_quote(ev: dict, entries: list[dict]) -> str:
    label = next((e["source_title"] for e in entries if e["source_title"] and e["source_url"] == ev["url"]),
                 site_label(ev["url"]))
    cite = f"From {esc(label)}, read {fmt_day(parse_day(ev['retrieved_on']))}."
    if "archive_url" in ev:
        cite += f" {archived_copy(ev)}"
    return (f'<blockquote><p><a href="{esc(highlight_url(ev["url"], ev["quote"]))}">{esc(ev["quote"])}</a></p>'
            f'</blockquote>\n<p class="cite">{cite}<span class="print-url">{esc(ev["url"])}</span></p>')


def guide_block(site: dict, g: dict, b: guide_format.Block) -> str:
    entries = g["entries"]
    if b.kind == "heading":
        return f"<h2>{guide_words(site, b.text, entries)}</h2>"
    if b.kind == "text":
        return f"<p>{guide_words(site, b.text, entries)}</p>"
    if b.kind == "quote":
        return guide_quote(g["quotes"][b.line], entries)
    if b.kind == "fact":  # boxed, so the entry's facts can't be taken for our explanation
        e, key = guide_fact(b.text, entries)
        label, fields = BLOCK_LABELS[key]
        words = other_dates_list(e) if key == "other_dates" else points(e[key])
        return (f'<div class="change">\n<p><strong>{label}</strong>, from <a href="{esc(entry_path(e))}">'
                f'the deadline entry</a>:</p>\n{words}\n{proof(e, *fields)}\n</div>')
    tag = "ul" if b.kind == "bullets" else "ol"
    items = "".join(f"<li>{guide_words(site, text, entries)}</li>" for _, text in b.items)
    return f'<{tag} class="points">{items}</{tag}>'


def render_guide(site: dict, g: dict, today: date) -> str:
    def row(term: str, value: str) -> str:
        return f"<div><dt>{term}</dt><dd>{value}</dd></div>"

    rows = [row("For", esc(g["for"])),
            row("Last reviewed", fmt_day(parse_day(g["reviewed"])) if g["reviewed"] else "Not yet")]
    for e in g["entries"]:
        when = time_tag(e["date"], esc(fmt_date(e["date"], with_note=True)))
        if is_passed(e, today):
            when += '<p class="passed-note">This date has passed.</p>'
        rows.append(row("Deadline", f'{when}<a class="notice" href="{esc(entry_path(e))}">{esc(e["title"])}</a>'))
        if e["source_url"]:
            text = e["source_title"] or f"Vendor notice on {host_of(e['source_url'])}"
            rows.append(row("Vendor notice", f'<a class="notice" href="{esc(e["source_url"])}">{esc(text)}</a>'))
    notice = site["guide_notice" if g["entries"] else "guide_notice_no_entry"]
    parts = [breadcrumb_nav(guide_crumbs(site, g)),
             f'<h1>{esc(g["title"])}{"" if g["published"] else " (draft)"}</h1>',
             f'<p class="lead">{esc(g["description"])}</p>',
             f'<p class="ask-it">{esc(notice)}</p>',
             '<dl class="key-facts">\n' + "\n".join(rows) + "\n</dl>"]
    parts += [guide_block(site, g, b) for b in g["blocks"]]
    parts.append(f'<p class="questions">{questions_line(site, g["title"], guide_path(g))}</p>')
    return shell(site, today, g["title"], g["description"], "\n".join(parts), path=guide_path(g),
                 og_type="article", ld=guide_ld(site, g), name=g["title"], tagline=notice)


def render_guides(site: dict, guides: list[dict], today: date) -> str:
    def item(g: dict) -> str:
        reviewed = f" Last reviewed {fmt_day(parse_day(g['reviewed']))}." if g["reviewed"] else ""
        return (f'<li><h3>{guide_link(g)}</h3>\n<p>{esc(g["description"])}</p>\n'
                f'<p class="cite">For: {esc(g["for"].rstrip("."))}.{reviewed}</p></li>')

    def section(topic: str, name: str) -> str:
        items = [item(g) for g in guides if g["topic"] == topic]
        return (f'\n<section>\n<h2 id="{topic}">{esc(name)}</h2>\n<ul class="guides">\n'
                + "\n".join(items) + "\n</ul>\n</section>") if items else ""

    title = site["guides_heading"]
    body = (f'<h1>{esc(title)}</h1>\n<p class="intro">{esc(site["guides_intro"])} '
            f'{esc(site["guide_authority"])}</p>'
            + "".join(section(topic, name) for topic, name in site["guide_topics"].items()))
    return shell(site, today, title, site["guides_intro"], body, path="/guides/", name=title,
                 tagline=f"{site['guides_intro']} {site['guide_authority']}")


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

def build_site(root: Path, out: Path, today: date, drafts: bool = False) -> dict:
    """Write the site into out. Draft guides are always checked, but shown only with drafts=True."""
    site = load_site(root)
    entries, errors = load_all(root, today)
    if errors:
        raise BuildError(errors)
    every_guide, errors = load_guides(root, entries, site, today)
    if errors:
        raise BuildError(errors)
    guides = [g for g in every_guide if drafts or g["published"]]

    up, gone = ordered(entries, today)
    errors = calendar_uid_errors(site, entries, today)
    if errors:
        raise BuildError(errors)
    out = out.resolve()
    if out == root.resolve() or out in root.resolve().parents or (out / "entries").exists():
        raise BuildError([f"refusing to delete {out}: it holds the project, not build output"])
    if drafts and out.is_relative_to((root / "dist").resolve()):
        raise BuildError(["refusing to put drafts in dist/, the folder that gets published"])
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    def write(rel: str, text: str) -> None:
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")

    site["vendor_pages"] = vendor_pages(entries)
    site["guides"], site["preview"] = guides, drafts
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
    for g in guides:
        write(f"guides/{g['slug']}/index.html", render_guide(site, g, today))
    if guides:
        write("guides/index.html", render_guides(site, guides, today))
    write("about/index.html", render_about(site, today))
    write("404.html", render_404(site, today))
    # comments and line breaks stay in the source: every page counts the stylesheet towards its 32 KB
    css = (root / "static" / "style.css").read_text(encoding="utf-8")
    write("style.css", re.sub(r"\n\s*", "", re.sub(r"\s*/\*.*?\*/", "", css, flags=re.S)) + "\n")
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
    if guides:
        pages.append(("/guides/", max((g["reviewed"] for g in guides if g["reviewed"]), default=None)))
    pages += [(guide_path(g), g["reviewed"]) for g in guides]
    pages.append(("/about/", None))
    write("sitemap.xml", render_sitemap(site, pages))
    write("robots.txt", f"User-agent: *\nAllow: /\n\nSitemap: {abs_url(site, '/sitemap.xml')}\n")
    # /via/ serves the real page under a tagged path (a 200, not a redirect); keep it last
    write("_redirects", "/deadlines / 301\n/deadlines/ / 301\n/via/:source/* /:splat 200\n")
    for image in ("favicon.ico", "apple-touch-icon.png", "og.png"):
        shutil.copyfile(root / "static" / image, out / image)
    return {"total": len(entries), "upcoming": len(up), "passed": len(gone),
            "guides": [guide_path(g) for g in guides], "left_out": len(every_guide) - len(guides)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the Grounded Continuity site.")
    ap.add_argument("--today", help="override the build date (YYYY-MM-DD), for tests")
    ap.add_argument("--out", help="output folder (default: dist, or preview with --drafts)")
    ap.add_argument("--drafts", action="store_true", help="show draft guides too, to look at on this computer")
    args = ap.parse_args(argv)
    try:
        today = parse_day(args.today) if args.today else today_pacific()
    except ValueError as exc:
        print(f"--today: {exc}", file=sys.stderr)
        return 1
    args.out = args.out or ("preview" if args.drafts else "dist")
    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    try:
        n = build_site(ROOT, out, today, args.drafts)
    except BuildError as exc:
        for line in exc.errors:
            print(line, file=sys.stderr)
        return 1
    print(f"Built {n['total']} entries ({n['upcoming']} upcoming, {n['passed']} passed) "
          f"into {args.out}/ (today = {today})")
    if n["guides"] or n["left_out"]:
        print(f"Guides: {len(n['guides'])} shown, {n['left_out']} left out as drafts")
    if args.drafts:
        print(f"To look at it: python -m http.server --bind 127.0.0.1 -d {args.out} 8000")
        print("\n".join(f"  http://127.0.0.1:8000{path}" for path in n["guides"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
