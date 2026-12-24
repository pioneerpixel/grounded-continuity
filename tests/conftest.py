"""Shared fixtures: every test file builds the site into a temporary folder."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import build  # noqa: E402


@pytest.fixture(scope="session")
def root() -> Path:
    return ROOT


@pytest.fixture(scope="session")
def site() -> dict:
    return build.load_site(ROOT)


@pytest.fixture(scope="session")
def today():
    return build.today_pacific()


@pytest.fixture(scope="session")
def site_dir(tmp_path_factory, today) -> Path:
    """The site built with today's date (Pacific), as the nightly build does."""
    out = tmp_path_factory.mktemp("site") / "dist"
    build.build_site(ROOT, out, today)
    return out


@pytest.fixture(scope="session")
def entries(today) -> list[dict]:
    loaded, errors = build.load_all(ROOT, today)
    assert not errors, "\n".join(errors)
    return loaded


GUIDE = """---
title: A made-up guide about {product}
description: What the change of {date} means for a made-up office.
for: Offices that test guides & "scanners"
topic: vendor-changes
reviewed: 2026-12-20
entries: exchange-online-smtp-auth-basic-auth, exchange-online-ews-shutdown
status: published
---
<!-- SECRET-NOTE
over two lines -->
An opening line.

## First heading about {exchange-online-smtp-auth-basic-auth.vendor}
It starts in {exchange-online-smtp-auth-basic-auth.date}, and **not before**. See
[the list](/) and [Microsoft's page](https://learn.microsoft.com/en-us/exchange/).

{exchange-online-smtp-auth-basic-auth.who_is_affected}

{exchange-online-smtp-auth-basic-auth.other_dates}

> We recommend using Modern authentication (OAuth)
> to connect to our service.

> Words only this guide quotes.
> source: https://learn.microsoft.com/made-up
> read: 2026-12-19

## Second heading
- One item
  that goes on <!-- SECRET-INLINE -->
- Another

1. Step one
2. Step two
""".replace("{product}", "{exchange-online-smtp-auth-basic-auth.product}").replace(
    "of {date}", "of {exchange-online-smtp-auth-basic-auth.date}")

BACKUP_GUIDE = """---
title: A made-up guide with no deadline
description: Something about copies of files.
for: Offices with files
topic: backups
reviewed: 2026-12-21
entries:
status: published
---
## A heading
Keep **two** copies.

> Another vendor's words.
> source: https://learn.microsoft.com/made-up-backup
> read: 2026-12-19
"""

DRAFT = """---
title: SECRET-TITLE
description: SECRET-DESCRIPTION
for: SECRET-READERS
topic: backups
reviewed:
entries: exchange-online-smtp-auth-basic-auth
status: draft
---
## SECRET-HEADING
TODO: SECRET-TEXT, see [About](/about/)
"""


def copy_project(work: Path, guides: dict[str, str]) -> Path:
    """A copy of the project with only these guides, {slug: text}."""
    import shutil
    shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(
        "dist", "preview", "private", "guides", "__pycache__", ".pytest_cache", ".git", ".claude", ".github"))
    (work / "guides").mkdir()
    for slug, text in guides.items():
        (work / "guides" / f"{slug}.md").write_text(text, encoding="utf-8")
    return work


@pytest.fixture(scope="session")
def guided(tmp_path_factory, today) -> dict[str, Path]:
    """The site built without guides, with only a draft, with a published guide too, and as a preview."""
    out = {}
    for name, guides in {"none": {}, "draft": {"hidden-one": DRAFT},
                         "published": {"made-up": GUIDE, "no-deadline": BACKUP_GUIDE,
                                       "hidden-one": DRAFT}}.items():
        work = copy_project(tmp_path_factory.mktemp(name) / "proj", guides)
        out[name] = work / "dist"
        build.build_site(work, out[name], today)
    out["preview"] = work / "preview"
    build.build_site(work, out["preview"], today, drafts=True)
    return out


@pytest.fixture(scope="session")
def sourceless(tmp_path_factory, today):
    """A copy of the project with one entry's source removed, built.

    Every real entry may have a source, so this keeps the missing-source
    mark (SPEC.md 3.4) under test. Returns (dist_dir, entry_id).
    """
    import json
    import shutil
    work = tmp_path_factory.mktemp("sourceless") / "proj"
    shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(
        "dist", "__pycache__", ".pytest_cache", ".git", ".claude", ".github"))
    path = sorted((work / "entries").glob("*.json"))[0]
    e = json.loads(path.read_text(encoding="utf-8"))
    e.update(source_url=None, source_title=None, source_last_updated=None, last_checked=None)
    path.write_text(json.dumps(e, indent=2), encoding="utf-8")
    out = work / "dist"
    build.build_site(work, out, today)
    return out, e["id"]
