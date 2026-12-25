"""Guides: the file format, drafts that never leak, links both ways, and everything else left unchanged."""
import json
import re
import subprocess
import sys
import warnings
import xml.etree.ElementTree as ET

import pytest

import build
import guide_format
from conftest import BACKUP_GUIDE, DRAFT, GUIDE, ROOT, copy_project
from htmlutil import Page, parse_file
from test_quotes import FILLER, cq, web  # noqa: F401  (web is a fixture)
from test_search import SITEMAP_NS, ld_of, meta, title_of

SMTP, EWS = "exchange-online-smtp-auth-basic-auth", "exchange-online-ews-shutdown"
PATH = "/guides/made-up/"


def files(folder) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def guide_page(folder):
    return parse_file(folder / "guides" / "made-up" / "index.html")


# ---- drafts and notes never leak

def test_a_draft_leaves_no_trace(guided):
    assert files(guided["draft"]) == files(guided["none"])
    assert not (guided["draft"] / "guides").exists()
    for name, body in files(guided["draft"]).items():
        assert b"/guides/" not in body and b"SECRET" not in body, name


def test_a_draft_beside_a_published_guide_leaves_no_trace(guided):
    for name, body in files(guided["published"]).items():
        assert "hidden-one" not in name
        assert b"SECRET" not in body and b"hidden-one" not in body and b"<!--" not in body, name


def test_the_real_site_shows_only_published_guides(site_dir, entries, site, today):
    guides, errors = build.load_guides(ROOT, entries, site, today)
    assert not errors
    live = {g["slug"] for g in guides if g["published"]}
    found = site_dir / "guides"
    assert ({p.name for p in found.iterdir() if p.is_dir()} if found.exists() else set()) == live
    for g in guides:
        if not g["published"]:
            assert not [n for n, body in files(site_dir).items() if g["slug"].encode() in body]


def test_the_preview_shows_drafts_marked_and_kept_out_of_search(guided):
    page = parse_file(guided["preview"] / "guides" / "hidden-one" / "index.html")
    assert "SECRET-TITLE (draft)" in page.text and "TODO: SECRET-TEXT" in page.text
    assert "SECRET-TITLE (draft)" in parse_file(guided["preview"] / "guides" / "index.html").text
    for name, body in files(guided["preview"]).items():
        assert b"SECRET-NOTE" not in body and b"SECRET-INLINE" not in body, name
        if name.endswith(".html"):
            shown = Page(body.decode())
            assert "Preview with drafts" in shown.text and shown.find("meta", name="robots", content="noindex"), name


def test_drafts_cannot_be_built_into_dist(tmp_path, today):
    work = copy_project(tmp_path / "proj", {"hidden-one": DRAFT})
    for out in (work / "dist", work / "dist" / "x"):
        with pytest.raises(build.BuildError, match="refusing to put drafts in dist"):
            build.build_site(work, out, today, drafts=True)
        assert not out.exists()


def test_the_deploy_command_never_asks_for_drafts():
    for path in [*(ROOT / ".github").rglob("*.yml"), ROOT / ".gitignore"]:
        assert "--drafts" not in path.read_text(encoding="utf-8")
    assert "preview/" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()


# ---- nothing else changes

def test_publishing_a_guide_leaves_the_rest_of_the_site_alone(guided):
    before, after = files(guided["none"]), files(guided["published"])
    assert set(after) - set(before) == {"guides/index.html", "guides/made-up/index.html",
                                        "guides/no-deadline/index.html"}
    assert set(before) <= set(after)
    pages = {n for n in before if n.endswith(".html")}
    changed = {n for n in before if before[n] != after[n]}
    assert changed <= pages | {"sitemap.xml"}  # so not deadlines.json, the calendars, feed.xml, _redirects or schema

    nav = b'<li><a href="/guides/">Guides</a></li>'
    for name in pages - {"about/index.html"}:
        text = after[name]
        assert text.count(nav) == 1, name
        text = text.replace(nav, b"")
        if any(i in name for i in (SMTP, EWS)):
            text, n = re.subn(rb'<section class="more-from">\n<h2>Our guide</h2>.*?</section>\n', b"", text, flags=re.S)
            assert n == 1, name
        assert text == before[name], name


