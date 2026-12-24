"""Entry files: schema, dates, sources. Pending fields only warn."""
import copy
import json
import warnings
from datetime import date, timedelta

import pytest
from jsonschema import Draft202012Validator

import build
from conftest import ROOT

FIXED_TODAY = date(2026, 12, 23)


def raw_entries():
    return {p.name: json.loads(p.read_text(encoding="utf-8"))
            for p in sorted((ROOT / "entries").glob("*.json"))}


def test_schema_is_valid_json_schema():
    Draft202012Validator.check_schema(build.load_schema(ROOT))


def test_every_entry_file_is_valid(today):
    _, errors = build.load_all(ROOT, today)
    assert not errors, "\n" + "\n".join(errors)


def test_there_are_entries():
    assert raw_entries(), "entries/ is empty"


def test_every_entry_has_a_real_date():
    for name, e in raw_entries().items():
        assert e.get("date"), f"{name}: no date"
        build.parse_flexible(e["date"])  # raises on an impossible date


def test_filename_is_id():
    for name, e in raw_entries().items():
        assert name == e["id"] + ".json"


def test_pending_fields_warn_but_never_fail(today):
    stale = today - timedelta(days=45)
    for name, e in raw_entries().items():
        for key in ("source_url", "who_is_affected", "what_to_do"):
            if e[key] is None:
                warnings.warn(f"entries/{name}: {key} is still pending (null)", UserWarning)
        for key in ("search_title", "summary"):
            if key not in e:
                warnings.warn(f"entries/{name}: {key} is still pending (missing)", UserWarning)
        if e["last_checked"] and date.fromisoformat(e["last_checked"]) < stale:
            warnings.warn(f"entries/{name}: last_checked {e['last_checked']} is older than 45 days",
                          UserWarning)


# ---- the validation rules really do reject bad data (SPEC.md 3.5)

@pytest.fixture
def good():
    return copy.deepcopy(raw_entries()["gmail-gmailify-pop-fetch-removed.json"])


def problems(entry, name="gmail-gmailify-pop-fetch-removed.json", today=FIXED_TODAY):
    v = Draft202012Validator(build.load_schema(ROOT))
    return build.validate_entry(f"entries/{name}", entry, v, build.load_site(ROOT), today)


def test_good_entry_has_no_problems(good):
    assert problems(good) == []


@pytest.mark.parametrize("mutate, expect", [
    (lambda e: e.update(date="2027-02-30", date_precision="day"), "not a real calendar date"),
    (lambda e: e.update(id="other-name"), "does not match the filename"),
    (lambda e: e.update(surprise=1), "surprise"),
    (lambda e: e.update(time_zone="Mars/Base"), "time"),
    (lambda e: e.update(time="09:00:00"), "time"),
    (lambda e: e.update(source_url=None), "last_checked"),
    (lambda e: e.update(last_checked="2030-01-01"), "later than the build date"),
    (lambda e: e.update(source_url="http://support.google.com/x"), "source_url"),
    (lambda e: e.update(source_url="https://example.com/notice"), "vendor domain"),
    (lambda e: e.update(source_url="https://learn.microsoft.com/en-us/answers/questions/1/x"), "Q&A"),
    (lambda e: e.update(source_url="https://learn.microsoft.com/answers/questions/1/x"), "Q&A"),
    (lambda e: e.update(source_url="https://techcommunity.microsoft.com/discussions/x/1"), "Q&A"),
    (lambda e: e.update(source_url="https://support.google.com/mail/thread/1/x"), "Q&A"),
    (lambda e: e.update(source_url="https://support.google.com/mail/community-guide/1/x"), "Q&A"),
    (lambda e: e.update(date="2027-01-05"), "date"),
    (lambda e: e["evidence"][0].update(url="https://answers.microsoft.com/en-us/x"), "Q&A"),
    (lambda e: e["evidence"][0].update(retrieved_on="2031-01-01"), "later than the build date"),
    (lambda e: e["changes"][0].update(source_url="https://example.org/x"), "vendor domain"),
    (lambda e: e["evidence"][0].update(archive_url="https://example.org/copy"), "archive_url"),
    (lambda e: e["evidence"][0].update(
        archive_url="https://web.archive.org/web/20261217000000/https://support.google.com/mail/answer/1"),
     "is not a copy of"),
    (lambda e: e["changes"].insert(0, {"changed_on": "2026-12-20", "summary": "x", "source_url": None}),
     "date order"),
])
def test_bad_entries_are_rejected(good, mutate, expect):
    mutate(good)
    found = problems(good)
    assert found, "expected a problem"
    assert any(expect in p for p in found), found
    assert all(p.startswith("entries/gmail-gmailify-pop-fetch-removed.json: ") for p in found)


