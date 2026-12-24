"""The quote check and the add-deadline script, on made-up pages. No network calls."""
import copy
import gzip
import importlib.util
import io
import json
import shutil
import urllib.error

import pytest

import build
from conftest import ROOT


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


add = load("add_deadline", ROOT / ".claude/skills/add-deadline/scripts/add_deadline.py")
cq = add.check_quotes  # the same module the script uses

FILLER = "<p>" + "Some other text about the product and its plans. " * 10 + "</p>"
HTML = FILLER + """
<h2>Timeline</h2>
<p>End of <del><strong>December 2026&nbsp;</strong></del> <strong>January 2027</strong>: it <s>stays</s> goes.</p>
<p>We recommend identifying your active apps and <b>starting</b> their migration now. It isn’t optional.</p>
<p>First passage here.</p><p>In between.</p><p>Second passage here.</p>
<script>var hidden = "words only in a script";</script>
<table>
<tr><th>Product<th>Start<th>End
<tr><td><a>Server 2014</a><br><a>Server 2016</a></td><td>May 1, 2016</td><td>January 12, 2027</td></tr>
<tr><td>Server 2019</td><td>May 1, 2019</td><td>January 9, 2029</td></tr>
<tr><td>Server 2022</td><td><local-time timezone="x" format="date" datetime="1/13/2032 6:59:59 AM">1/13/2032 6:59:59 AM</local-time></td></tr>
</table>
"""
PAGE = cq.parse_html(HTML)


@pytest.mark.parametrize("quote", [
    "We recommend identifying your active apps and starting their migration now.",
    "It isn't optional",
    "End of January 2027: it goes.",          # the date next to it is crossed out
    "Server 2016 | May 1, 2016 | January 12, 2027",
    "| Server 2019 | May 1, 2019 | January 9, 2029 |",
    "Server 2022 | Jan 13, 2032",             # what the page's script shows
    "Server 2022 | 1/13/2032 6:59:59 AM",     # what the page holds
])
def test_exact_quotes_pass(quote):
    assert cq.holds(PAGE, quote)


@pytest.mark.parametrize("quote", [
    "identify your active apps and starting their migration now",  # grammar "fixed"
    "We recommend starting their migration now",                   # words left out
    "It is optional",                                              # meaning reversed
    "First passage here. Second passage here.",                    # two passages joined
    "First passage here... Second passage here.",
    "words only in a script",
    "End of December 2026",                                        # crossed out
    "it stays",
    "tive apps and starting their migra",                          # parts of words
    "Server 2016 | January 12, 2027",                              # a column left out
    "Server 2016 | May 1, 2019 | January 9, 2029",                 # another product's row
    "Server 2016 | May 1, 2016 | January 13, 2027",
    "", " | ",
])
def test_altered_quotes_fail(quote):
    assert not cq.holds(PAGE, quote)


def test_pdf_text_may_have_stray_spaces():
    page = cq.Page("", (cq.normalize("RamQuest CC E October 1 , 2027 D ecember 3 1 , 2027"),), [], is_pdf=True)
    assert cq.holds(page, "RAMQUEST CCE | October 1, 2027 | December 31, 2027")
    assert not cq.holds(page, "RAMQUEST CCE | October 1, 2027 | December 30, 2027")


def test_a_failure_shows_the_closest_text():
    assert "identifying your active apps" in cq.nearest(PAGE, "identify your active apps and starting")


# ---- fetching

class Response(io.BytesIO):
    class headers:
        @staticmethod
        def get_content_charset():
            return "utf-8"