def test_the_via_rule_covers_guides(guided):
    rules = (guided["published"] / "_redirects").read_text(encoding="utf-8").splitlines()
    assert rules == ["/deadlines / 301", "/deadlines/ / 301", "/via/:source/* /:splat 200"]


# ---- links both ways

def test_guide_and_entries_link_to_each_other(guided, entries):
    page = guide_page(guided["published"])
    for e in entries:
        entry = parse_file(guided["published"] / "deadlines" / e["id"] / "index.html")
        linked = e["id"] in (SMTP, EWS)
        assert bool(page.find("a", href=build.entry_path(e))) is linked
        assert bool(entry.find("a", href=PATH)) is linked, e["id"]
        if linked:
            assert e["source_url"] in page.attr_values("href")
            assert "Our own explanation, not the vendor's words." in entry.text
    index = parse_file(guided["published"] / "guides" / "index.html")
    assert index.find("a", href=PATH) and page.find("a", href="/guides/")


@pytest.mark.parametrize("name", ["published", "preview"])
def test_internal_links_and_page_rules(guided, name):
    """The rules every page follows hold for guides too."""
    import test_site
    for check in (test_site.test_internal_links_resolve, test_site.test_no_javascript,
                  test_site.test_one_h1_per_page_and_heading_order, test_site.test_header_on_every_page,
                  test_site.test_pages_are_small, test_site.test_tone_rules):
        check(guided[name])


# ---- topics

def test_guides_are_grouped_by_topic(guided, site):
    out = guided["published"]
    raw = (out / "guides" / "index.html").read_text(encoding="utf-8")
    parts = raw.split('<h2 id="')[1:]
    assert [part.split('"')[0] for part in parts] == ["vendor-changes", "backups"]
    for part, slug in zip(parts, ("made-up", "no-deadline")):
        assert re.findall(r'<h3><a href="/guides/([^"]+)/">', part) == [slug]
    for slug, topic, name in (("made-up", "vendor-changes", "Vendor changes"), ("no-deadline", "backups", "Backups")):
        crumb = parse_file(out / "guides" / slug / "index.html").find("a", href=f"/guides/#{topic}")
        assert len(crumb) == 1
        items = ld_of(out, f"/guides/{slug}/")["BreadcrumbList"]["itemListElement"]
        assert [i["name"] for i in items][:2] == ["Guides", name]


def test_only_topics_with_a_guide_are_shown(tmp_path, today):
    work = copy_project(tmp_path / "proj", {"made-up": GUIDE})
    build.build_site(work, work / "dist", today)
    index = parse_file(work / "dist" / "guides" / "index.html")
    assert index.find("h2", id="vendor-changes") and not index.find("h2", id="backups")


def test_changing_topic_keeps_the_address(tmp_path, today):
    work = copy_project(tmp_path / "proj", {"made-up": GUIDE.replace("topic: vendor-changes", "topic: backups")})
    assert build.build_site(work, work / "dist", today)["guides"] == [PATH]


def test_a_guide_with_no_entry(guided, site):
    page = parse_file(guided["published"] / "guides" / "no-deadline" / "index.html")
    assert site["guide_notice_no_entry"] in page.text and "Deadline " not in page.text.split("A heading")[0]
    assert "Vendor notice" not in page.text and "Another vendor's words." in page.text


# ---- what a guide page says

def test_guide_page(guided, site, entries):
    page = guide_page(guided["published"])
    smtp = next(e for e in entries if e["id"] == SMTP)
    for words in ('Offices that test guides & "scanners"', "Last reviewed", "December 20, 2026",
                  "This guide is our own explanation. The vendor's notice is the authority.",
                  f"It starts in {build.fmt_date(smtp['date'])}, and not before.",
                  "If you have any questions or need any help, email " + site["email"],
                  "One item that goes on", smtp["other_dates"][0]["applies_to"],
                  "Words only this guide quotes.", "read December 19, 2026"):
        assert words in page.text, words
    assert site["tagline"] not in page.text
    for sentence in re.split(r"(?<=[.]) ", smtp["who_is_affected"]):
        assert sentence in page.text
    quote = "We recommend using Modern authentication (OAuth) to connect to our service."
    ev = next(ev for ev in smtp["evidence"] if ev["quote"] == quote)
    assert page.find("a", href=build.highlight_url(ev["url"], quote))
    assert page.find("a", href=build.highlight_url("https://learn.microsoft.com/made-up", "Words only this guide quotes."))


