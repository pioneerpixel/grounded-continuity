"""Read a guide file, guides/SLUG.md: a header, then a small and strict part of Markdown.

Anything outside the format is an error with its line number, never a guess, so a guide can't
go out half formatted. This module knows only the format. build.py checks what a guide says
against the entries, and tools/check_quotes.py reads the guide's own quotes from here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple

HEADER = ("title", "description", "for", "topic", "reviewed", "entries", "status")
# {name} alone on a line puts in the entry's own text for these
BLOCK_FACTS = ("what_breaks", "who_is_affected", "what_to_do", "other_dates", "date_note")
# {name} inside a sentence puts in a few words for these
INLINE_FACTS = ("date", "other_date", "time", "vendor", "product")

_ALONE = re.compile(r"\{([^{}]*)\}")
_ITEM = re.compile(r"(-|\d{1,2}\.) +(\S.*)")
_SOURCE = re.compile(r"(source|read|archive):\s*(\S*)")
_INLINE = re.compile(r"\*\*(?P<bold>[^*]+)\*\*|\[(?P<label>[^\[\]]+)\]\((?P<url>[^()\s]+)\)|\{(?P<fact>[^{}]*)\}")
_NOT_ALLOWED = [
    (re.compile(r"\*"), "a * that isn't part of **bold**"),
    (re.compile(r"(?<!\w)_+[^\s_][^_]*_+(?!\w)"), "underscores for emphasis: use **bold**"),
    (re.compile(r"`"), "a backtick"),
    (re.compile(r"[{}]"), "a curly bracket that isn't part of a {fact}"),
    (re.compile(r"\]\("), "a link that isn't written [words](/page/)"),
    (re.compile(r"<[A-Za-z/!?]"), "HTML"),
    (re.compile(r"&(?:#\d+|#x[0-9a-fA-F]+|[a-z]{2,8});"), "an HTML code: type the character itself"),
    (re.compile(r"\S@\S+\.\w"), "an email address: the contact line at the end already has ours"),
    (re.compile(r"https?://|www\.", re.I), "a bare web address: write [words](address)"),
]


class Block(NamedTuple):
    kind: str                        # heading, text, bullets, steps, quote or fact
    line: int
    text: str = ""                   # for a fact, its name
    items: tuple[tuple[int, str], ...] = ()
    source: str = ""                 # a quote the entry doesn't hold: where it is, and when it was read
    read: str = ""
    archive: str = ""


@dataclass
class Guide:
    file: str                        # guides/SLUG.md, for messages
    slug: str
    header: dict[str, str] = field(default_factory=dict)
    lines: dict[str, int] = field(default_factory=dict)
    blocks: list[Block] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def bad(self, line: int, msg: str) -> None:
        self.errors.append(f"{self.file}, line {line}: {msg}")

    @property
    def published(self) -> bool:
        return self.header.get("status") == "published"

    def texts(self) -> list[tuple[int, str]]:
        """Every piece of our own wording in the body, with its line."""
        out = []
        for b in self.blocks:
            if b.kind in ("heading", "text"):
                out.append((b.line, b.text))
            out += b.items
        return out

    def own_quotes(self) -> list[dict]:
        """Quotes stored in the guide itself, in the same form as an entry's evidence."""
        found = []
        for b in self.blocks:
            if b.kind == "quote" and b.source:
                ev = {"field": f"line {b.line}", "quote": b.text, "url": b.source, "page_last_updated": None,
                      "retrieved_on": b.read, "status": "CONFIRMED"}
                found.append(ev | ({"archive_url": b.archive} if b.archive else {}))
        return found


def without_comments(guide: Guide, text: str) -> str:
    """Blank out <!-- comments -->, keeping the line numbers. A comment that isn't closed properly fails."""
    out, pos = [], 0

    def line(at: int) -> int:
        return text.count("\n", 0, at) + 1

    while (start := text.find("<!--", pos)) >= 0:
        out.append(text[pos:start])
        end = text.find("-->", start + 4)
        inner = text[start + 4:] if end < 0 else text[start + 4:end]
        out.append("\n" * inner.count("\n"))
        if text.startswith("<!-->", start):
            guide.bad(line(start), "<!--> hides everything up to the next -->: write <!-- a note -->")
        if end < 0:
            guide.bad(line(start), "this comment is never closed with -->")
            return "".join(out)
        if "<!--" in inner:
            guide.bad(line(start), "this comment has another comment inside it, so part of it would be published")
        pos = end + 3
    rest = text[pos:]
    out.append(rest)
    done = "".join(out)
    if "-->" in done:
        guide.bad(done.count("\n", 0, done.find("-->")) + 1, "--> with no comment open before it")
    return done


def parse(file: str, text: str) -> Guide:
    guide = Guide(file, Path(file).stem)
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", guide.slug):
        guide.errors.append(f"{file}: the filename becomes the web address, "
                            "so use only lowercase letters, digits and hyphens")
    lines = list(enumerate(without_comments(guide, text).split("\n"), 1))
    while lines and not lines[0][1].strip():
        lines.pop(0)
    marks = [i for i, (_, s) in enumerate(lines) if s.strip() == "---"]
    if len(marks) < 2 or marks[0] != 0:
        guide.errors.append(f"{file}: must start with a header between two --- lines")
        return guide
    read_header(guide, lines[1:marks[1]])
    read_body(guide, lines[marks[1] + 1:])
    header = [(guide.lines[k], guide.header[k]) for k in ("title", "description", "for") if k in guide.header]
    for n, words in header + guide.texts():
        check_inline(guide, n, words)
    return guide


