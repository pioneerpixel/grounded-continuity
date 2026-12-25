"""Built HTML: pages exist, sorting, sections, links, JSON, no JavaScript."""
import calendar
import json
import re
from datetime import date
from urllib.parse import urlsplit

import pytest
from jsonschema import Draft202012Validator

import build
from conftest import ROOT
from htmlutil import parse_file


def latest_check() -> date:
    """The latest last_checked/retrieved_on in the data: the earliest date a build may run on."""
    days = []
    for path in (ROOT / "entries").glob("*.json"):
        e = json.loads(path.read_text(encoding="utf-8"))
        days += [e["last_checked"]] if e["last_checked"] else []
        days += [ev["retrieved_on"] for ev in e["evidence"]]
    return max(date.fromisoformat(d) for d in days)


FIRST_DAY = latest_check()
HOME_DATES = [FIRST_DAY, date(2027, 1, 1), date(2027, 1, 13),
              date(2027, 2, 2), date(2027, 10, 14)]


def all_pages(site_dir):
    return sorted(site_dir.rglob("*.html"))


def home(site_dir):
    return parse_file(site_dir / "index.html")


def test_every_entry_has_a_page_and_a_home_row(site_dir, entries):
    ids = {e["id"] for e in entries}
    for i in ids:
        assert (site_dir / "deadlines" / i / "index.html").is_file(), f"no page for {i}"
    row_ids = {r["attrs"]["data-id"] for r in home(site_dir).rows}
    assert row_ids == ids
    linked = {h for h in home(site_dir).attr_values("href") if h.startswith("/deadlines/")}
    assert linked == {f"/deadlines/{i}/" for i in ids}
    on_disk = {p.name for p in (site_dir / "deadlines").iterdir()}
    assert on_disk == ids, "a page exists with no entry"


def test_missing_source_is_visibly_marked(site_dir, entries):
    rows = {r["attrs"]["data-id"]: r for r in home(site_dir).rows}
    for e in entries:
        page = parse_file(site_dir / "deadlines" / e["id"] / "index.html")
        if e["source_url"] is None:
            assert page.has_missing_mark(), f"{e['id']}: entry page lacks data-missing=source"
            assert rows[e["id"]]["missing"], f"{e['id']}: home row lacks its tag"
            assert "Source link not yet added" in page.text
        else:
            assert not page.has_missing_mark()
            assert not rows[e["id"]]["missing"]
            assert e["source_url"] in page.attr_values("href")


def test_lists_are_sorted(site_dir):
    rows = home(site_dir).rows
    up = [r["attrs"]["data-sort-date"] for r in rows if r["section"] == "upcoming"]
    gone = [r["attrs"]["data-sort-date"] for r in rows if r["section"] == "passed"]
    assert up == sorted(up)
    assert gone == sorted(gone, reverse=True)


@pytest.mark.parametrize("on", HOME_DATES, ids=str)
def test_entries_are_in_the_right_section(tmp_path, entries, on):
    out = tmp_path / "dist"
    build.build_site(ROOT, out, on)
    rows = {r["attrs"]["data-id"]: r for r in home(out).rows}
    for e in entries:
        if e["date_precision"] == "day":
            last = date.fromisoformat(e["date"])
        else:
            y, m = map(int, e["date"].split("-"))
            last = date(y, m, calendar.monthrange(y, m)[1])
        expected = "passed" if on > last else "upcoming"
        assert rows[e["id"]]["section"] == expected, (e["id"], str(on))
        assert rows[e["id"]]["attrs"]["data-status"] == expected
    doc = [r["attrs"]["data-sort-date"] for r in home(out).rows if r["section"] == "upcoming"]
    assert doc == sorted(doc)
    doc = [r["attrs"]["data-sort-date"] for r in home(out).rows if r["section"] == "passed"]
    assert doc == sorted(doc, reverse=True)


def test_both_sections_are_exercised(tmp_path):
    out = tmp_path / "dist"
    build.build_site(ROOT, out, date(2027, 1, 14))
    sections = {r["section"] for r in home(out).rows}
    assert sections == {"upcoming", "passed"}
    page = parse_file(out / "deadlines" / "windows-server-2016-extended-support-end" / "index.html")
    assert "This date has passed." in page.text