def test_question_and_correction_emails_name_the_guide(guided, site):
    from test_share import mail_parts
    hrefs = [h for h in guide_page(guided["published"]).attr_values("href") if h.startswith("mailto:" + site["email"])]
    assert [mail_parts(h) for h in hrefs] == [
        {"subject": f"{kind}: A made-up guide about Exchange Online",
         "body": f"Page: {site['base_url']}{PATH}\r\n\r\n"} for kind in ("Question", "Correction")]
    for path in guided["published"].rglob("*.html"):
        assert site["email"] not in path.read_text(encoding="utf-8")


def test_search_tags(guided, site, entries):
    import test_search
    out = guided["published"]
    test_search.test_head_tags(out, site)
    test_search.test_titles_are_unique_and_short(out, entries)
    test_search.test_descriptions_are_unique(out)
    test_search.test_sitemap_matches_the_built_pages(out, site, entries)
    assert title_of(out, PATH) == "A made-up guide about Exchange Online"
    assert meta(guide_page(out), name="description") == "What the change of January 2027 means for a made-up office."
    graph = ld_of(out, PATH)
    assert set(graph) == {"BreadcrumbList", "WebPage"}
    assert graph["WebPage"]["lastReviewed"] == "2026-12-20"
    assert "https://learn.microsoft.com/made-up" in graph["WebPage"]["citation"]
    found = {u.findtext(f"{SITEMAP_NS}loc"): u.findtext(f"{SITEMAP_NS}lastmod")
             for u in ET.parse(out / "sitemap.xml").getroot()}
    assert found[site["base_url"] + PATH] == "2026-12-20"
    assert found[site["base_url"] + "/guides/"] == found[site["base_url"] + "/guides/no-deadline/"] == "2026-12-21"


def test_about_describes_guides_only_when_there_are_some(guided, site):
    for name, shown in (("none", False), ("published", True)):
        page = parse_file(guided[name] / "about" / "index.html")
        assert ("What the guides are" in page.text) is shown
        assert "If you have any questions or need any help, email " + site["email"] in page.text


def test_facts_follow_the_entry(tmp_path, today):
    """A corrected date reaches the guide with no edit to the guide."""
    work = copy_project(tmp_path / "proj", {"made-up": GUIDE})
    path = work / "entries" / f"{SMTP}.json"
    e = json.loads(path.read_text(encoding="utf-8"))
    e.update(date="2027-02-20", date_precision="day", date_as_stated=None)
    e["evidence"].append({**e["evidence"][0], "quote": "It now starts on February 20, 2027."})
    path.write_text(json.dumps(e), encoding="utf-8")
    build.build_site(work, work / "dist", today)
    page = guide_page(work / "dist")
    assert "It starts in February 20, 2027, and not before." in page.text
    assert page.find("time", datetime="2027-02-20") and "January 2027, and" not in page.text


def test_reviews_older_than_a_change_warn(entries, site, today):
    guides, _ = build.load_guides(ROOT, entries, site, today)
    for g in guides:
        for e in g["entries"]:
            if g["published"] and e["changes"] and e["changes"][-1]["changed_on"] > g["reviewed"]:
                warnings.warn(f"guides/{g['slug']}.md was last reviewed before {e['id']} changed", UserWarning)


def test_quotes_in_notes_are_still_the_entrys(entries, site, today):
    """The notes in a guide file are for copying from, so a quote there that has gone stale gets a warning."""
    guides, _ = build.load_guides(ROOT, entries, site, today)
    for g in guides:
        text = (ROOT / "guides" / f"{g['slug']}.md").read_text(encoding="utf-8")
        for note in re.findall(r"<!--(.*?)-->", text, re.S):
            # one with its own source: line under it isn't the entry's
            for quote in re.findall(r"^> (?!source:|read:|archive:)(.+)$(?!\n> source:)", note, re.M):
                if build.stored_quote(quote, g["entries"])[0] is None:
                    warnings.warn(f"guides/{g['slug']}.md: a note has a quote no linked entry stores: {quote}")


# ---- a bad file fails, and says why and where

