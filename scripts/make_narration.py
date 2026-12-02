"""Generate the demo narration with the macOS `say` voice and report scene durations.

Usage: python scripts/make_narration.py docs/narration.txt out_dir
Each line of the narration file: scene_name|text
"""
import json
import subprocess
import sys
from pathlib import Path

src, out = Path(sys.argv[1]), Path(sys.argv[2])
out.mkdir(parents=True, exist_ok=True)
durations = {}
for line in src.read_text().splitlines():
    if not line.strip():
        continue
    name, text = line.split("|", 1)
    wav = out / f"{name}.aiff"
    subprocess.run(["say", "-v", "Samantha", "-r", "182", "-o", str(wav), text], check=True)
    d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(wav)],
                       capture_output=True, text=True, check=True).stdout.strip()
    durations[name] = round(float(d), 2)
(out / "durations.json").write_text(json.dumps(durations, indent=1))
print(json.dumps(durations, indent=1), "\ntotal", round(sum(durations.values()), 1), "s")