def test_empty_section_says_none(tmp_path):
    out = tmp_path / "dist"
    build.build_site(ROOT, out, FIRST_DAY)
    assert "None right now." in home(out).text  # Already passed is empty on this date


def resolve(site_dir, page_path, href):
    parts = urlsplit(href)
    if parts.scheme or href.startswith("//") or href.startswith("mailto:"):
        return None
    path = parts.path or "/" + page_path.relative_to(site_dir).as_posix()
    target = site_dir / path.lstrip("/")
    if path.endswith("/"):
        target = target / "index.html"
    return target


def test_internal_links_resolve(site_dir):
    for page_path in all_pages(site_dir):
        page = parse_file(page_path)
        ids = set(page.attr_values("id"))
        for href in page.attr_values("href") + page.attr_values("src"):
            if href.startswith("#"):
                assert href[1:] in ids, f"{page_path.name}: no anchor {href}"
                continue
            target = resolve(site_dir, page_path, href)
            if target is not None:
                assert target.is_file(), f"{page_path}: broken link {href}"


def test_deadlines_json_matches_entries_and_schema(site_dir, entries):
    data = json.loads((site_dir / "deadlines.json").read_text(encoding="utf-8"))
    assert data["schema_version"] == "1"
    assert data["site"] == "Grounded Continuity"
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", data["generated_on"])
    assert {e["id"] for e in data["entries"]} == {e["id"] for e in entries}
    by_id = {e["id"]: e for e in entries}
    schema = json.loads((site_dir / "schema" / "entry.schema.json").read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    for e in data["entries"]:
        assert e["status"] in ("upcoming", "passed")
        rest = {k: v for k, v in e.items() if k != "status"}
        assert rest == by_id[e["id"]]
        assert not list(validator.iter_errors(rest))
    order = [e["id"] for e in data["entries"]]
    assert order == [r["attrs"]["data-id"] for r in home(site_dir).rows]


def test_no_javascript(site_dir):
    for page_path in all_pages(site_dir):
        page = parse_file(page_path)
        for script in page.find("script"):
            assert script == {"type": "application/ld+json"}, f"{page_path.name} has a <script>"
        for _, attrs in page.tags:
            assert not any(k.startswith("on") for k in attrs), f"{page_path.name} has {attrs}"


def test_kind_labels(site_dir, entries):
    rows = {r["attrs"]["data-id"]: r for r in home(site_dir).rows}
    label = {"stops_working": "Stops working", "support_ends": "Support ends"}
    for e in entries:
        assert label[e["kind"]] in rows[e["id"]]["text"]
        page = parse_file(site_dir / "deadlines" / e["id"] / "index.html")
        assert label[e["kind"]] in page.text


def test_source_rules(site_dir, site):
    for page_path in all_pages(site_dir):
        for a in parse_file(page_path).find("a"):
            href = a.get("href", "")
            ours = (site["base_url"] + "/", site["repo_url"] + "/")
            if href.startswith("https://web.archive.org/"):
                href = href.split("/", 5)[5]  # an archived copy counts as the page it copies
            if href.startswith("https://") and not href.startswith(ours):
                assert build.url_problem(href, site) is None, f"{page_path.name}: {href}"


def test_fixed_text_on_every_page(site_dir, site):
    for page_path in all_pages(site_dir):
        text = parse_file(page_path).text
        for key in ("disclaimer", "about"):
            assert site[key] in text, f"{page_path.name} lacks {key}"
        assert "Spotted a wrong date or a broken link? Email" in text
        assert "Page last built on" in text
        # "Facts only" is true of the entries, not of our own guides
        assert (site["tagline"] in text) is ("guides" not in page_path.relative_to(site_dir).parts), page_path
        assert "Data: deadlines.json" in text


def test_ask_it_line_on_entry_pages(site_dir, entries, site):
    for e in entries:
        text = parse_file(site_dir / "deadlines" / e["id"] / "index.html").text
        assert site["ask_it_line"] in text


def test_email_is_not_plain_text_in_source(site_dir, site):
    raw = (site_dir / "index.html").read_text(encoding="utf-8")
    assert site["email"] not in raw
    assert "&#103;&#114;&#111;&#117;&#110;&#100;" in raw


def test_404_and_assets(site_dir):
    page = parse_file(site_dir / "404.html")
    assert "That page isn't here." in page.text
    assert "/" in page.attr_values("href")
    assert (site_dir / "style.css").is_file()
    assert (site_dir / "schema" / "entry.schema.json").is_file()


def test_replaced_wording_links_only_to_the_archived_copy(entries):
    e = next(e for e in entries if any(ev.get("replaced") for ev in e["evidence"]))
    ev = next(ev for ev in e["evidence"] if ev.get("replaced"))
    e = {**e, "evidence": sorted(e["evidence"], key=lambda x: not x.get("replaced"))}  # old wording first
    out = build.proof(e, "changes")
    # once, under its own quote: the "From ..." line must not borrow it
    assert out.count(build.esc(build.highlight_url(ev["archive_url"], ev["quote"]))) == 1
    assert build.esc(build.highlight_url(ev["url"], ev["quote"])) + '"' not in out.replace(ev["archive_url"], "")
    assert "Earlier wording, since changed" in out


def test_pages_are_small(site_dir):
    css = (site_dir / "style.css").stat().st_size
    for page_path in all_pages(site_dir):
        assert page_path.stat().st_size + css < 40 * 1024, page_path


def test_tone_rules(site_dir):
    banned = ["you must", "you will be fine", "this fixes", "to avoid problems", "act now",
              "urgent", "!"]
    for page_path in all_pages(site_dir):
        text = parse_file(page_path).text.lower()
        for b in banned:
            assert b not in text, f"{page_path.name}: contains {b!r}"


def test_build_fails_on_bad_entry_without_writing(tmp_path, today):
    import shutil
    work = tmp_path / "proj"
    shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns("dist", "__pycache__", ".pytest_cache", ".git"))
    bad = work / "entries" / "bad-one.json"
    bad.write_text("{}", encoding="utf-8")
    out = tmp_path / "out"
    with pytest.raises(build.BuildError) as exc:
        build.build_site(work, out, today)
    assert any(line.startswith("entries/bad-one.json: ") for line in exc.value.errors)
    assert not out.exists()