def problems(tmp_path, today, text, slug="made-up", more=None) -> list[str]:
    work = copy_project(tmp_path / "proj", {slug: text, **(more or {})})
    with pytest.raises(build.BuildError) as exc:
        build.build_site(work, tmp_path / "out", today)
    assert not (tmp_path / "out").exists()
    return exc.value.errors


BODY = "An opening line."


@pytest.mark.parametrize("old, new, says", [
    # header
    ("---\ntitle", "title", "must start with a header between two --- lines"),
    ("for: ", "audience: ", "line 4: 'audience: Offices"),
    ("reviewed: 2026-12-20\n", "", "the header has no reviewed"),
    ("status: published", "status: Published", "line 8: status is 'Published', but must be draft or published"),
    ("status: published", "status: published\nstatus: draft", "line 9: status is given twice"),
    ("2026-12-20", "2026-13-20", "line 6: reviewed '2026-13-20' is not a real date"),
    ("2026-12-20", "2999-01-01", "line 6: reviewed 2999-01-01 is later than the build date"),
    ("reviewed: 2026-12-20", "reviewed:", "line 6: reviewed is empty, so this can't be published yet"),
    ("for: Offices", "for: TODO Offices", "line 4: a TODO is left"),
    ("title: A made-up", "title: A **made-up**", "line 2: title: only plain words and {facts} here"),
    ("title: A made-up", "title: A very long and wordy and also tiresome made-up", "characters long, and the most is 60"),
    (SMTP + ", " + EWS, SMTP + ", exchange-online-ews", f"there is no entry 'exchange-online-ews'. Did you mean {EWS}?"),
    (SMTP + ", " + EWS, "", "line 7: a guide about vendor changes names at least one entry"),
    ("topic: vendor-changes", "topic: Backup", "line 5: topic is 'Backup', but must be one of guide_topics in site.json: vendor-changes"),
    ("topic: vendor-changes\n", "", "the header has no topic"),
    # facts and dates
    (BODY, "It starts in {date}.", f"line 12: {{date}} could mean any of this guide's entries. Say which: {{{SMTP}.date}}"),
    (BODY, "By {gmail-gmailify-pop-fetch-removed.date}.", "is not in this guide's entries: line"),
    (BODY, f"By {{{SMTP}.deadline}}.", "isn't a fact. In a sentence, use: date, other_date"),
    (BODY, f"At {{{SMTP}.time}}.", f"{SMTP} doesn't give this"),
    (BODY, f"So {{{SMTP}.what_to_do}} it is.", "is whole sentences, so put it alone on a line"),
    (BODY, "It starts in January 2027.", "line 12: 'January 2027' is a date or time typed by hand"),
    (BODY, "It ends by March 31.", "'by March 31' is a date or time typed by hand"),
    (BODY, "It starts late January.", "'January' is a date or time typed by hand"),
    (BODY, "It starts in 2027.", "'in 2027' is a date or time typed by hand"),
    (BODY, "It starts 1/31/2027.", "'1/31/2027' is a date or time typed by hand"),
    # quotes
    ("(OAuth)\n", "\n", 'no linked entry stores this quote. Closest: "We recommend using Modern authentication (OAuth)'),
    ("> read: 2026-12-19\n", "", "needs both a source: line and a read: line"),
    ("learn.microsoft.com/made-up", "example.com/made-up", "source: https://example.com/made-up is not on a vendor domain"),
    ("> read: 2026-12-19", "> read: 2026-12-19\n> archive: https://web.archive.org/web/20261219000000/https://learn.microsoft.com/other",
     "is not a copy of https://learn.microsoft.com/made-up"),
    # links
    ("(/)", "(/nope/)", "/nope/ is not a page of this site"),
    ("(/)", "(/guides/hidden-one/)", "/guides/hidden-one/ is only a draft"),
    ("(/)", "(https://groundedcontinuity.pages.dev/about/)", "leave out https://groundedcontinuity.pages.dev"),
    ("(/)", "(https://example.com/)", "is not on a vendor domain"),
    # format
    (BODY, "# Big", "line 12: a heading is"),
    (BODY, "Some <b>bold</b>.", "line 12: HTML"),
    (BODY, "Some *italics*.", "a * that isn't part of **bold**"),
    (BODY, "See https://learn.microsoft.com/x now.", "a bare web address"),
    (BODY, "Write to me@example.com.", "an email address"),
    (BODY, "```", "isn't supported"),
    (BODY, "* one", "isn't supported"),
    ("- Another", "Another", "indent this line to continue the list item"),
    ("- Another", "  - Another", "a list inside a list isn't supported"),
    ("over two lines -->", "over two lines", "has another comment inside it"),
    ("<!-- SECRET-INLINE -->", "<!-- SECRET-INLINE", "this comment is never closed"),
    ("over two lines -->", "over --> two lines -->", "line 11: --> with no comment open"),
    # publishing
    (BODY, "TODO: say something.", "line 12: a TODO is left, so this can't be published yet"),
    ("## Second heading\n", "## Empty one\n<!-- only a note -->\n## Second heading\n", "nothing under the heading 'Empty one'"),
])
def test_bad_guides_fail_with_a_useful_message(tmp_path, today, old, new, says):
    assert old in GUIDE
    found = problems(tmp_path, today, GUIDE.replace(old, new, 1), more={"hidden-one": DRAFT})
    assert all(line.startswith("guides/made-up.md") for line in found), found
    assert any(says in line for line in found), found


