"""Calendar files, the feed, the ready-made emails and tagged links."""
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from urllib.parse import unquote

import pytest

import build
from conftest import ROOT
from htmlutil import parse_file

ATOM = "{http://www.w3.org/2005/Atom}"
SHARE_TEXT = "Email this to whoever manages your computers"


def read_ics(path) -> tuple[list[str], list[dict]]:
    """Check the file's form, then return (calendar lines, events)."""
    raw = path.read_bytes()
    assert raw.endswith(b"\r\n") and raw.count(b"\n") == raw.count(b"\r\n") == raw.count(b"\r")
    lines = []
    for physical in raw[:-2].split(b"\r\n"):
        assert len(physical) <= 75, physical
        text = physical.decode("utf-8")  # fails if a character was split
        if text.startswith(" "):
            lines[-1] += text[1:]
        else:
            lines.append(text)
    stack, events, top = [], [], []
    for line in lines:
        key, value = line.split(":", 1)
        if key == "BEGIN":
            stack.append(value)
            if value == "VEVENT":
                events.append({})
        elif key == "END":
            assert stack.pop() == value
        elif stack[-1] == "VALARM":
            events[-1]["ALARM " + key] = value
        elif stack[-1] == "VEVENT":
            events[-1][key.split(";")[0]] = value
        else:
            top.append(line)
    assert not stack
    return top, events