def test_missing_source_mark_appears_when_a_source_is_null(sourceless):
    out, entry_id = sourceless
    page = parse_file(out / "deadlines" / entry_id / "index.html")
    assert page.find("p", **{"class": "missing", "data-missing": "source"})
    assert "Source link not yet added." in page.text
    row = {r["attrs"]["data-id"]: r for r in home(out).rows}[entry_id]
    assert row["missing"] and "Source not yet added" in row["text"]
    others = [r for r in home(out).rows if r["attrs"]["data-id"] != entry_id]
    assert not any(r["missing"] for r in others)


# which evidence fields back which part of an entry page
PARTS = [("changes",), ("what_breaks",), ("who_is_affected",), ("what_to_do",), ("date", "time", "other_dates")]


def test_each_quote_is_shown_once_with_the_claim_it_backs(site_dir, entries):
    for e in entries:
        raw = (site_dir / "deadlines" / e["id"] / "index.html").read_text(encoding="utf-8")
        shown = [{(ev["quote"], ev["url"]) for ev in e["evidence"] if ev["field"] in part}
                 for part in PARTS if part != ("changes",) or e["changes"]]
        assert raw.count("<blockquote>") == sum(map(len, shown))
        assert raw.count('class="cite"') == sum(len({url for _, url in part}) for part in shown)
        assert raw.count("<details>") == raw.count('class="see"') == sum(map(bool, shown))
        for ev in e["evidence"]:
            assert build.esc(ev["quote"]) in raw
            assert build.esc(build.highlight_url(ev["url"], ev["quote"])) in raw


@pytest.mark.parametrize("words, target", [
    ("Use a desktop mail app", "Use%20a%20desktop%20mail%20app"),
    ("Warning: SMS is retiring", "SMS%20is%20retiring"),
    ("a well-known, short one", "a%20well%2Dknown%2C%20short%20one"),
    ("ESU Year 1 | Jan 13, 2027 | Jan 11, 2028", "ESU%20Year%201-,Jan%2013%2C%202027,Jan%2011%2C%202028"),
    ("SQL Server 2017 | October 12, 2027", "SQL%20Server%202017-,October%2012%2C%202027"),
    (" ".join(f"w{i}" for i in range(30)), "w0%20w1%20w2%20w3,w26%20w27%20w28%20w29"),
])
def test_highlight_links(words, target):
    assert build.highlight_url("https://example.com/x?a=1", words) == f"https://example.com/x?a=1#:~:text={target}"


