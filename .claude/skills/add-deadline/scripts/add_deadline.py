#!/usr/bin/env python3
"""Add an entry file safely. Usage: add_deadline.py DRAFT.json [--sheet FILE]

Refuses a new entry unless it has a source URL, passes build.py's rules (every fact
and date has a CONFIRMED quote), and every quote is on the vendor's page right now.
Then it stamps today's date on what it read, writes entries/<id>.json, trial-builds
into a temp folder, and prints a review sheet: each claim next to the quotes behind it.
Nothing is written unless every check passes. If a source is missing, it also prints a
filled-in research task when the owner keeps a template locally in private/.
"""
import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
import build  # noqa: E402
import check_quotes  # noqa: E402
from jsonschema import Draft202012Validator  # noqa: E402

CLAIMS = [("Date", ("date", "time")), ("Other dates", ("other_dates",)), ("What breaks", ("what_breaks",)),
          ("Who is affected", ("who_is_affected",)), ("What to do", ("what_to_do",)), ("Changes", ("changes",))]


def research_template(entry: dict, site: dict) -> str | None:
    """Fill the owner's local task template (private/*.md), if there is one."""
    block = None
    for path in sorted((ROOT / "private").glob("*.md")):
        m = re.search(r"## One-shot task template.*?```\n(.*?)\n```",
                      path.read_text(encoding="utf-8"), re.S)
        if m:
            block = m.group(1)
            break
    if block is None:
        return None
    known = "; ".join(f"{k}: {entry[k]}" for k in ("date", "what_breaks") if entry.get(k))
    fills = {
        "TODAY": build.today_pacific().isoformat(),
        "ENTRY_TITLE": entry.get("title", ""),
        "VENDOR": entry.get("vendor", ""),
        "PRODUCT": entry.get("product", ""),
        "KNOWN_FACTS": known or "none",
        "EXTRA_QUESTIONS": 'none',
        "ALLOWED_DOMAINS": ", ".join(site["vendor_domains"]),
        "REQ": "Q",
    }
    for k, v in fills.items():
        block = block.replace("{" + k + "}", v)
    return block.replace('{EXTRA_QUESTIONS or "none"}', "none")


def claim_text(entry: dict, field: str) -> str:
    value = entry[field]
    if field == "date":
        clock = f", {entry['time']} {entry['time_zone']}" if entry["time"] else ""
        return f"{build.fmt_date(value)}{clock}. {entry['date_note'] or ''}".strip()
    if field == "other_dates":
        return "; ".join(f"{build.fmt_date(od['date'])}: {od['applies_to']}" for od in value)
    if field == "changes":
        return "; ".join(f"{ch['changed_on']}: {ch['summary']}" for ch in value)
    return value or ""


def review_sheet(entry: dict) -> str:
    """Markdown for the owner: a script can't tell whether a quote supports a claim."""
    out = [f"**{entry['title']}** ({build.KIND_LABELS[entry['kind']]})", "",
           f"Summary: {entry.get('summary') or 'none'}", ""]
    for label, fields in CLAIMS:
        text = claim_text(entry, fields[0])
        if not text:
            out += [f"**{label}:** nothing stated", ""]
            continue
        out += [f"**{label}:** {text}", ""]
        for ev in entry["evidence"]:
            if ev["field"] in fields:
                source = f"[{build.site_label(ev['url'])}]({ev['url']})"
                if ev.get("replaced"):  # the page no longer says it
                    source = f"earlier wording, since changed: [archived copy]({ev['archive_url']})"
                out += [f"> {ev['quote']}", f"> ({source})", ""]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Add an entry file safely.")
    ap.add_argument("draft", type=Path)
    ap.add_argument("--sheet", type=Path, metavar="FILE", help="also save the review sheet here")
    args = ap.parse_args(argv)

    entry = json.loads(args.draft.read_text(encoding="utf-8"))
    site, schema = build.load_site(ROOT), build.load_schema(ROOT)
    if not entry.get("source_url"):
        print("REFUSED: a new entry needs a source_url (an https:// page on a vendor domain).")
        task = research_template(entry, site)
        if task:
            print("Research task for this entry:\n")
            print(task)
        return 1
    target = ROOT / "entries" / f"{entry.get('id', '')}.json"
    if target.exists():
        print(f"REFUSED: {target.name} already exists (ids are permanent; edit that file instead).")
        return 1

    # this run reads every page, so the dates are its own and not the draft's
    today = build.today_pacific()
    entry["last_checked"] = today.isoformat()
    for ev in entry.get("evidence") or []:
        ev["retrieved_on"] = today.isoformat()
    problems = build.validate_entry(f"entries/{target.name}", entry, Draft202012Validator(schema), site, today)
    problems += [f"entries/{target.name}: {key} is missing" for key in ("search_title", "summary")
                 if not entry.get(key)]
    if problems:
        print("REFUSED:\n" + "\n".join(problems))
        return 1

    print(f"Reading the pages behind {len(entry['evidence'])} quotes...")
    results = check_quotes.check_entry(entry, strict=True)
    failed = check_quotes.failures(results, strict=True)
    if failed:
        print("REFUSED: these quotes could not be confirmed on the vendor's page.")
        print("\n".join(check_quotes.describe(entry["id"], r) for r in failed))
        return 1

    entry = {key: entry[key] for key in schema["properties"] if key in entry}
    target.write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            n = build.build_site(ROOT, Path(tmp) / "dist", today)
    except build.BuildError as exc:
        target.unlink()
        print("Build failed, entry not kept:\n" + "\n".join(exc.errors))
        return 1
    print(f"Wrote {target.relative_to(ROOT)}. All {len(results)} quotes confirmed. "
          f"Trial build ok: {n['total']} entries.")
    for r in results:
        if r.note:
            print(check_quotes.describe(entry["id"], r))
    pending = [k for k in ("who_is_affected", "what_to_do", "source_title") if entry[k] is None]
    if pending:
        print(f"Still pending: {', '.join(pending)}.")
        task = research_template(entry, site)
        if task:
            print("\nResearch task to fill the gaps:\n")
            print(task)
    sheet = review_sheet(entry)
    if args.sheet:
        args.sheet.write_text(sheet, encoding="utf-8", newline="\n")
    print("\n--- Review sheet: does each quote support the claim above it? ---\n")
    print(sheet)
    return 0


if __name__ == "__main__":
    sys.exit(main())
