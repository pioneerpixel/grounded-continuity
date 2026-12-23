"""Every external link in the built pages (network). Only 404/410/unknown domain fail."""
import socket
import urllib.error
import urllib.request
import warnings
from concurrent.futures import ThreadPoolExecutor

import pytest

from htmlutil import parse_file

pytestmark = pytest.mark.network

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def check(url: str):
    """Return ('ok'|'warn'|'fail', detail)."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*"})
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return ("ok", str(resp.status))
    except urllib.error.HTTPError as exc:
        if exc.code in (404, 410):
            return ("fail", f"HTTP {exc.code}")
        return ("warn", f"HTTP {exc.code}")
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, socket.gaierror):
            return ("fail", f"domain does not exist ({exc.reason})")
        return ("warn", f"network error: {exc.reason}")
    except Exception as exc:  # timeouts and anything odd
        return ("warn", f"{type(exc).__name__}: {exc}")


def test_mailto_links_are_well_formed(site_dir):
    for page_path in site_dir.rglob("*.html"):
        for href in parse_file(page_path).attr_values("href"):
            if href.startswith("mailto:"):
                address = href[len("mailto:"):].split("?")[0]
                assert address == "" and "?subject=" in href or address.count("@") == 1
                assert " " not in href and href.count("?") <= 1


def test_external_links_work(site_dir, site):
    urls = set()
    for page_path in site_dir.rglob("*.html"):
        urls.update(h for h in parse_file(page_path).attr_values("href") if h.startswith("http"))
    # our own pages may not be published yet
    urls = {u.split("#")[0] for u in urls if not u.startswith(site["base_url"] + "/")}
    # archived copies don't move, and the archive limits automated requests
    urls = sorted(u for u in urls if not u.startswith("https://web.archive.org/"))
    assert urls
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(check, urls))
    failures = []
    for url, (verdict, detail) in zip(urls, results):
        if verdict == "fail":
            failures.append(f"{url}: {detail}")
        elif verdict == "warn":
            warnings.warn(f"could not confirm {url} ({detail}); open it by hand", UserWarning)
    assert not failures, "\n" + "\n".join(failures)