def read_header(guide: Guide, lines: list[tuple[int, str]]) -> None:
    for n, raw in lines:
        if not raw.strip():
            continue
        key, colon, value = raw.partition(":")
        key = key.strip()
        if not colon or key not in HEADER:
            guide.bad(n, f"{raw.strip()!r} is not a header line. Each is one of these, on one line: "
                         + ", ".join(f"{k}:" for k in HEADER))
        elif key in guide.header:
            guide.bad(n, f"{key} is given twice")
        else:
            guide.header[key] = value.strip()
            guide.lines[key] = n
    missing = [k for k in HEADER if k not in guide.header]
    if missing:
        guide.errors.append(f"{guide.file}: the header has no {', '.join(missing)}")


def read_body(guide: Guide, lines: list[tuple[int, str]]) -> None:
    kind, start, parts = "", 0, []  # the block being read, and its lines

    def close() -> None:
        nonlocal kind
        if kind == "quote":
            guide.blocks.append(read_quote(guide, start, parts))
        elif kind in ("bullets", "steps"):
            guide.blocks.append(Block(kind, start, items=tuple((n, " ".join(words)) for n, words in parts)))
        elif kind:
            guide.blocks.append(Block(kind, start, " ".join(parts)))
        kind = ""

    def begin(new: str, n: int) -> None:
        nonlocal kind, start, parts
        close()
        kind, start, parts = new, n, []

    for n, raw in lines:
        s = raw.strip()
        item, alone = _ITEM.fullmatch(s), _ALONE.fullmatch(s)
        indented = raw[:1] in (" ", "\t")
        if not s:
            close()
        elif s.startswith("#"):
            if not re.match(r"## +\S", s):
                guide.bad(n, 'a heading is "## " and its words; no other level is used')
            begin("heading", n)
            parts.append(s.lstrip("#").strip())
            close()
        elif s.startswith(">"):
            if kind != "quote":
                begin("quote", n)
            parts.append((n, s[1:].strip()))
        elif kind == "quote":
            guide.bad(n, "start every line of a quote with >, or leave a blank line after it")
        elif item and indented and kind in ("bullets", "steps"):
            guide.bad(n, "a list inside a list isn't supported")
        elif item and not (kind == "text" and item[1] not in ("-", "1.")):  # "50. mailboxes" wrapped
            new = "bullets" if item[1] == "-" else "steps"
            if kind != new:
                begin(new, n)
            parts.append((n, [item[2]]))
        elif kind in ("bullets", "steps"):
            if indented:
                parts[-1][1].append(s)
            else:
                guide.bad(n, "indent this line to continue the list item, or leave a blank line before it")
        elif alone and alone[1].strip().split(".")[-1] in BLOCK_FACTS:
            begin("fact", n)
            parts.append(alone[1].strip())
            close()
        elif re.match(r"[*+] |```|~~~|\||!\[|([-=*_])\1{2,}$", s):
            guide.bad(n, f"{s[:20]!r} isn't supported. Use ## headings, paragraphs, - or 1. lists, > quotes, "
                         "**bold** and [links](/about/)")
        else:
            if kind != "text":
                begin("text", n)
            parts.append(s)
    close()


def read_quote(guide: Guide, start: int, parts: list[tuple[int, str]]) -> Block:
    words, about = [], {}
    for n, s in parts:
        m = _SOURCE.fullmatch(s)
        if m:
            if m[1] in about or not m[2]:
                guide.bad(n, f"{m[1]}: needs one value, given once")
            about[m[1]] = m[2]
        elif about and s:
            guide.bad(n, "the quote's words come first, then source:, read: and archive:")
        elif s:
            words.append(s)
    if not words:
        guide.bad(start, "a quote with no words")
    if about and not (about.get("source") and about.get("read")):
        guide.bad(start, "a quote with its own source needs both a source: line and a read: line")
    return Block("quote", start, " ".join(words), (), about.get("source", ""), about.get("read", ""),
                 about.get("archive", ""))


def inline(text: str) -> list[tuple]:
    """("text", words), ("fact", name), ("kept", words), ("bold", parts) and ("link", parts, url), in order."""
    out, pos = [], 0
    for m in _INLINE.finditer(text):
        out.append(("text", text[pos:m.start()]))
        if m["bold"]:
            out.append(("bold", inline(m["bold"])))
        elif m["label"]:
            out.append(("link", inline(m["label"]), m["url"]))
        elif m["fact"].startswith("keep:"):  # {keep: since 2020}: our own words, not a date from an entry
            out.append(("kept", m["fact"].removeprefix("keep:").strip()))
        else:
            out.append(("fact", m["fact"]))
        pos = m.end()
    out.append(("text", text[pos:]))
    return [part for part in out if part != ("text", "")]


def walk(parts: list[tuple]):
    """Every part, with the ones inside bold and links too."""
    for part in parts:
        yield part
        if part[0] in ("bold", "link"):
            yield from walk(part[1])


def check_inline(guide: Guide, line: int, text: str) -> None:
    for part in walk(inline(text)):
        if part[0] == "text":
            for pattern, what in _NOT_ALLOWED:
                if pattern.search(part[1]):
                    guide.bad(line, f"{what}, in {part[1].strip()[:60]!r}")
                    break


def read_guides(root: Path) -> tuple[list[Guide], list[str]]:
    """Every guides/*.md, parsed. A file that can't be a guide is an error, so none is skipped silently."""
    guides, errors = [], []
    for path in sorted((root / "guides").glob("*")):
        file = f"guides/{path.name}"
        if path.name.startswith(".") or path.name.endswith("~"):
            continue  # an editor's own files
        if path.suffix != ".md" or not path.is_file():
            errors.append(f"{file}: only guide files, named SLUG.md, belong in this folder")
            continue
        try:
            guides.append(parse(file, path.read_text(encoding="utf-8-sig")))
        except UnicodeDecodeError:
            errors.append(f"{file}: not saved as UTF-8 text")
    return guides, errors
