#!/usr/bin/env python3
"""Inpaint a region of a photo with an existing mask (LaMa via iopaint).

Usage: inpaint_with_mask.py <image> <mask.png> <output.jpg>

The mask must be white-on-black and match the image's *displayed* orientation.
EXIF orientation is normalized losslessly before inpainting, so pass masks
that correspond to the auto-oriented image (generate them from the normalized
image, e.g. via remove_people.py's detection step).

Requires: ImageMagick (magick) on PATH, Python env with iopaint.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

IOPAINT = shutil.which("iopaint") or str(Path(sys.executable).parent / "iopaint")

src, mask, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
work = Path(tempfile.mkdtemp())
# Normalize EXIF orientation FIRST (lossless PNG), same reason as remove_people.py.
norm = work / "norm.png"
subprocess.run(["magick", str(src), "-auto-orient", "-strip", str(norm)], check=True)
subprocess.run(
    [IOPAINT, "run", "--model", "lama", "--device", "cpu",
     "--image", str(norm), "--mask", str(mask), "--output", str(work)],
    check=True, capture_output=True,
)
gen = work / "norm.png"
if not gen.exists():
    gen = next((p for p in work.glob("*.png") if p not in (mask, norm)), None)
if gen is None:
    sys.exit("no iopaint output")
out.parent.mkdir(parents=True, exist_ok=True)
subprocess.run(["magick", str(gen), "-auto-orient", "-quality", "85", "-strip", str(out)], check=True)
print(f"OK: {out}")
