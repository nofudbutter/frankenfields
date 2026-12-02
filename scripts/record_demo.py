"""Record the app scenes of the demo video with the local Chrome (see docs/demo_script.md).

Usage: python scripts/record_demo.py http://localhost:8599 out_dir durations.json
Writes one .webm per scene, each at least as long as its narration (+ padding).
"""
import json
import shutil
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

URL, OUT = sys.argv[1], Path(sys.argv[2])
DUR = json.loads(Path(sys.argv[3]).read_text())
OUT.mkdir(parents=True, exist_ok=True)
ARGS = ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]
SIZE = {"width": 1600, "height": 900}
PARCEL = "24956"  # Gaocheng 2026: clear winter wheat -> summer maize curve
PAD = 2.0


def tab(page, name):
    page.get_by_role("tab", name=name).click()
    time.sleep(2.5)


def scene(p, name, actions):
    browser = p.chromium.launch(channel="chrome", headless=True, args=ARGS)
    ctx = browser.new_context(viewport=SIZE, record_video_dir=str(OUT / "raw"), record_video_size=SIZE)
    page = ctx.new_page()
    page.goto(URL, wait_until="networkidle", timeout=180_000)
    page.wait_for_selector("text=Winter wheat", timeout=180_000)
    page.wait_for_selector("canvas", timeout=180_000)
    time.sleep(10)
    lead = time.time() - ctx_start[0]
    t0 = time.time()
    actions(page)
    time.sleep(max(0, DUR[name] + PAD - (time.time() - t0)))
    video = page.video
    ctx.close()
    browser.close()
    shutil.move(video.path(), OUT / f"{name}.webm")
    (OUT / f"{name}.lead").write_text(f"{lead:.2f}")
    print("recorded", name, f"(skip first {lead:.1f}s)", flush=True)


ctx_start = [0.0]


def run(p, name, actions):
    if (OUT / f"{name}.webm").exists():
        print("exists", name, flush=True)
        return
    for attempt in range(2):
        try:
            ctx_start[0] = time.time()
            scene(p, name, actions)
            return
        except Exception as exc:  # noqa: BLE001 - retry once, then report
            print(f"scene {name} attempt {attempt + 1} failed: {exc!r}", flush=True)


def open_actions(page):
    time.sleep(6)
    box = page.locator("canvas").first.bounding_box()
    page.mouse.move(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.55)
    for _ in range(3):
        page.mouse.wheel(0, -120)
        time.sleep(1.2)


def data_actions(page):
    tab(page, "Data")
    time.sleep(7)
    page.mouse.wheel(0, 420)
    time.sleep(6)
    page.mouse.wheel(0, 420)


def map_actions(page):
    page.get_by_text("Show Sentinel-2 NDVI").click()
    time.sleep(6)
    page.get_by_text("Show Sentinel-2 NDVI").click()
    time.sleep(2)
    box = page.get_by_label("Parcel ID")
    box.fill(PARCEL)
    box.press("Enter")
    time.sleep(9)
    slider = page.get_by_role("slider")
    slider.focus()
    for _ in range(5):
        page.keyboard.press("ArrowRight")
        time.sleep(0.8)


def report_actions(page):
    tab(page, "Report")
    time.sleep(6)
    page.mouse.wheel(0, 380)


def validation_actions(page):
    tab(page, "Validation")
    time.sleep(10)
    tab(page, "Agent log")


with sync_playwright() as p:
    run(p, "1_open", open_actions)
    run(p, "2_data", data_actions)
    run(p, "3_map", map_actions)
    run(p, "4_report", report_actions)
    run(p, "5_validation", validation_actions)
