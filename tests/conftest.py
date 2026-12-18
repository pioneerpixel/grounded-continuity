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
