#!/usr/bin/env python3
"""Add an entry file safely. Usage: add_deadline.py DRAFT.json [--template-only]

Refuses a new entry without a source URL, validates with build.py's own rules,
writes entries/<id>.json, trial-builds into a temp folder, and prints a filled-in
research task if the owner keeps a template locally in private/.
"""
import json
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))
import build  # noqa: E402
from jsonschema import Draft202012Validator  # noqa: E402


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


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 2
    entry = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    site = build.load_site(ROOT)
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
    today = build.today_pacific()
    validator = Draft202012Validator(build.load_schema(ROOT))
    problems = build.validate_entry(f"entries/{target.name}", entry, validator, site, today)
    if problems:
        print("\n".join(problems))
        return 1
    target.write_text(json.dumps(entry, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    try:
        with tempfile.TemporaryDirectory() as tmp:
            n = build.build_site(ROOT, Path(tmp) / "dist", today)
    except build.BuildError as exc:
        target.unlink()
        print("Build failed, entry not kept:\n" + "\n".join(exc.errors))
        return 1
    print(f"Wrote {target.relative_to(ROOT)}. Trial build ok: {n['total']} entries.")
    pending = [k for k in ("who_is_affected", "what_to_do", "source_title") if entry.get(k) is None]
    if pending or not entry["evidence"]:
        print(f"Still pending: {', '.join(pending) or 'none'}; evidence items: {len(entry['evidence'])}.")
        task = research_template(entry, site)
        if task:
            print("\nResearch task to fill the gaps:\n")
            print(task)
    return 0


if __name__ == "__main__":
    sys.exit(main())
