"""Assemble the demo video: title card, recorded app scenes, Kiro card, closing card + narration.

Usage: python scripts/make_video.py /tmp/ff_video docs/demo/frankenfields_demo.mp4
Expects <work>/audio/*.aiff + durations.json, <work>/scenes/*.webm + *.lead, <work>/cards/*.png.
"""
import json
import subprocess
import sys
from pathlib import Path

WORK, OUT = Path(sys.argv[1]), Path(sys.argv[2])
DUR = json.loads((WORK / "audio" / "durations.json").read_text())
PAD = 1.2
SEG = WORK / "segments"
SEG.mkdir(exist_ok=True)
V = ["-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30",
     "-vf", "scale=1600:900:force_original_aspect_ratio=decrease,pad=1600:900:(ow-iw)/2:(oh-ih)/2:white"]
A = ["-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2"]


def ff(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def card(png, seconds, audio=None, out=None):
    src = ["-loop", "1", "-t", f"{seconds:.2f}", "-i", str(png)]
    if audio:
        src += ["-i", str(audio)]
        mix = ["-filter_complex", f"[1:a]apad,atrim=0:{seconds:.2f}[a]", "-map", "0:v", "-map", "[a]"]
    else:
        src += ["-f", "lavfi", "-t", f"{seconds:.2f}", "-i", "anullsrc=r=48000:cl=stereo"]
        mix = ["-map", "0:v", "-map", "1:a"]
    ff(*src, *mix, *V, *A, "-t", f"{seconds:.2f}", str(out))


def scene(name, out):
    seconds = DUR[name] + PAD
    lead = float((WORK / "scenes" / f"{name}.lead").read_text())
    ff("-ss", f"{lead:.2f}", "-i", str(WORK / "scenes" / f"{name}.webm"), "-i", str(WORK / "audio" / f"{name}.aiff"),
       "-filter_complex", f"[1:a]apad,atrim=0:{seconds:.2f}[a]", "-map", "0:v", "-map", "[a]",
       *V, *A, "-t", f"{seconds:.2f}", str(out))


parts = []
card(WORK / "cards" / "0_title.png", 3.0, out=SEG / "00.mp4"); parts.append(SEG / "00.mp4")
for i, name in enumerate(["1_open", "2_data", "3_map", "4_report", "5_validation"], start=1):
    scene(name, SEG / f"{i:02d}.mp4"); parts.append(SEG / f"{i:02d}.mp4")
card(WORK / "cards" / "6_kiro.png", DUR["6_kiro"] + PAD, WORK / "audio" / "6_kiro.aiff", SEG / "06.mp4"); parts.append(SEG / "06.mp4")
card(WORK / "cards" / "7_close.png", DUR["7_close"] + 2.5, WORK / "audio" / "7_close.aiff", SEG / "07.mp4"); parts.append(SEG / "07.mp4")
lst = SEG / "list.txt"
lst.write_text("".join(f"file '{p}'\n" for p in parts))
OUT.parent.mkdir(parents=True, exist_ok=True)
ff("-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", "-movflags", "+faststart", str(OUT))
d = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(OUT)],
                   capture_output=True, text=True).stdout.strip()
print(f"wrote {OUT} ({float(d):.1f} s, {OUT.stat().st_size / 1e6:.1f} MB)")
