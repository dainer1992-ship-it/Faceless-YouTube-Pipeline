#!/usr/bin/env python3
"""Stitch slide PNGs + audio.mp3 into final_video.mp4"""
import sys, subprocess, tempfile, os
from pathlib import Path

FFMPEG = "/opt/homebrew/bin/ffmpeg"
DATE = sys.argv[1]
DAILY = Path(f"/Users/your-name/Desktop/your-name OS/AGI BUSINESS/Faceless YouTube Channel/daily/{DATE}")
AUDIO = DAILY / "audio.mp3"
OUTPUT = DAILY / "final_video.mp4"

if not AUDIO.exists():
    print(f"❌ No audio.mp3 for {DATE}"); sys.exit(1)

# Get audio duration
r = subprocess.run([FFMPEG, "-i", str(AUDIO)], capture_output=True, text=True)
dur_line = [l for l in r.stderr.split('\n') if 'Duration' in l]
if not dur_line:
    print("❌ Could not read audio duration"); sys.exit(1)
ts = dur_line[0].split("Duration:")[1].split(",")[0].strip()
h, m, s = ts.split(":")
DURATION = float(h)*3600 + float(m)*60 + float(s)
print(f"🎵 Audio duration: {DURATION:.1f}s ({ts})")

# Get slides sorted
slides = sorted(DAILY.glob("slide_*.png"))
COUNT = len(slides)
print(f"🖼  Slides found: {COUNT}")
if COUNT < 2:
    print("❌ Not enough slides"); sys.exit(1)

# Duration per slide
INTRO = 8.0
OUTRO = 12.0
MID_COUNT = COUNT - 2
MID_DUR = (DURATION - INTRO - OUTRO) / max(MID_COUNT, 1)
print(f"⏱  intro={INTRO}s | mid={MID_DUR:.2f}s × {MID_COUNT} | outro={OUTRO}s")

# Write concat file using a temp file
with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
    concat_path = f.name
    for i, slide in enumerate(slides):
        if i == 0:
            dur = INTRO
        elif i == COUNT - 1:
            dur = OUTRO
        else:
            dur = MID_DUR
        f.write(f"file '{str(slide)}'\n")
        f.write(f"duration {dur:.4f}\n")
    # Repeat last frame
    f.write(f"file '{str(slides[-1])}'\n")

print(f"📋 Concat: {concat_path}")
print(f"🎬 Stitching → {OUTPUT.name}...")

cmd = [
    FFMPEG, "-y",
    "-f", "concat", "-safe", "0", "-i", concat_path,
    "-i", str(AUDIO),
    "-c:v", "libx264", "-preset", "fast", "-crf", "23",
    "-c:a", "aac", "-b:a", "192k",
    "-pix_fmt", "yuv420p",
    "-t", str(DURATION),
    str(OUTPUT)
]
result = subprocess.run(cmd, capture_output=True, text=True)

os.unlink(concat_path)

if OUTPUT.exists():
    size_mb = OUTPUT.stat().st_size / 1024 / 1024
    print(f"✅ Done: {OUTPUT} ({size_mb:.1f} MB)")
else:
    print(f"❌ Stitch failed:\n{result.stderr[-500:]}")
    sys.exit(1)
