"""Entry files: schema, dates, sources. Pending fields only warn."""
import copy
import json
import warnings
from datetime import date, timedelta

import pytest
from jsonschema import Draft202012Validator

import build
from conftest import ROOT

FIXED_TODAY = date(2026, 12, 17)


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
        confirmed = {ev["field"] for ev in e["evidence"] if ev["status"] == "CONFIRMED"}
        facts = {"date", "what_breaks"}
        facts |= {k for k in ("who_is_affected", "what_to_do") if e[k] is not None}
        facts |= {k for k in ("other_dates", "changes") if e[k]}
        if e["time"]:
            facts.add("time")
        for field in sorted(facts - confirmed):
            warnings.warn(f"entries/{name}: {field} has no CONFIRMED evidence", UserWarning)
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
