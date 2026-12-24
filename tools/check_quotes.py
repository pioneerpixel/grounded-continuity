#!/usr/bin/env python3
"""Check that every stored quote is on the vendor's page it cites.

Usage:
  python tools/check_quotes.py                 every entry and guide
  python tools/check_quotes.py ID [ID ...]     these entries; a guide is guides/SLUG
  python tools/check_quotes.py --since REF     those changed since a git ref (implies --strict)
  python tools/check_quotes.py --text URL      print a page's text, to copy a quote from

A quote passes when its words and numbers are on the page, next to each other and in the same
order. Case, punctuation and spacing are ignored. A quote written as "a | b | c" is a table row:
the cells must sit side by side in one row. Nothing is left to judgement, so an edited quote, a
quote filed under the wrong page and a quote joined from two places all fail.

Exit code 1 if any quote is missing. A page that can't be read is only reported, unless --strict.
"""
import argparse
import difflib
import gzip
import io
import json
import re
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parent.parent
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
sys.path.insert(0, str(ROOT))

import guide_format  # noqa: E402

FEWEST_WORDS = 40  # a page with less text than this is a block notice or an empty shell
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


class Unreadable(Exception):
    """The page couldn't be fetched or holds no text, so it proves nothing either way."""


class Page(NamedTuple):
    text: str                      # as a reader sees it, one block per line
    words: tuple[str, ...]         # the same text, normalized
    rows: list[list[set[str]]]     # table rows; each cell is the set of its normalized lines
    is_pdf: bool = False


class Result(NamedTuple):
    state: str                     # found, archived, missing or unreadable
    field: str
    quote: str
    url: str
    note: str = ""


# ---------------------------------------------------------------- reading a page

def normalize(s: str) -> str:
    s = re.sub("[­​-‏⁠﻿]", "", unicodedata.normalize("NFKC", s))
    return " ".join(re.findall(r"\w+|[%$€£]", s.casefold()))


class _Reader(HTMLParser):
    HIDDEN = {"script", "style", "noscript", "template", "del", "s", "strike"}  # the last three are crossed out
    BLOCKS = {"address", "article", "blockquote", "br", "dd", "details", "div", "dt", "h1", "h2", "h3",
              "h4", "h5", "h6", "hr", "li", "ol", "p", "pre", "section", "summary", "table", "td", "th",
              "title", "tr", "ul"}

    def __init__(self):
        super().__init__()
        self.out: list[str] = []
        self.rows: list[list[set[str]]] = []
        self.hidden = 0
        self.row: list[set[str]] | None = None
        self.cell: int | None = None  # where the open cell's text starts in self.out

    def close_cell(self):
        if self.cell is not None and self.row is not None:
            text = "".join(self.out[self.cell:])
            self.row.append({normalize(part) for part in [text, *text.split("\n")]} - {""})
        self.cell = None

    def close_row(self):
        self.close_cell()
        if self.row:
            self.rows.append(self.row)
        self.row = None

    def handle_starttag(self, tag, attrs):
        if tag in self.HIDDEN:
            self.hidden += 1
        if tag in self.BLOCKS:
            self.out.append("\n")
        if tag == "tr":
            self.close_row()
            self.row = []
        elif tag in ("td", "th"):
            self.close_cell()
            self.cell = len(self.out)

    def handle_endtag(self, tag):
        if tag in self.HIDDEN:
            self.hidden = max(0, self.hidden - 1)
        if tag in ("td", "th"):
            self.close_cell()
        elif tag in ("tr", "table"):
            self.close_row()
        if tag in self.BLOCKS:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.out.append(re.sub(r"\s+", " ", data))


def shown_dates(html: str) -> str:
    """Microsoft's lifecycle pages hold "1/13/2027 6:59:59 AM" and a script shows "Jan 13, 2027"."""
    return re.sub(r'<local-time\b[^>]*\bdatetime="(\d+)/(\d+)/(\d+)[^"]*"[^>]*>.*?</local-time>',
                  lambda m: f"{MONTHS[int(m[1]) - 1]} {m[2]}, {m[3]}", html, flags=re.S)


def parse_html(html: str) -> Page:
    texts, rows = [], []
    for version in dict.fromkeys((html, shown_dates(html))):
        reader = _Reader()
        reader.feed(version)
        reader.close()
        reader.close_row()
        texts.append("\n".join(line.strip() for line in "".join(reader.out).split("\n") if line.strip()))
        rows += reader.rows
    return Page(texts[-1], tuple(map(normalize, texts)), rows)


def parse_pdf(body: bytes) -> Page:
    from pypdf import PdfReader  # only the PDF pages need it
    text = "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(body)).pages)
    return Page(text, (normalize(text),), [], is_pdf=True)


@lru_cache(maxsize=None)
def _read(url: str) -> Page | str:
    """The page, or the reason it can't be read."""
    reason = ""
    for attempt in range(3):
        time.sleep(3 * attempt)
        try:
            request = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*"})
            with urllib.request.urlopen(request, timeout=40) as response:
                body = response.read()
                charset = response.headers.get_content_charset() or "utf-8"
            if body.startswith(b"\x1f\x8b"):
                body = gzip.decompress(body)  # some servers compress without being asked
            page = parse_pdf(body) if body.startswith(b"%PDF") else parse_html(body.decode(charset, "replace"))
            if not page.is_pdf and page.text.count("\ufffd") > len(page.text) / 100:
                return "the page didn't arrive as readable text"
            if len(page.words[0].split()) < FEWEST_WORDS:
                return "almost no text on the page: it may block scripts, or be built by one"
            return page
        except urllib.error.HTTPError as exc:
            reason = f"HTTP {exc.code}"
            if exc.code in (404, 410):
                break
        except Exception as exc:  # a timeout, a dropped connection, a broken PDF
            reason = f"{type(exc).__name__}: {exc}"
    return reason