def without(e, field):
    e["evidence"] = [ev for ev in e["evidence"] if ev["field"] != field]


@pytest.mark.parametrize("mutate, expect", [
    (lambda e: e.update(evidence=[]), "date has no CONFIRMED quote"),
    (lambda e: without(e, "what_breaks"), "what_breaks has no CONFIRMED quote"),
    (lambda e: without(e, "who_is_affected"), "who_is_affected has no CONFIRMED quote"),
    (lambda e: without(e, "changes"), "changes has no CONFIRMED quote"),
    (lambda e: e["evidence"][0].update(status="INFERRED"), "date has no CONFIRMED quote"),
    (lambda e: e.update(date="2027-02"), "date 2027-02 is not written in any"),
    (lambda e: e.update(date="2027-01-31", date_precision="day"), "date 2027-01-31 is not written in any"),
    (lambda e: e["evidence"][0].update(quote="On January 31, 2027, we're ending support"), "date 2027-01 is not"),
    (lambda e: e.update(date_as_stated="early January 2027"), "date_as_stated"),
    (lambda e: e.update(what_to_do="Use a desktop mail app."), "what_to_do doesn't name Google"),
    (lambda e: e.update(summary="Support goes on until March 2027."), "summary mentions 2027-03"),
    (lambda e: e.update(what_breaks="It stops on January 15, 2027."), "what_breaks mentions 2027-01-15"),
    (lambda e: e.update(other_dates=[{"date": "2027-06-01", "date_precision": "day", "applies_to": "x"}]),
     "other_dates has no CONFIRMED quote"),
])
def test_facts_and_dates_need_a_quote_that_gives_them(good, mutate, expect):
    mutate(good)
    assert any(expect in p for p in problems(good)), problems(good)


@pytest.fixture
def server():
    return raw_entries()["windows-server-2016-extended-support-end.json"]


def server_problems(e):
    return "\n".join(problems(e, "windows-server-2016-extended-support-end.json"))


def test_other_dates_need_a_quote_that_gives_them(server):
    server["other_dates"][0]["date"] = "2031-01-08"
    assert "other_dates: 2031-01-08 is not written" in server_problems(server)


def test_the_earliest_of_two_conflicting_dates_is_listed(server):
    assert server["date"] == "2027-01-12" and not server_problems(server)
    server["date"] = "2027-01-13"
    assert "a date quote gives 2027-01-12, earlier than date 2027-01-13" in server_problems(server)
    server["other_dates"].append({"date": "2027-01-12", "date_precision": "day", "applies_to": "x"})
    assert not server_problems(server)  # two real dates, both listed


@pytest.mark.parametrize("quote, zone, ok", [
    ("It ends January 12, 2027, 6:59:59 AM PT", "America/Los_Angeles", True),
    ("It ends January 12, 2027 at 06:59:59 UTC", "UTC", True),
    ("| Windows Server 2016 | 1/13/2027 6:59:59 AM |", "America/Los_Angeles", False),  # names no zone
    ("It ends January 12, 2027, 6:59:59 AM PT", "America/New_York", False),
    ("It ends January 12, 2027, 7:59:59 AM PT", "America/Los_Angeles", False),
    ("It ends January 12, 2027, 6:59:59 AM", "Europe/Berlin", False),
])
def test_a_time_needs_a_quote_with_its_time_zone(server, quote, zone, ok):
    server.update(time="06:59:59", time_zone=zone)
    server["evidence"].append({**server["evidence"][0], "field": "time", "quote": quote})
    assert ("time zone included" not in server_problems(server)) is ok


