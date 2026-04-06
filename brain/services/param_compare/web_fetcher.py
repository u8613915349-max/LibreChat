from __future__ import annotations

import os
from typing import Tuple

import httpx

from playwright.sync_api import sync_playwright


class WebFetcher:
    def __init__(self) -> None:
        self.timeout = float(os.getenv("PARAM_COMPARE_HTTP_TIMEOUT_S", "30"))
        self.enable_playwright = os.getenv("PARAM_COMPARE_ENABLE_PLAYWRIGHT", "1") == "1"
        self.headers = {
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122 Safari/537.36"
        }

    def fetch(self, url: str) -> Tuple[str, str]:
        with httpx.Client(timeout=self.timeout, follow_redirects=True, headers=self.headers) as client:
            r = client.get(url)
            if r.status_code < 400 and r.text:
                return r.text, "http"
        if not self.enable_playwright:
            raise RuntimeError(f"web fetch failed for {url}")
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(url, wait_until="networkidle", timeout=int(self.timeout * 1000))
            html = page.content()
            browser.close()
        return html, "playwright"
