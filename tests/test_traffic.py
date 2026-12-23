"""The traffic report, on made-up rows. No network calls."""
import csv
import importlib.util
from datetime import datetime, timedelta, timezone

import pytest

from conftest import ROOT

spec = importlib.util.spec_from_file_location("traffic", ROOT / "tools" / "traffic.py")
traffic = importlib.util.module_from_spec(spec)
spec.loader.exec_module(traffic)

HOST = "groundedcontinuity.pages.dev"
NOW = datetime(2027, 3, 10, 15, 30, tzinfo=timezone.utc)


def row(path="/", referrer="", came_from="", count=1, visits=1, sample=1, day="2027-03-09",
        device="desktop", country="US"):
    return {"date": day, "requestPath": path, "refererHost": referrer, "refererPath": came_from,
            "deviceType": device, "countryName": country, "count": count, "visits": visits,
            "sampleInterval": sample}


def answer(rows):
    groups = [{"count": r["count"], "sum": {"visits": r["visits"]},
               "avg": {"sampleInterval": r["sampleInterval"]},
               "dimensions": {k: r[k] for k in traffic.DIMENSIONS}} for r in rows]
    return {"data": {"viewer": {"accounts": [{"rumPageloadEventsAdaptiveGroups": groups}]}}, "errors": None}


@pytest.mark.parametrize("path, referrer, expected", [
    ("/via/share-email/deadlines/x/", "", "share-email"),
    ("/via/reddit-msp/", "www.google.com", "reddit-msp"),        # the tag wins over the referrer
    ("/about/", HOST, None),
    ("/", "", traffic.NO_REFERRER),
    ("/", "www.google.com", "Search: Google"),
    ("/", "google.co.uk", "Search: Google"),
    ("/", "com.google.android.googlequicksearchbox", "Search: Google"),
    ("/", "www.bing.com", "Search: Bing"),
    ("/", "duckduckgo.com", "Search: DuckDuckGo"),
    ("/", "uk.search.yahoo.com", "Search: Yahoo"),
    ("/", "www.ecosia.org", "Search: Ecosia"),
    ("/", "search.brave.com", "Search: Brave Search"),
    ("/", "gemini.google.com", "AI assistant: Gemini"),
    ("/", "chatgpt.com", "AI assistant: ChatGPT"),
    ("/", "copilot.microsoft.com", "AI assistant: Copilot"),
    ("/", "www.perplexity.ai", "AI assistant: Perplexity"),
    ("/", "claude.ai", "AI assistant: Claude"),
    ("/", "mail.google.com", "Other site: mail.google.com"),     # whole host names only
    ("/", "notbing.com", "Other site: notbing.com"),
    ("/", "google.com.example.net", "Other site: google.com.example.net"),
    ("/", "mail.yahoo.com", "Other site: mail.yahoo.com"),
])
def test_grouping_rules(path, referrer, expected):
    assert traffic.source_of(row(path, referrer), HOST) == expected


def test_via_is_removed_so_each_page_counts_once():
    found = traffic.summarize([
        row("/deadlines/x/", count=2, visits=2),
        row("/via/share-email/deadlines/x/", count=3, visits=3),
        row("/via/atom-feed/", count=1),
    ], HOST)
    assert found["pages"] == {"/deadlines/x/": 5, "/": 1}
    assert found["landings"]["share-email", "/deadlines/x/"] == 3
    assert found["starts"] == {"share-email": 3, traffic.NO_REFERRER: 2, "atom-feed": 1}


def test_next_page_keeps_the_source_of_a_tagged_first_page():
    found = traffic.summarize([
        row("/about/", HOST, "/via/share-email/deadlines/x/", count=2, visits=0),
        row("/about/", HOST, "/", visits=0),
    ], HOST)
    assert found["next"] == {("/deadlines/x/ (via share-email)", "/about/"): 2, ("/", "/about/"): 1}
    assert not found["starts"] and not found["landings"]


@pytest.mark.parametrize("days, count", [(1, 1), (6, 1), (7, 2), (13, 2), (14, 3), (30, 5)])
def test_windows_split_long_spans(days, count):
    spans = traffic.windows(days, NOW)
    assert len(spans) == count
    assert spans[0][0] == datetime(2027, 3, 10, tzinfo=timezone.utc) - timedelta(days=days)
    assert spans[-1][1] == NOW
    for (since, until), (after, _) in zip(spans, spans[1:]):
        assert after - until == timedelta(seconds=1)
        assert until - since == timedelta(days=7, seconds=-1)


def test_report_adds_the_windows_up(monkeypatch, capsys):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "made-up-token")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "made-up-account")
    sent = []

    def send(token, payload):
        sent.append(payload["variables"])
        return answer([row(count=2, visits=2)])

    assert traffic.main(["--days", "14"], send=send, now=NOW) == 0
    out = capsys.readouterr().out
    assert len(sent) == 3 and sent[0]["host"] == HOST
    assert sent[0]["since"] == "2027-02-24T00:00:00Z" and sent[0]["until"] == "2027-03-02T23:59:59Z"
    assert "6 page views, 6 visits" in out
    assert out.rstrip().endswith("Counts under about 30 are too small to compare.")
    assert "estimates" not in out and "made-up" not in out


def test_sampling_notice():
    assert "estimates" in traffic.report([row(sample=10)], HOST, "a", "b")
    assert "estimates" not in traffic.report([row()], HOST, "a", "b")


def test_report_with_no_rows():
    assert "0 page views" in traffic.report([], HOST, "a", "b")


def test_control_characters_are_not_printed():
    assert "\x1b" not in traffic.report([row("/\x1b[2J")], HOST, "a", "b")


def test_missing_variables_are_explained(monkeypatch, capsys):
    monkeypatch.delenv("CLOUDFLARE_API_TOKEN", raising=False)
    monkeypatch.delenv("CLOUDFLARE_ACCOUNT_ID", raising=False)
    assert traffic.main([], send=lambda *a: pytest.fail("no request without a token")) == 1
    err = capsys.readouterr().err
    assert "CLOUDFLARE_API_TOKEN" in err and "Account Analytics: Read" in err


def test_a_refused_query_is_reported(monkeypatch, capsys):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "made-up-token")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "made-up-account")
    assert traffic.main([], send=lambda *a: {"data": None, "errors": [{"message": "not authorized"}]}, now=NOW) == 1
    assert "not authorized" in capsys.readouterr().err


def test_csv_replaces_dates_already_in_the_file(tmp_path):
    path = tmp_path / "traffic.csv"
    traffic.save_csv(path, [row(day="2027-03-01", count=1), row(day="2027-03-02", count=2)])
    traffic.save_csv(path, [row(day="2027-03-02", count=5), row(day="2027-03-03", count=7)])
    with path.open(newline="", encoding="utf-8") as f:
        assert [(r["date"], r["count"]) for r in csv.DictReader(f)] == [
            ("2027-03-01", "1"), ("2027-03-02", "5"), ("2027-03-03", "7")]


def test_csv_leaves_another_file_alone(tmp_path):
    path = tmp_path / "notes.csv"
    path.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(traffic.ReportError):
        traffic.save_csv(path, [row()])
    assert path.read_text(encoding="utf-8") == "a,b\n1,2\n"
