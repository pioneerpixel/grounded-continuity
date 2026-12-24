#!/usr/bin/env python3
"""Make a tagged link to a page of the site, for posting by hand.

Usage: python tools/utm.py /deadlines/<id>/ --source reddit-msp --medium social --campaign ews-2027-01
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import build  # noqa: E402

MEDIUMS = ["social", "email", "referral", "calendar", "feed", "print"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Make a tagged link to a page of the site.")
    ap.add_argument("path", help="a page of the site, such as /deadlines/<id>/ or /guides/<slug>/")
    ap.add_argument("--source", required=True, help="where the link sits")
    ap.add_argument("--medium", required=True, choices=MEDIUMS)
    ap.add_argument("--campaign", required=True, help="why it was posted")
    args = ap.parse_args(argv)

    site, today = build.load_site(ROOT), build.today_pacific()
    entries, errors = build.load_all(ROOT, today)
    guides, wrong = build.load_guides(ROOT, entries, site, today) if not errors else ([], [])
    errors += wrong
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    if args.path in [build.guide_path(g) for g in guides if not g["published"]]:
        print(f"{args.path} is still a draft, so the link would lead nowhere. Publish it first.", file=sys.stderr)
        return 1
    pages = build.page_paths(entries, [g for g in guides if g["published"]])
    if args.path not in pages:
        print(f"{args.path!r} is not a page the build makes. Pages:\n  " + "\n  ".join(pages), file=sys.stderr)
        return 1
    try:
        print(build.tagged_url(site, args.path, args.source, args.medium, args.campaign))
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
