"""Playwright (Chromium) against the built folder, served by python -m http.server."""
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

from conftest import ROOT

ENTRY_IDS = sorted(p.stem for p in (ROOT / "entries").glob("*.json"))
ENTRY_URLS = [f"/deadlines/{i}/" for i in ENTRY_IDS]
URLS = ["/"] + ENTRY_URLS + ["/vendors/microsoft/", "/about/"]
GUIDE_URL, GUIDE_ENTRY_URL = "/guides/made-up/", "/deadlines/exchange-online-smtp-auth-basic-auth/"
GUIDED_URLS = ["/", "/guides/", GUIDE_URL, GUIDE_ENTRY_URL, "/about/"]
WIDTHS = [320, 375, 1280]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server(site_dir):
    yield from serve(site_dir)


@pytest.fixture(scope="module")
def sourceless_server(sourceless):
    yield from serve(sourceless[0])


@pytest.fixture(scope="module")
def guided_server(guided):
    yield from serve(guided["published"])


def serve(site_dir):
    port = free_port()
    proc = subprocess.Popen(
        [sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1",
         "--directory", str(site_dir)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(base + "/", timeout=1).close()
            break
        except Exception:
            time.sleep(0.1)
    else:
        proc.kill()
        pytest.fail("local server did not start")
    yield base, port
    proc.kill()
    proc.wait()


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("path", URLS)
def test_page_loads_cleanly(page, server, path, width):
    loads_cleanly(page, server, path, width)


@pytest.mark.parametrize("width", WIDTHS)
@pytest.mark.parametrize("path", GUIDED_URLS)
def test_page_loads_cleanly_with_guides(page, guided_server, path, width):
    loads_cleanly(page, guided_server, path, width)


def loads_cleanly(page, server, path, width):
    base, port = server
    errors, hosts = [], set()
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: hosts.add(r.url.split("/")[2]) if r.url.startswith("http") else None)
    page.set_viewport_size({"width": width, "height": 800})
    resp = page.goto(base + path)
    assert resp.status == 200
    page.wait_for_load_state("networkidle")
    assert errors == []
    assert hosts <= {f"127.0.0.1:{port}"}, hosts
    assert page.locator("h1, h2").first.is_visible()
    if width < 640:
        overflow = page.evaluate(
            "document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert overflow <= 0, f"page scrolls sideways by {overflow}px"


def use_wide_font(page):
    """System fonts differ by device; check positions with a wide one (Linux CI's default is similar)."""
    page.add_style_tag(content="body { font-family: Verdana, 'DejaVu Sans', sans-serif !important; }")


def test_first_deadline_is_near_the_top_on_a_phone(page, server):
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(server[0] + "/")
    use_wide_font(page)
    assert page.locator("ol.deadlines li").first.bounding_box()["y"] <= 420


@pytest.mark.parametrize("path", ENTRY_URLS)
def test_vendor_link_needs_no_scrolling_on_a_phone(page, server, path):
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(server[0] + path)
    use_wide_font(page)
    box = page.locator("#source a.notice").bounding_box()
    assert box["y"] + box["height"] <= 812, box


@pytest.mark.parametrize("path", ["/", ENTRY_URLS[0], "/vendors/microsoft/"])
def test_navigation_targets_are_tall_enough(page, server, path):
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(server[0] + path)
    for link in page.locator("nav a, a.notice, .actions a, .follow a").all():
        assert link.bounding_box()["height"] >= 44, link.inner_text()


def test_quotes_are_folded_on_screen_and_printed(page, server):
    page.goto(server[0] + ENTRY_URLS[0])
    quote = page.locator("details blockquote").first
    assert not quote.is_visible()
    page.locator("summary").first.click()
    assert quote.is_visible()
    page.reload()
    height = "document.querySelector('details blockquote').getBoundingClientRect().height"
    page.emulate_media(media="print")
    assert page.evaluate(height) > 0


def test_missing_source_mark_is_visible(page, sourceless_server, sourceless):
    base, _ = sourceless_server
    entry_id = sourceless[1]
    page.set_viewport_size({"width": 375, "height": 800})
    page.goto(base + "/")
    tag = page.locator(f'li[data-id="{entry_id}"] [data-missing="source"]')
    assert tag.is_visible()
    assert page.locator('[data-missing="source"]').count() == 1
    page.goto(f"{base}/deadlines/{entry_id}/")
    mark = page.locator('p.missing[data-missing="source"]')
    assert mark.is_visible()
    assert "Source link not yet added" in mark.inner_text()


def test_footer_email_link(page, server):
    base, _ = server
    for path in URLS[:2]:  # home and one entry
        page.goto(base + path)
        link = page.locator('footer a[href^="mailto:"]')
        assert link.get_attribute("href").startswith("mailto:groundedcontinuity@protonmail.com?subject=Correction%3A%20")
        assert link.inner_text() == "groundedcontinuity@protonmail.com"


def test_404_page_is_served(page, server):
    base, _ = server
    page.goto(base + "/404.html")
    assert "That page isn't here." in page.locator("h1").inner_text()


# ---- with a published guide

@pytest.mark.parametrize("width", [320, 375])
def test_header_links_share_one_row_on_a_phone(page, guided_server, width):
    page.set_viewport_size({"width": width, "height": 812})
    page.goto(guided_server[0] + "/")
    use_wide_font(page)
    links = page.locator(".site-header nav a")
    assert links.all_inner_texts() == ["Deadlines", "Guides", "About"]
    assert len({link.bounding_box()["y"] for link in links.all()}) == 1
    if width == 375:
        assert page.locator("ol.deadlines li").first.bounding_box()["y"] <= 420


@pytest.mark.parametrize("path", ENTRY_URLS)
def test_vendor_link_still_needs_no_scrolling_with_guides(page, guided_server, path):
    test_vendor_link_needs_no_scrolling_on_a_phone(page, guided_server, path)


@pytest.mark.parametrize("width", [320, 375])
@pytest.mark.parametrize("path", ["/guides/", GUIDE_URL])
def test_guide_targets_are_tall_enough(page, guided_server, path, width):
    page.set_viewport_size({"width": width, "height": 812})
    page.goto(guided_server[0] + path)
    for link in page.locator("nav a, a.notice, .guides a, .see a, summary").all():
        assert link.bounding_box()["height"] >= 44, link.inner_text()


def test_a_guide_works_by_keyboard(page, guided_server):
    """Tab reaches every link and fold in order, each with a visible outline. Enter follows and opens them."""
    page.set_viewport_size({"width": 375, "height": 812})
    page.goto(guided_server[0] + "/")
    for _ in range(20):
        page.keyboard.press("Tab")
        if page.evaluate("document.activeElement.textContent") == "Guides":
            break
    page.keyboard.press("Enter")
    page.wait_for_url("**/guides/")
    page.locator(".guides a").first.focus()
    page.keyboard.press("Enter")
    page.wait_for_url(f"**{GUIDE_URL}")

    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.className") == "skip"
    total = page.locator("a, summary").count() - page.locator("details:not([open]) blockquote a, details .cite a").count()
    seen = 1
    while seen < total:
        page.keyboard.press("Tab")
        look = page.evaluate("""() => { const e = document.activeElement, s = getComputedStyle(e);
            return [e.tagName, s.outlineStyle, parseFloat(s.outlineWidth)]; }""")
        assert look[0] in ("A", "SUMMARY") and look[1] == "solid" and look[2] >= 2, (seen, look)
        seen += 1
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.className") in ("", "skip")  # that was the last one

    page.locator("summary").first.focus()
    page.keyboard.press("Enter")
    assert page.locator("details blockquote").first.is_visible()


def test_a_guide_prints_with_its_quotes_and_address(page, guided_server, site):
    page.goto(guided_server[0] + GUIDE_URL)
    page.emulate_media(media="print")
    assert page.evaluate("document.querySelector('details blockquote').getBoundingClientRect().height") > 0
    assert not page.locator(".site-header nav").is_visible()
    assert page.locator("footer .print-url").inner_text() == site["base_url"] + GUIDE_URL
    assert page.get_by_text("If you have any questions or need any help").is_visible()
    assert page.locator("main > .cite .print-url").last.inner_text() == "https://learn.microsoft.com/made-up"
