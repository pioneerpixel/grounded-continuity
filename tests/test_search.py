"""Search: titles, canonicals, sitemap, structured data and the domain they come from."""
import json
import shutil
import struct
import xml.etree.ElementTree as ET

import pytest

import build
from conftest import ROOT
from htmlutil import parse_file

SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def indexable(site_dir):
    """Page path -> parsed page, for every page except the 404."""
    pages = {}
    for p in sorted(site_dir.rglob("index.html")):
        rel = p.parent.relative_to(site_dir).as_posix()
        pages["/" if rel == "." else f"/{rel}/"] = parse_file(p)
    return pages


def title_of(site_dir, path):
    raw = (site_dir / path.lstrip("/") / "index.html").read_text(encoding="utf-8")
    return build.html.unescape(raw.split("<title>")[1].split("</title>")[0])


def ld_of(site_dir, path):
    raw = (site_dir / path.lstrip("/") / "index.html").read_text(encoding="utf-8")
    block = raw.split('<script type="application/ld+json">')[1].split("</script>")[0]
    assert "<" not in block
    return {node["@type"]: node for node in json.loads(block)["@graph"]}


def meta(page, **attrs):
    found = page.find("meta", **attrs)
    assert len(found) == 1, attrs
    return found[0]["content"]


def test_titles_are_unique_and_short(site_dir, entries):
    titles = {path: title_of(site_dir, path) for path in indexable(site_dir)}
    assert len(set(titles.values())) == len(titles), titles
    for e in entries:
        if "search_title" in e:
            title = titles[build.entry_path(e)]
            assert title == f"{e['search_title']}: {build.fmt_date(e['date'])}"
            assert len(title) <= 60, title


def test_descriptions_are_unique(site_dir):
    found = [meta(page, name="description") for page in indexable(site_dir).values()]
    assert len(set(found)) == len(found)


def test_head_tags(site_dir, site):
    for path, page in indexable(site_dir).items():
        url = site["base_url"] + path
        assert [a["href"] for a in page.find("link", rel="canonical")] == [url]
        assert meta(page, property="og:url") == url
        assert meta(page, property="og:title") == title_of(site_dir, path)
        assert meta(page, property="og:image") == site["base_url"] + "/og.png"
        assert meta(page, property="og:image:width") == "1200"
        assert meta(page, property="og:image:height") == "630"
        assert meta(page, property="og:image:alt") == f"{site['name']}: {site['home_heading']}"
        assert meta(page, name="twitter:card") == "summary_large_image"
        assert page.find("link", rel="icon") and page.find("link", rel="apple-touch-icon")
        assert not page.find("meta", name="robots")
    missing = parse_file(site_dir / "404.html")
    assert meta(missing, name="robots") == "noindex"
    assert not missing.find("link", rel="canonical")


def test_sitemap_matches_the_built_pages(site_dir, site, entries):
    root = ET.parse(site_dir / "sitemap.xml").getroot()
    found = {u.find(f"{SITEMAP_NS}loc").text: u.findtext(f"{SITEMAP_NS}lastmod")
             for u in root.iter(f"{SITEMAP_NS}url")}
    assert set(found) == {site["base_url"] + path for path in indexable(site_dir)}
    for e in entries:
        assert found[site["base_url"] + build.entry_path(e)] == build.lastmod(e)
    assert found[site["base_url"] + "/"] == max(build.lastmod(e) for e in entries if build.lastmod(e))


def test_lastmod_comes_from_the_data():
    entry = {"evidence": [{"retrieved_on": "2026-01-02"}], "changes": [{"changed_on": "2026-03-04"}]}
    assert build.lastmod(entry) == "2026-03-04"
    assert build.lastmod({"evidence": [], "changes": []}) is None


def test_structured_data(site_dir, site, entries):
    home = ld_of(site_dir, "/")
    assert set(home) == {"WebSite", "Dataset"}
    assert home["Dataset"]["distribution"]["contentUrl"] == site["base_url"] + "/deadlines.json"
    assert "license" not in home["Dataset"]
    for e in entries:
        graph = ld_of(site_dir, build.entry_path(e))
        assert set(graph) == {"BreadcrumbList", "WebPage"}
        cited = graph["WebPage"]["citation"]
        assert e["source_url"] is None or e["source_url"] in cited
        assert all(build.url_problem(u, site) is None for u in cited)
    for page_path in site_dir.rglob("*.html"):
        assert site["email"] not in page_path.read_text(encoding="utf-8")


def test_crawl_files_and_images(site_dir, site):
    robots = (site_dir / "robots.txt").read_text(encoding="utf-8").splitlines()
    assert "Allow: /" in robots and f"Sitemap: {site['base_url']}/sitemap.xml" in robots
    assert "Disallow" not in " ".join(robots)
    assert "/deadlines/ / 301" in (site_dir / "_redirects").read_text(encoding="utf-8").splitlines()
    assert (site_dir / "favicon.ico").read_bytes()[:8] == struct.pack("<HHHBB", 0, 1, 1, 48, 48)
    for name, size in (("apple-touch-icon.png", (180, 180)), ("og.png", (1200, 630))):
        data = (site_dir / name).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", data[16:24]) == size


@pytest.fixture(scope="module")
def moved(tmp_path_factory, today):
    """A build with another domain, licence and verification codes."""
    work = tmp_path_factory.mktemp("moved") / "proj"
    shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(
        "dist", "private", "__pycache__", ".pytest_cache", ".git", ".claude", ".github"))
    site = build.load_site(work)
    site.update(base_url="https://deadlines.example", data_license_url="https://license.example/x",
                verification={"google": "g-code", "bing": "b-code"})
    (work / "site.json").write_text(json.dumps(site), encoding="utf-8")
    build.build_site(work, work / "dist", today)
    return work / "dist"


def test_another_base_url_leaves_no_trace_of_the_old_one(moved, site):
    old = site["base_url"].split("//")[1].encode()
    for path in moved.rglob("*"):
        if path.is_file():
            assert old not in path.read_bytes(), path.name


def test_licence_and_verification_when_set(moved):
    assert ld_of(moved, "/")["Dataset"]["license"] == "https://license.example/x"
    page = parse_file(moved / "index.html")
    assert meta(page, name="google-site-verification") == "g-code"
    assert meta(page, name="msvalidate.01") == "b-code"