@pytest.fixture
def web(monkeypatch):
    """A made-up web: {url: body or HTTP error code}."""
    pages = {}

    def urlopen(request, timeout):
        body = pages[request.full_url]
        if isinstance(body, int):
            raise urllib.error.HTTPError(request.full_url, body, "x", {}, None)
        return Response(body)

    monkeypatch.setattr(cq.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(cq.time, "sleep", lambda s: None)
    cq._read.cache_clear()
    yield pages
    cq._read.cache_clear()


URL, COPY = "https://learn.microsoft.com/x", "https://web.archive.org/web/20261217000000/https://learn.microsoft.com/x"


@pytest.mark.parametrize("live, copy_, state, strict_ok", [
    (HTML.encode(), None, "found", True),
    (gzip.compress(HTML.encode()), None, "found", True),
    (FILLER.encode(), None, "missing", False),
    (404, None, "missing", False),
    (403, None, "unreadable", False),
    (b"<p>Access denied</p>", None, "unreadable", False),
    (b"\xff\xfe\xfd " * 100, None, "unreadable", False),
    (403, HTML.encode(), "archived", True),
    (403, FILLER.encode(), "unreadable", False),
    (HTML.encode(), FILLER.encode(), "missing", False),   # the copy we link to must hold it too
    (HTML.encode(), 429, "found", True),
])
def test_states(web, live, copy_, state, strict_ok):
    ev = {"field": "date", "quote": "First passage here.", "url": URL}
    web[URL] = live
    if copy_ is not None:
        ev["archive_url"], web[COPY] = COPY, copy_
    result = cq.check_quote(ev, strict=True)
    assert result.state == state
    assert (cq.failures([result], strict=True) == []) is strict_ok
    if state == "unreadable":
        assert cq.failures([result], strict=False) == []  # a blocked page is no proof of a change


@pytest.mark.parametrize("live, copy_, state", [
    (FILLER.encode(), HTML.encode(), "found"),
    (404, HTML.encode(), "found"),
    (FILLER.encode(), FILLER.encode(), "missing"),
    (FILLER.encode(), 429, "unreadable"),
    (HTML.encode(), HTML.encode(), "missing"),   # the page still says it
])
def test_replaced_wording_is_proven_by_the_archived_copy(web, live, copy_, state):
    web[URL], web[COPY] = live, copy_
    ev = {"field": "changes", "quote": "First passage here.", "url": URL, "archive_url": COPY, "replaced": True}
    result = cq.check_quote(ev)
    assert result.state == state
    assert ("not checked" in result.note) == (live == 404)


def test_review_sheet_doesnt_link_replaced_wording_to_the_page():
    ev = {"field": "changes", "quote": "Old words.", "url": URL, "archive_url": COPY, "replaced": True}
    entry = json.loads((ROOT / "entries" / "exchange-online-smtp-auth-basic-auth.json").read_text(encoding="utf-8"))
    sheet = add.review_sheet({**entry, "evidence": [ev]})
    assert f"(earlier wording, since changed: [archived copy]({COPY}))" in sheet
    assert f"({URL})" not in sheet


# ---- adding an entry

@pytest.fixture
def project(tmp_path, monkeypatch, web):
    """A copy of the project without one entry, and that entry as a draft whose quotes are all online."""
    root = tmp_path / "proj"
    shutil.copytree(ROOT, root, ignore=shutil.ignore_patterns(
        "dist", "__pycache__", ".pytest_cache", ".git", ".claude", ".github", "private"))
    monkeypatch.setattr(add, "ROOT", root)
    path = root / "entries" / "verizon-email-to-text-shutdown.json"
    entry = json.loads(path.read_text(encoding="utf-8"))
    path.unlink()
    for ev in entry["evidence"]:
        ev.pop("archive_url", None)
        web[ev["url"]] = web.get(ev["url"], FILLER.encode()) + f"<p>{build.esc(ev['quote'])}</p>".encode()

    def run(draft):
        file = tmp_path / "draft.json"
        file.write_text(json.dumps(draft), encoding="utf-8")
        return add.main([str(file), "--sheet", str(tmp_path / "sheet.md")])

    return run, entry, path, tmp_path / "sheet.md"


def test_a_confirmed_entry_is_written_with_a_review_sheet(project, today):
    run, entry, path, sheet = project
    draft = copy.deepcopy(entry)
    draft["last_checked"] = "2020-01-01"
    draft = dict(reversed(draft.items()))
    assert run(draft) == 0
    text = path.read_text(encoding="utf-8")
    written = json.loads(text)
    assert written["last_checked"] == today.isoformat()
    assert {ev["retrieved_on"] for ev in written["evidence"]} == {today.isoformat()}
    assert list(written) == [k for k in build.load_schema(ROOT)["properties"] if k in written]
    review = sheet.read_text(encoding="utf-8")
    assert entry["what_breaks"] in review
    assert all(ev["quote"] in review for ev in entry["evidence"])


@pytest.mark.parametrize("mutate, says", [
    (lambda e: e.update(source_url=None), "needs a source_url"),
    (lambda e: e["evidence"][0].update(quote=e["evidence"][0]["quote"] + " and more"), "could not be confirmed"),
    (lambda e: e.update(evidence=[]), "has no CONFIRMED quote"),
    (lambda e: e.update(date="2027-04-30"), "is not written in any CONFIRMED date quote"),
    (lambda e: e.pop("summary"), "summary is missing"),
    (lambda e: e.update(id="gmail-gmailify-pop-fetch-removed"), "already exists"),
])
def test_an_unproven_entry_is_refused_and_nothing_is_written(project, capsys, mutate, says):
    run, entry, path, sheet = project
    before = sorted(p.name for p in path.parent.iterdir())
    mutate(entry)
    assert run(entry) == 1
    assert says in capsys.readouterr().out
    assert sorted(p.name for p in path.parent.iterdir()) == before and not sheet.exists()


def test_a_page_that_cannot_be_read_is_refused(project, web, capsys):
    run, entry, path, _ = project
    web.update({url: 403 for url in web})
    assert run(entry) == 1
    assert "UNREADABLE" in capsys.readouterr().out and not path.exists()
