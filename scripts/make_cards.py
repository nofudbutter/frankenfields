"""Render the neutral title, Kiro and closing cards (1600x900 PNG) for the demo video.

Usage: python scripts/make_cards.py out_dir
"""
import sys
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from frankenfields import store

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
W, H = 1600, 900
BG, INK, MUTED, ACCENT, PANEL, LINE = "#FFFFFF", "#1F2328", "#5A6270", "#3B5B7A", "#F4F5F7", "#E3E5E8"


def font(size, bold=False, mono=False):
    names = (["/System/Library/Fonts/SFNSMono.ttf", "/System/Library/Fonts/Menlo.ttc"] if mono else
             ["/System/Library/Fonts/SFNS.ttf", "/System/Library/Fonts/Helvetica.ttc"])
    for n in names:
        try:
            f = ImageFont.truetype(n, size)
            if bold and not mono:
                try:
                    f.set_variation_by_name("Semibold")
                except Exception:  # noqa: BLE001
                    pass
            return f
        except OSError:
            continue
    return ImageFont.load_default()


def title_card():
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 14, H], fill=ACCENT)
    d.text((140, 300), "FrankenFields", font=font(96, True), fill=INK)
    d.text((144, 430), "Planting-structure reports for every county,", font=font(40), fill=MUTED)
    d.text((144, 482), "from free satellite imagery and old crop maps.", font=font(40), fill=MUTED)
    d.text((144, 640), "Sentinel-2  |  historical 30 m crop maps  |  TabPFN  |  built with Kiro", font=font(28), fill=ACCENT)
    im.save(OUT / "0_title.png")


def kiro_card():
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.text((80, 60), "Built with Kiro", font=font(54, True), fill=INK)
    d.text((82, 132), "Spec-driven development, steering, hooks and an MCP server", font=font(28), fill=MUTED)
    # left: the /.kiro folder
    d.rounded_rectangle([80, 200, 700, 840], radius=8, fill=PANEL, outline=LINE)
    tree = [".kiro/", "  specs/crop-structure-agent/", "    requirements.md", "    design.md", "    tasks.md",
            "  steering/", "    product.md   tech.md", "    geodata.md   structure.md",
            "  hooks/", "    guard-commit.json", "    test-after-python-edit.json", "    spec-sync.json",
            "    session-status.json", "  settings/mcp.json"]
    for i, line in enumerate(tree):
        d.text((110, 228 + i * 41), line, font=font(25, mono=True), fill=INK if line.strip().endswith("/") else MUTED)
    # right: real MCP tool output
    d.rounded_rectangle([740, 200, 1520, 840], radius=8, fill=PANEL, outline=LINE)
    d.text((770, 222), "Kiro chat -> MCP tool  get_report(\"130182\", 2026)", font=font(24, mono=True), fill=ACCENT)
    run = store.load("130182", 2026)
    y = 280
    d.text((770, y), f"{run.county['name']}, season {run.year}", font=font(30, True), fill=INK)
    y += 56
    for _, r in run.crops.iterrows():
        if r["crop"] == "total":
            continue
        d.text((770, y), r["label"], font=font(26), fill=INK)
        d.text((1180, y), f"{r['sown_area_ha']:>10,.0f} ha", font=font(26, mono=True), fill=INK)
        d.text((1400, y), f"{r['share_of_sown_area_pct']:5.1f}%", font=font(26, mono=True), fill=MUTED)
        y += 46
    y += 20
    info = store.explain(run, 24956)
    d.text((770, y), "explain_parcel(24956)", font=font(24, mono=True), fill=ACCENT)
    y += 44
    for line in textwrap.wrap(f"{info['pattern_label']}, confidence {100 * info['confidence']:.0f}%, {info['area_ha']:.1f} ha. "
                              "NDVI " + " ".join(f"{k} {v:.2f}" for k, v in info["monthly_ndvi"].items()), 48):
        d.text((770, y), line, font=font(25), fill=INK)
        y += 38
    im.save(OUT / "6_kiro.png")


def close_card():
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, 14, H], fill=ACCENT)
    d.text((140, 330), "FrankenFields", font=font(84, True), fill=INK)
    d.text((144, 450), "Old maps, free satellites, one report for every county.", font=font(38), fill=MUTED)
    d.text((144, 600), "github.com/nofudbutter/frankenfields   |   MIT license", font=font(30), fill=ACCENT)
    im.save(OUT / "7_close.png")


title_card()
kiro_card()
close_card()
print("cards written to", OUT)
