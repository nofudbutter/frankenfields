"""Record the app scenes of the demo video (see docs/demo_script.md) with the local Chrome.

Usage: python scripts/record_demo.py http://localhost:8599 out_dir
Writes one .webm per scene; scripts/make_video.sh adds narration and joins them.
"""
import shutil
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

URL, OUT = sys.argv[1], Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
ARGS = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]
SIZE = {"width": 1600, "height": 900}


def scene(p, name, actions, seconds):
    ctx = p.chromium.launch(channel="chrome", headless=True, args=ARGS).new_context(
        viewport=SIZE, record_video_dir=str(OUT / "raw"), record_video_size=SIZE)
    page = ctx.new_page()
    page.goto(URL, wait_until="networkidle", timeout=180_000)
    page.wait_for_selector("text=Winter wheat", timeout=180_000)
    page.wait_for_selector("canvas", timeout=180_000)
    time.sleep(8)
    t0 = time.time()
    actions(page)
    time.sleep(max(0, seconds - (time.time() - t0)))
    path = page.video.path()
    ctx.close()
    shutil.move(path, OUT / f"{name}.webm")
    print("recorded", name, flush=True)


def tab(page, name):
    page.get_by_role("tab", name=name).click()
    time.sleep(3)


def map_actions(page):
    time.sleep(3)
    page.get_by_text("Show Sentinel-2 NDVI").click()
    time.sleep(7)
    page.get_by_text("Show Sentinel-2 NDVI").click()
    time.sleep(4)
    box = page.locator("canvas").first.bounding_box()
    page.mouse.click(box["x"] + box["width"] * 0.55, box["y"] + box["height"] * 0.62)
    time.sleep(8)
    slider = page.get_by_role("slider")
    slider.focus()
    for _ in range(4):
        page.keyboard.press("ArrowRight")
        time.sleep(0.6)
    time.sleep(6)


with sync_playwright() as p:
    scene(p, "1_open", lambda pg: time.sleep(2), 18)
    scene(p, "2_data", lambda pg: (tab(pg, "Data"), pg.mouse.wheel(0, 500), time.sleep(6)), 22)
    scene(p, "3_map", map_actions, 40)
    scene(p, "4_report", lambda pg: (tab(pg, "Report"), time.sleep(8), pg.mouse.wheel(0, 400)), 25)
    scene(p, "5_validation", lambda pg: (tab(pg, "Validation"), time.sleep(10), tab(pg, "Agent log"), time.sleep(6)), 25)
    scene(p, "7_close", lambda pg: time.sleep(2), 10)