def test_one_mistake_gives_one_message(tmp_path, today):
    assert problems(tmp_path, today, GUIDE.replace(BODY, "It starts in {date}.")) == [
        "guides/made-up.md, line 12: {date} could mean any of this guide's entries. Say which: "
        f"{{{SMTP}.date}} or {{{EWS}.date}}"]


def test_a_draft_is_checked_too(tmp_path, today):
    [line] = problems(tmp_path, today, DRAFT.replace("TODO: ", "In January 2027 "), slug="hidden-one")
    assert "'January 2027' is a date or time typed by hand" in line


def test_two_guides_need_different_titles_and_descriptions(tmp_path, today):
    found = problems(tmp_path, today, GUIDE, more={"made-up-2": GUIDE})
    assert found == [f"guides/made-up.md, line {n}: its {key} is the same as the one of guides/made-up-2.md"
                     for n, key in ((2, "title"), (3, "description"))]


@pytest.mark.parametrize("old, new, says", [
    ("Keep **two**", "By {date}, keep two", "{date}: this guide names no entry to take it from"),
    ("Keep **two**", "Since 2019, keep two", "'Since 2019' is a date or time typed by hand"),
    ("> source: https://learn.microsoft.com/made-up-backup\n> read: 2026-12-19\n", "",
     "no linked entry stores this quote. For a quote from another page, add a > source: line"),
])
def test_a_guide_with_no_entry_is_held_to_the_same_rules(tmp_path, today, old, new, says):
    assert old in BACKUP_GUIDE
    [line] = problems(tmp_path, today, BACKUP_GUIDE.replace(old, new))
    assert says in line


@pytest.mark.parametrize("name, body, says", [
    ("backups.md", BACKUP_GUIDE.encode(), "/guides/backups/ is kept free for a page about that topic"),
    ("Bad_Name.md", GUIDE.encode(), "the filename becomes the web address"),
    ("notes.txt", b"x", "only guide files, named SLUG.md, belong in this folder"),
    ("latin.md", "---\ntitle: caf\xe9".encode("latin-1"), "not saved as UTF-8 text"),
])
def test_files_that_cannot_be_guides(tmp_path, today, name, body, says):
    work = copy_project(tmp_path / "proj", {})
    (work / "guides" / name).write_bytes(body)
    with pytest.raises(build.BuildError) as exc:
        build.build_site(work, tmp_path / "out", today)
    assert any(line.startswith(f"guides/{name}") and says in line for line in exc.value.errors), exc.value.errors


def test_an_editors_own_files_and_line_endings_are_fine(tmp_path, today):
    work = copy_project(tmp_path / "proj", {})
    (work / "guides" / "made-up.md").write_bytes(b"\xef\xbb\xbf" + GUIDE.replace("\n", "\r\n").encode())
    for name in (".made-up.md.swp", "made-up.md~", ".made-up.md.un~"):
        (work / "guides" / name).write_bytes(b"\x00\xff")
    assert build.build_site(work, tmp_path / "out", today)["guides"] == [PATH]


