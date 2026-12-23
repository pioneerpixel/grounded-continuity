"""Tiny helpers on top of the standard library's html.parser."""
from html.parser import HTMLParser


class Page(HTMLParser):
    def __init__(self, text: str):
        super().__init__()
        self.tags: list[tuple[str, dict]] = []
        self.rows: list[dict] = []        # home-page <li data-id> rows
        self.text_parts: list[str] = []
        self._section = None
        self._row = None
        self._in_script = False
        self.feed(text)

    # -- parsing
    def handle_starttag(self, tag, attrs):
        a = {k: (v if v is not None else "") for k, v in attrs}
        self.tags.append((tag, a))
        if tag == "script":
            self._in_script = True
        if tag == "ol" and a.get("id"):
            self._section = a["id"]
        if tag == "li" and "data-id" in a:
            self._row = {"attrs": a, "section": self._section, "text": "", "missing": False}
            self.rows.append(self._row)
        if self._row is not None and "data-missing" in a:
            self._row["missing"] = True

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_script = False
        if tag == "li":
            self._row = None
        if tag == "ol":
            self._section = None

    def handle_data(self, data):
        if self._in_script:
            return
        self.text_parts.append(data)
        if self._row is not None:
            self._row["text"] += data

    # -- queries
    @property
    def text(self) -> str:
        return " ".join("".join(self.text_parts).split())

    def attr_values(self, name: str) -> list[str]:
        return [a[name] for _, a in self.tags if name in a]

    def find(self, tag: str, **attrs) -> list[dict]:
        return [a for t, a in self.tags if t == tag and all(a.get(k) == v for k, v in attrs.items())]

    def has_missing_mark(self) -> bool:
        return any(a.get("data-missing") == "source" for _, a in self.tags)


def parse_file(path) -> Page:
    return Page(path.read_text(encoding="utf-8"))
