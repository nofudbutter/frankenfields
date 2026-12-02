"""Capture app screenshots with the local Chrome (used for README images and UI checks).

Usage: python scripts/screenshot.py http://localhost:8599 out_prefix [tab names...]
"""
import sys
import time

from playwright.sync_api import sync_playwright

url, prefix = sys.argv[1], sys.argv[2]
tabs = sys.argv[3:] or ["Map"]
with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome", headless=True, args=["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"])
    page = browser.new_page(viewport={"width": 1600, "height": 1000}, device_scale_factor=1)
    page.goto(url, wait_until="networkidle", timeout=120_000)
    page.wait_for_selector("text=Winter wheat", timeout=180_000)
    page.wait_for_selector("canvas", timeout=120_000)
    time.sleep(15)
    for name in tabs:
        if name != "Map":
            page.get_by_role("tab", name=name).click()
            time.sleep(4)
        page.screenshot(path=f"{prefix}_{name.lower().replace(' ', '_')}.png", full_page=True)
        print("saved", f"{prefix}_{name.lower().replace(' ', '_')}.png", flush=True)
    browser.close()