def unescape(value: str) -> str:
    return value.replace("\\n", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def share_links(page) -> list[str]:
    return [a["href"] for a in page.find("a") if a.get("href", "").startswith("mailto:?")]


def mail_parts(href: str) -> dict:
    return {k: unquote(v) for k, v in (p.split("=", 1) for p in href.split("?", 1)[1].split("&"))}


def test_tagged_url(site):
    assert build.tagged_url(site, "/deadlines/x/", "share-email", "email", "site-links") == (
        site["base_url"] + "/via/share-email/deadlines/x/"
        "?utm_source=share-email&utm_medium=email&utm_campaign=site-links")


@pytest.mark.parametrize("path, source, medium, campaign", [
    ("/", "Reddit", "social", "x"), ("/", "a b", "social", "x"), ("/", "a", "soc&al", "x"),
    ("/", "a", "social", ""), ("/", "a", "social", "x-"),
    ("/deadlines/x", "a", "social", "x"), ("deadlines/x/", "a", "social", "x"),
])
def test_tagged_url_rejects_bad_values(site, path, source, medium, campaign):
    with pytest.raises(ValueError):
        build.tagged_url(site, path, source, medium, campaign)


def test_tagged_links_are_only_on_the_four_surfaces(site_dir, site, entries):
    for path in site_dir.rglob("*"):
        if not path.is_file() or path.suffix in (".png", ".ico"):
            continue
        rel = path.relative_to(site_dir).as_posix()
        text = path.read_text(encoding="utf-8")
        if rel == "_redirects":
            continue
        if path.suffix == ".html":
            page = parse_file(path)
            for href in page.attr_values("href") + page.attr_values("content"):
                if not href.startswith("mailto:?"):
                    assert "/via/" not in unquote(href) and "utm_" not in unquote(href), (rel, href)
            shared = len(share_links(page))
            assert text.count("utm_source") == shared and text.count("%2Fvia%2F") == shared, rel
            assert "/via/" not in text, rel
            continue
        source = {"deadlines.ics": "calendar-feed", "feed.xml": "atom-feed"}.get(rel)
        if rel.endswith("/deadline.ics"):
            source = "calendar-add"
        if source is None:
            assert "/via/" not in text and "utm_" not in text, rel
            continue
        unfolded = text.replace("\n ", "")  # read_text turns CRLF into LF
        assert unfolded.count("/via/") == unfolded.count(f"/via/{source}/") > 0, rel
        assert unfolded.count("utm_source=") == unfolded.count(f"utm_source={source}"), rel


def test_no_vendor_link_is_tagged(site_dir, site):
    for path in site_dir.rglob("*.html"):
        for href in parse_file(path).attr_values("href"):
            if href.startswith("http") and not href.startswith(site["base_url"]):
                assert "utm_" not in href


def test_via_rule_is_the_last_redirect(site_dir):
    lines = (site_dir / "_redirects").read_text(encoding="utf-8").splitlines()
    assert lines[-1] == "/via/:source/* /:splat 200"


def test_share_email_holds_the_whole_tagged_link(site_dir, site, entries):
    for e in entries:
        page = parse_file(site_dir / "deadlines" / e["id"] / "index.html")
        [href] = share_links(page)
        assert SHARE_TEXT in page.text
        assert " " not in href and "+" not in href and href.count("&") == 1
        parts = mail_parts(href)
        assert parts["subject"] == e["title"]
        assert parts["body"].split("\r\n\r\n") == [
            build.fmt_date(e["date"], with_note=True), build.entry_summary(e),
            build.tagged_url(site, build.entry_path(e), "share-email", "email", "site-links")]


def test_correction_email_names_the_page(site_dir, site, entries):
    expected = {"": site["home_heading"], "about/": "About this site",
                "vendors/microsoft/": "Microsoft shutdown and end-of-support dates"}
    expected.update({f"deadlines/{e['id']}/": build.entry_name(e) for e in entries})
    for rel, name in expected.items():
        page = parse_file(site_dir / rel / "index.html")
        found = [a["href"] for a in page.find("a")
                 if a.get("href", "").startswith(f"mailto:{site['email']}?subject=Correction")]
        assert len(found) == (2 if rel == "about/" else 1), rel  # the About page also has one in its text
        for href in found:
            assert mail_parts(href) == {"subject": f"Correction: {name}",
                                        "body": f"Page: {site['base_url']}/{rel}\r\n\r\n"}
    missing = parse_file(site_dir / "404.html")
    assert missing.find("a", href=f"mailto:{site['email']}")


def test_calendars_parse(site_dir, entries, today):
    top, every = read_ics(site_dir / "deadlines.ics")
    assert "X-WR-CALNAME:Grounded Continuity" in top and "REFRESH-INTERVAL;VALUE=DURATION:P1D" in top
    assert not any("ALARM TRIGGER" in event for event in every)
    uids = [event["UID"] for event in every]
    assert len(set(uids)) == len(uids) == sum(1 + len(e["other_dates"]) for e in entries)
    for e in entries:
        top, events = read_ics(site_dir / "deadlines" / e["id"] / "deadline.ics")
        assert not any(line.startswith("X-WR") for line in top)
        assert len(events) == 1 + len(e["other_dates"])
        main = events[0]
        assert main["UID"] == f"{e['id']}-main@grounded-continuity"
        assert main["SEQUENCE"] == str(len(e["changes"]))
        assert main["DTSTAMP"] == build.lastmod(e).replace("-", "") + "T000000Z"
        assert main["DTSTART"] == build.parse_flexible(e["date"]).strftime("%Y%m%d")
        assert main["TRANSP"] == "TRANSPARENT"
        assert unescape(main["SUMMARY"]).startswith(e["title"])
        assert unescape(main["DESCRIPTION"]).split("\n")[0] == build.entry_summary(e)
        assert not e["source_url"] or e["source_url"] in unescape(main["DESCRIPTION"])
        for other, event in zip(e["other_dates"], events[1:]):
            assert event["UID"] == f"{e['id']}-{other['date']}@grounded-continuity"
            assert unescape(event["SUMMARY"]).startswith(f"{e['product']}: {other['applies_to']}")


def test_month_only_dates_say_so(site_dir, entries):
    for e in entries:
        if len(e["date"]) == 7:
            event = read_ics(site_dir / "deadlines" / e["id"] / "deadline.ics")[1][0]
            assert event["DTSTART"].endswith("01")
            assert unescape(event["SUMMARY"]).endswith(f"({build.fmt_date(e['date'])}, no exact day given)")


@pytest.mark.parametrize("on", [None, date(2027, 1, 1), date(2027, 6, 1), date(2030, 1, 1)], ids=str)
def test_no_reminder_is_already_past(tmp_path, today, entries, on):
    on = max(on or today, today)
    build.build_site(ROOT, tmp_path / "dist", on)
    for e in entries:
        for event in read_ics(tmp_path / "dist" / "deadlines" / e["id"] / "deadline.ics")[1]:
            day = datetime.strptime(event["DTSTART"], "%Y%m%d").date() - timedelta(days=14)
            assert ("ALARM TRIGGER" in event) == (day > on), (e["id"], event["UID"])
            if "ALARM TRIGGER" in event:
                assert event["ALARM TRIGGER"] == "-P13DT15H"


def test_add_to_calendar_goes_when_every_date_has_passed(tmp_path, entries):
    build.build_site(ROOT, tmp_path / "dist", date(2040, 1, 1))
    for e in entries:
        folder = tmp_path / "dist" / "deadlines" / e["id"]
        page = parse_file(folder / "index.html")
        assert "Add to calendar" not in page.text and SHARE_TEXT in page.text
        assert (folder / "deadline.ics").is_file()


def test_folding_and_escaping():
    line = "SUMMARY:" + "é€😀x" * 40
    folded = build.ics_fold(line)
    assert all(len(part.encode("utf-8")) <= 75 for part in folded.split("\r\n"))
    assert folded.replace("\r\n ", "") == line
    assert build.ics_text("a\\b;c,d\r\ne\nf") == "a\\\\b\\;c\\,d\\ne\\nf"


def test_two_events_with_one_uid_fail_the_build(tmp_path, today):
    work = tmp_path / "proj"
    shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(
        "dist", "private", "guides", "__pycache__", ".pytest_cache", ".git", ".claude", ".github"))
    path = work / "entries" / "exchange-online-smtp-auth-basic-auth.json"
    text = path.read_text(encoding="utf-8")
    import json
    data = json.loads(text)
    data["other_dates"] *= 2
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(build.BuildError, match="share the UID"):
        build.build_site(work, tmp_path / "out", today)
    assert not (tmp_path / "out").exists()


