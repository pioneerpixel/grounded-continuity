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