@pytest.mark.parametrize("text, found", [
    ("On January 31, 2027 it ends", {"2027-01-31"}),
    ("Jan. 5th 2027", {"2027-01-05"}),
    ("31 January 2027", {"2027-01-31"}),
    ("toward the end of January 2027", {"2027-01"}),
    ("by 03/31/2027 or 31/12/2027", {"2027-03-31", "2027-12-31"}),
    ("on 03/04/2027", set()),  # April 3 or March 4
    ("Server 2016 | Jan 13, 2027 | May 2028", {"2027-01-13", "2028-05"}),
    ("Windows Server 2016 and version 1607", set()),
])
def test_dates_in_text(text, found):
    assert build.dates_in(text) == found


def test_times_in_text():
    assert build.times_in("6:59:59 AM, 10:00 MST, 5:30 p.m. and 12:15 AM") == \
        {"06:59:59", "10:00:00", "17:30:00", "00:15:00"}


@pytest.fixture
def smtp():
    return raw_entries()["exchange-online-smtp-auth-basic-auth.json"]


def old_wording(e):
    return next(ev for ev in e["evidence"] if ev.get("replaced"))


@pytest.mark.parametrize("mutate, expect", [
    (lambda e: old_wording(e).pop("archive_url"), "archive_url"),
    (lambda e: old_wording(e).update(field="what_breaks"), "changes"),
    (lambda e: old_wording(e).update(replaced=False), "True was expected"),
    (lambda e: e.update(evidence=[ev for ev in e["evidence"] if ev["field"] != "changes" or ev.get("replaced")]),
     "changes has no CONFIRMED quote"),
    (lambda e: (old_wording(e).update(quote="End of August 2026: it goes."),
                e.update(what_breaks="It goes at the end of August 2026.")), "what_breaks mentions 2026-08"),
])
def test_replaced_wording_only_backs_a_change(smtp, mutate, expect):
    name = "exchange-online-smtp-auth-basic-auth.json"
    today = date.fromisoformat(smtp["last_checked"])
    assert problems(smtp, name, today) == []
    mutate(smtp)
    assert any(expect in p for p in problems(smtp, name, today)), problems(smtp, name, today)


def test_duplicate_ids_and_bad_json_are_reported(tmp_path):
    (tmp_path / "entries").mkdir()
    (tmp_path / "schema").mkdir()
    for f in ("site.json",):
        (tmp_path / f).write_text((ROOT / f).read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "schema" / "entry.schema.json").write_text(
        (ROOT / "schema" / "entry.schema.json").read_text(encoding="utf-8"), encoding="utf-8")
    src = (ROOT / "entries" / "gmail-gmailify-pop-fetch-removed.json").read_text(encoding="utf-8")
    (tmp_path / "entries" / "gmail-gmailify-pop-fetch-removed.json").write_text(src, encoding="utf-8")
    (tmp_path / "entries" / "copy.json").write_text(src, encoding="utf-8")
    (tmp_path / "entries" / "broken.json").write_text("{nope", encoding="utf-8")
    _, errors = build.load_all(tmp_path, FIXED_TODAY)
    text = "\n".join(errors)
    assert "broken.json: not valid JSON" in text
    assert "is also used by" in text


def test_time_line_format():
    e = {"date": "2027-03-03", "time": "09:00:00", "time_zone": "America/Los_Angeles"}
    assert build.fmt_time_line(e, build.load_site(ROOT)) == \
        "March 3, 2027, 9:00:00 AM Pacific time (March 3, 2027, 17:00:00 UTC)"
    e = {"date": "2027-07-01", "time": "23:30:00", "time_zone": "Europe/Berlin"}
    assert build.fmt_time_line(e, build.load_site(ROOT)) == \
        "July 1, 2027, 11:30:00 PM Europe/Berlin (July 1, 2027, 21:30:00 UTC)"


@pytest.mark.parametrize("today, passed", [
    (date(2027, 1, 31), False), (date(2027, 2, 1), True),   # month precision: whole month
])
def test_month_entry_passes_after_its_last_day(today, passed):
    assert build.is_passed({"date": "2027-01"}, today) is passed


@pytest.mark.parametrize("today, passed", [
    (date(2027, 1, 12), False), (date(2027, 1, 13), True),  # day precision: day after
])
def test_day_entry_passes_the_day_after(today, passed):
    assert build.is_passed({"date": "2027-01-12"}, today) is passed