@pytest.mark.parametrize("words", [
    "You may need it. It may work.", "Windows Server 2016 and Office 2019 still print.", "Take 5 minutes and 3 steps.",
    "March into the back office.", "It has 50 mailboxes.", "Open 24/7."])
def test_ordinary_words_are_not_dates(words):
    assert not build._TYPED_DATE.search(words)


# ---- tools

def test_quotes_stored_in_a_guide_are_checked(tmp_path, web, monkeypatch, capsys):  # noqa: F811
    monkeypatch.setattr(cq, "ROOT", copy_project(tmp_path / "proj", {"made-up": GUIDE}))
    web["https://learn.microsoft.com/made-up"] = FILLER.encode() + b"<p>Words only this guide quotes.</p>"
    assert cq.main(["guides/made-up"]) == 0
    assert "1 quotes in 0 entries and 1 guides checked, 0 failed." in capsys.readouterr().out
    assert "guides/made-up" in cq.everything() and SMTP in cq.everything()
    web["https://learn.microsoft.com/made-up"] = FILLER.encode()
    cq._read.cache_clear()
    assert cq.main(["guides/made-up"]) == 1
    assert "MISSING: guides/made-up, line 25" in capsys.readouterr().out


def test_changed_guides_are_checked_on_a_pull_request(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                       cwd=work, check=True, capture_output=True)

    work = copy_project(tmp_path / "proj", {"made-up": GUIDE})
    git("init", "-q")
    git("add", "entries", "guides")
    git("commit", "-qm", "x")
    (work / "guides" / "made-up.md").write_text(GUIDE + "\nMore.\n", encoding="utf-8")
    monkeypatch.setattr(cq, "ROOT", work)
    assert cq.changed_since("HEAD") == ["guides/made-up"]


def test_utm_links_to_a_published_guide_only(tmp_path, site):
    work = copy_project(tmp_path / "proj", {"made-up": GUIDE, "hidden-one": DRAFT})

    def utm(slug, source):
        return subprocess.run([sys.executable, str(work / "tools" / "utm.py"), f"/guides/{slug}/", "--source", source,
                               "--medium", "social", "--campaign", "x"], capture_output=True, text=True, encoding="utf-8")

    for source in ("youtube", "linkedin"):
        done = utm("made-up", source)
        assert done.returncode == 0, done.stderr
        assert done.stdout.strip() == build.tagged_url(site, PATH, source, "social", "x")
        assert f"/via/{source}/guides/made-up/?" in done.stdout
    done = utm("hidden-one", "youtube")
    assert done.returncode == 1 and "is still a draft" in done.stderr and not done.stdout


def test_the_format_reads_every_kind_of_block():
    guide = guide_format.parse("guides/made-up.md", GUIDE)
    assert not guide.errors
    assert [b.kind for b in guide.blocks] == ["text", "heading", "text", "fact", "fact", "quote", "quote",
                                              "heading", "bullets", "steps"]


@pytest.mark.parametrize("words", [
    "Until 3/31 you can ask.", "In march 2027.", "Starting 2027 it changes.", "In Q1 2027.", "Spring 2027.",
    "Due 31.03.2027.", "Around 9am Pacific.", "At 5 p.m. sharp.", "By the end of the month of March."])
def test_more_ways_of_typing_a_date(words):
    assert build._TYPED_DATE.search(words)


def test_kept_words_are_printed_and_not_taken_for_dates(tmp_path, today):
    text = GUIDE.replace(BODY, "Printers made {keep: since 2018}, and the {keep: September} bill.\nUp to\n50. boxes.")
    work = copy_project(tmp_path / "proj", {"made-up": text.replace(
        "{exchange-online-smtp-auth-basic-auth.other_dates}", "{ exchange-online-smtp-auth-basic-auth.other_dates }")})
    build.build_site(work, work / "dist", today)
    page = guide_page(work / "dist")
    assert "Printers made since 2018, and the September bill. Up to 50. boxes." in page.text


def test_a_comment_that_opens_and_closes_at_once_fails(tmp_path, today):
    [line] = problems(tmp_path, today, GUIDE.replace(BODY, "A <!--> B -->"))
    assert "<!--> hides everything" in line


def test_an_ampersand_word_is_not_an_html_code():
    assert not guide_format.parse("guides/x.md", GUIDE.replace(BODY, "See the Q&A; then ask.")).errors