def read(url: str) -> Page:
    page = _read(url)
    if isinstance(page, str):
        raise Unreadable(page)
    return page


# ---------------------------------------------------------------- matching

def holds(page: Page, quote: str) -> bool:
    want = normalize(quote)
    if not want:
        return False
    if page.is_pdf:  # PDF text comes out with stray spaces inside words
        return want.replace(" ", "") in page.words[0].replace(" ", "")
    if any(f" {want} " in f" {words} " for words in page.words):
        return True
    cells = [normalize(c) for c in quote.strip(" |").split("|")]
    return len(cells) > 1 and any(
        all(cell in row[start + i] for i, cell in enumerate(cells))
        for row in page.rows for start in range(len(row) - len(cells) + 1))


def nearest(page: Page, quote: str) -> str:
    """The closest text on the page, so a failure shows what the page says instead."""
    want, have = normalize(quote).split(), page.words[-1].split()
    match = difflib.SequenceMatcher(None, want, have, autojunk=False).find_longest_match()
    start = max(0, match.b - match.a)
    return " ".join(have[start:start + len(want) + 8])


def check_quote(ev: dict, strict: bool = False) -> Result:
    """Strict also reads the archived copy, which must hold the same words."""
    def result(state: str, note: str = "") -> Result:
        return Result(state, ev["field"], ev["quote"], ev["url"], note)

    copy = ev.get("archive_url")
    if ev.get("replaced"):  # the vendor's old wording: only the archived copy can still prove it
        try:
            if not holds(read(copy), ev["quote"]):
                return result("missing", f"not in the archived copy {copy}")
        except Unreadable as exc:
            return result("unreadable", f"archived copy not read ({exc})")
        try:
            if holds(read(ev["url"]), ev["quote"]):
                return result("missing", 'the page still says this, so it isn\'t "replaced"')
        except Unreadable as exc:
            return result("found", f"page unreadable ({exc}), so not checked that it has stopped saying this")
        return result("found")
    try:
        page = read(ev["url"])
    except Unreadable as exc:
        try:
            if copy and holds(read(copy), ev["quote"]):
                return result("archived", f"page unreadable ({exc}), but the archived copy holds the quote")
        except Unreadable:
            pass
        if str(exc) in ("HTTP 404", "HTTP 410"):
            return result("missing", f"the page is gone ({exc})")
        return result("unreadable", str(exc))
    if not holds(page, ev["quote"]):
        return result("missing", f"closest text: {nearest(page, ev['quote'])}")
    if strict and copy:
        try:
            if not holds(read(copy), ev["quote"]):
                return result("missing", f"not in the archived copy {copy}")
        except Unreadable as exc:
            return result("found", f"archived copy not read ({exc})")
    return result("found")


def check_entry(entry: dict, strict: bool = False) -> list[Result]:
    return [check_quote(ev, strict) for ev in entry["evidence"]]


def load(name: str) -> dict:
    """An entry, or the quotes a guide stores itself. Its other quotes are the entry's, checked there."""
    if name.startswith("guides/"):
        text = (ROOT / f"{name}.md").read_text(encoding="utf-8-sig")
        return {"evidence": guide_format.parse(f"{name}.md", text).own_quotes()}
    return json.loads((ROOT / "entries" / f"{name}.json").read_text(encoding="utf-8"))


def failures(results: list[Result], strict: bool) -> list[Result]:
    return [r for r in results if r.state == "missing" or (strict and r.state == "unreadable")]


def describe(entry_id: str, r: Result) -> str:
    return f'{r.state.upper()}: {entry_id}, {r.field}: "{r.quote}"\n  {r.url}\n  {r.note}'


# ---------------------------------------------------------------- command line

def changed_since(ref: str) -> list[str]:
    done = subprocess.run(["git", "diff", "--name-only", "--diff-filter=d", ref, "--", "entries/", "guides/"],
                          cwd=ROOT, capture_output=True, text=True, check=True)
    lines = done.stdout.splitlines()
    return ([Path(line).stem for line in lines if line.endswith(".json")]
            + [line.removesuffix(".md") for line in lines if line.endswith(".md")])


def everything() -> list[str]:
    return (sorted(p.stem for p in (ROOT / "entries").glob("*.json"))
            + sorted(f"guides/{p.stem}" for p in (ROOT / "guides").glob("*.md")))


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # quotes must survive a Windows console
    ap = argparse.ArgumentParser(description="Check that every stored quote is on the page it cites.")
    ap.add_argument("ids", nargs="*", help="entry ids, or guides/SLUG (default: all)")
    ap.add_argument("--since", metavar="REF", help="only what changed since this git ref; implies --strict")
    ap.add_argument("--strict", action="store_true",
                    help="also fail on a page that can't be read, and check archived copies")
    ap.add_argument("--text", metavar="URL", help="print the page's text and stop")
    args = ap.parse_args(argv)

    if args.text:
        try:
            print(read(args.text).text)
        except Unreadable as exc:
            print(f"Can't read {args.text}: {exc}", file=sys.stderr)
            return 1
        return 0

    strict = args.strict or bool(args.since)
    ids = args.ids or (changed_since(args.since) if args.since else everything())
    count, bad = 0, 0
    for entry_id in ids:
        results = check_entry(load(entry_id), strict)
        count += len(results)
        bad += len(failures(results, strict))
        for r in results:
            if r.note:
                print(describe(entry_id, r))
    guides = sum(i.startswith("guides/") for i in ids)
    print(f"{count} quotes in {len(ids) - guides} entries and {guides} guides checked, {bad} failed.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