def test_feed_is_well_formed(site_dir, site, entries):
    feed = ET.parse(site_dir / "feed.xml").getroot()
    assert feed.tag == ATOM + "feed"
    for tag in ("id", "title", "updated"):
        assert feed.findtext(ATOM + tag)
    found = feed.findall(ATOM + "entry")
    stamps = [x.findtext(ATOM + "updated") for x in found]
    assert stamps == sorted(stamps, reverse=True)
    by_id = {site["base_url"] + build.entry_path(e): e for e in entries}
    assert {x.findtext(ATOM + "id") for x in found} == set(by_id)
    for x in found:
        e = by_id[x.findtext(ATOM + "id")]
        assert x.find(ATOM + "link").get("href") == build.tagged_url(
            site, build.entry_path(e), "atom-feed", "feed", "site-links")


def test_feed_and_calendar_are_offered(site_dir, site):
    for path in site_dir.rglob("*.html"):
        page = parse_file(path)
        assert page.find("link", rel="alternate", type="application/atom+xml", href="/feed.xml")
        assert page.find("a", href="/feed.xml")
    home = parse_file(site_dir / "index.html")
    address = site["base_url"] + "/deadlines.ics"
    assert home.find("a", href="webcal://" + address.split("://")[1])
    assert address in home.text and "Calendar and feed" in home.text


def utm(*args):
    return subprocess.run([sys.executable, str(ROOT / "tools" / "utm.py"), *args],
                          capture_output=True, text=True, encoding="utf-8")


def test_utm_tool(site):
    done = utm("/about/", "--source", "reddit-msp", "--medium", "social", "--campaign", "ews-2027-01")
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == build.tagged_url(site, "/about/", "reddit-msp", "social", "ews-2027-01")


@pytest.mark.parametrize("args", [
    ["/nope/", "--source", "a", "--medium", "social", "--campaign", "b"],
    ["/about", "--source", "a", "--medium", "social", "--campaign", "b"],
    ["/about/", "--source", "a", "--medium", "banner", "--campaign", "b"],
    ["/about/", "--source", "A B", "--medium", "social", "--campaign", "b"],
])
def test_utm_tool_refuses(args):
    done = utm(*args)
    assert done.returncode != 0 and not done.stdout