def test_build_refuses_to_delete_the_project(today):
    with pytest.raises(build.BuildError, match="refusing to delete"):
        build.build_site(ROOT, ROOT, today)
    assert (ROOT / "entries").is_dir()


def test_cloudflare_pages_output_is_static_only(site_dir):
    """Pages serves dist/ as plain files: a top-level 404.html and no Pages Functions."""
    assert (site_dir / "404.html").is_file()
    for banned in ("functions", "_worker.js", "_routes.json", "wrangler.jsonc", "wrangler.toml"):
        assert not (ROOT / banned).exists(), f"{banned}: Pages would run Worker code or use this file"
        assert not (site_dir / banned).exists(), f"dist/{banned}"


def test_one_h1_per_page_and_heading_order(site_dir):
    import re
    for p in all_pages(site_dir):
        html = p.read_text(encoding="utf-8")
        levels = [int(m) for m in re.findall(r"<h([1-6])[ >]", html)]
        assert levels.count(1) == 1, f"{p.name}: expected exactly one h1"
        assert levels[0] == 1
        for a, b in zip(levels, levels[1:]):
            assert b <= a + 1, f"{p}: heading jumps from h{a} to h{b}"


def test_time_and_zone_shown_where_entry_has_them(site_dir, entries, site):
    """The exact time is on the entry page; list rows leave it out."""
    for e in entries:
        page = parse_file(site_dir / "deadlines" / e["id"] / "index.html")
        if e["time"]:
            assert build.fmt_time_line(e, site) in page.text
        else:
            assert "Time" not in [w for w in page.text.split("Kind")[0].split()]
    assert "Pacific time" not in home(site_dir).text


def test_key_facts(site_dir, entries):
    for e in entries:
        page = parse_file(site_dir / "deadlines" / e["id"] / "index.html")
        assert page.find("time", datetime=e["date"])
        assert page.find("div", id="source")
        for od in e["other_dates"]:
            assert f"{build.fmt_date(od['date'])}: {od['applies_to']}" in page.text
        if e["source_url"] and e["source_last_updated"]:
            day = build.fmt_day(build.parse_day(e["source_last_updated"]))
            assert f"Vendor page last updated {day}" in page.text


def test_vendor_pages(site_dir, entries):
    expected = build.vendor_pages(entries)
    assert "Microsoft" in expected
    assert {p.name for p in (site_dir / "vendors").iterdir()} == {build.vendor_slug(v) for v in expected}
    for vendor in expected:
        path = f"/vendors/{build.vendor_slug(vendor)}/"
        page = parse_file(site_dir / path.lstrip("/") / "index.html")
        assert {r["attrs"]["data-id"] for r in page.rows} == {e["id"] for e in entries if e["vendor"] == vendor}
        assert home(site_dir).find("a", href=path)


def test_header_on_every_page(site_dir):
    for page_path in all_pages(site_dir):
        page = parse_file(page_path)
        assert page.find("a", href="#main") and page.find("main", id="main")
        assert page.find("nav", **{"aria-label": "Main"})
        assert page.find("a", href="/about/")


def test_header_marks_the_section_a_page_is_in(site_dir, guided):
    for folder, guides in ((site_dir, (site_dir / "guides").exists()), (guided["published"], True)):
        for page_path in all_pages(folder):
            nav = page_path.read_text(encoding="utf-8").split('<nav aria-label="Main">')[1].split("</nav>")[0]
            assert re.findall(r">([^<>]+)</a>", nav) == ["Deadlines"] + ["Guides"] * guides + ["About"]
            marked = re.findall(r'aria-current="(\w+)">([^<]+)<', nav)
            where = page_path.relative_to(folder).as_posix()
            section = {"deadlines": "Deadlines", "vendors": "Deadlines", "index.html": "Deadlines",
                       "guides": "Guides", "about": "About"}.get(where.split("/")[0])
            exact = where in ("index.html", "guides/index.html", "about/index.html")
            assert marked == ([("page" if exact else "true", section)] if section else []), where
