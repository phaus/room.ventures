#!/usr/bin/env python3
"""Remove people from a photo: YOLO person masks -> dilate -> LaMa inpaint.

Usage: remove_people.py <input> <output.jpg> [conf]

Pipeline:
  1. Normalize EXIF orientation losslessly (magick -auto-orient -> PNG).
     Required: cv2/YOLO ignore EXIF while iopaint/magick apply it, so masks
     would land in the wrong place on rotated photos otherwise.
  2. Detect persons with YOLO11-seg (default conf 0.15). If nothing is found,
     escalate to conf 0.05, then fall back to YOLO-World (open-vocabulary,
     catches small/low-contrast mirror reflections YOLO11-seg misses).
  3. Dilate the mask (~31 px ellipse) to cover edges/reflection halos.
  4. Inpaint with LaMa via iopaint.
  5. Write JPEG (quality 85, stripped).

Exits with "NO PERSON DETECTED" (code 1) when no detector finds a person —
the input is then left untouched, which is the correct outcome for photos
without people.

Requires: ImageMagick (magick) on PATH, and a Python env with
ultralytics + iopaint (see requirements.txt). Model weights
(yolo11n-seg.pt, yolov8s-worldv2.pt) download automatically on first use.
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
from ultralytics import YOLO

IOPAINT = shutil.which("iopaint") or str(Path(sys.executable).parent / "iopaint")
MODEL = YOLO("yolo11n-seg.pt")  # downloads ~5.6 MB on first use
WORLD = None  # lazy: yolov8s-worldv2.pt (~25 MB), only loaded as fallback


def person_mask(img_bgr, conf=0.15):
    h, w = img_bgr.shape[:2]
    results = MODEL(img_bgr, verbose=False, conf=conf)
    mask = np.zeros((h, w), np.uint8)
    n = 0
    for r in results:
        if r.masks is None:
            continue
        for i, cls in enumerate(r.boxes.cls):
            if int(cls) == 0:  # COCO class 0 = person
                m = r.masks.data[i].cpu().numpy()
                m = cv2.resize(m, (w, h), interpolation=cv2.INTER_LINEAR)
                mask = np.maximum(mask, (m > 0.5).astype(np.uint8) * 255)
                n += 1
    return mask, n


def person_mask_world(img_bgr, conf=0.05):
    """Fallback for small/low-contrast reflections YOLO11-seg misses.
    YOLO-World is a detector (no masks) -> filled boxes."""
    global WORLD
    if WORLD is None:
        WORLD = YOLO("yolov8s-worldv2.pt")
    h, w = img_bgr.shape[:2]
    r = WORLD(img_bgr, verbose=False, conf=conf)[0]
    mask = np.zeros((h, w), np.uint8)
    n = 0
    if r.boxes is not None:
        for c, b in zip(r.boxes.cls, r.boxes.xyxy):
            if r.names[int(c)] in ("person", "human", "man", "woman"):
                x1, y1, x2, y2 = (int(v) for v in b)
                cv2.rectangle(mask, (x1, y1), (x2, y2), 255, -1)
                n += 1
    return mask, n


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    conf = float(sys.argv[3]) if len(sys.argv) > 3 else 0.15
    # Normalize EXIF orientation FIRST (lossless PNG).
    normdir = Path(tempfile.mkdtemp())
    norm = normdir / "norm.png"
    subprocess.run(["magick", str(src), "-auto-orient", "-strip", str(norm)], check=True)
    img = cv2.imread(str(norm))
    if img is None:
        sys.exit(f"cannot read {src}")
    mask, n = person_mask(img, conf)
    if n == 0 and conf >= 0.15:
        # faint/small reflections can sit below 0.15 — escalate before giving up
        print(f"{src.name}: 0 persons @conf {conf}, retrying @0.05", flush=True)
        mask, n = person_mask(img, 0.05)
    if n == 0:
        print(f"{src.name}: YOLO11-seg found 0 persons, trying YOLO-World fallback", flush=True)
        mask, n = person_mask_world(img)
    cov = (mask > 0).mean() * 100
    print(f"{src.name}: {n} person(s), mask coverage {cov:.1f}%", flush=True)
    if n == 0:
        sys.exit(f"NO PERSON DETECTED in {src}")
    # dilate to cover edges/reflection halo
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31))
    mask = cv2.dilate(mask, kernel)

    work = Path(tempfile.mkdtemp())
    mask_path = work / "mask.png"
    cv2.imwrite(str(mask_path), mask)
    subprocess.run(
        [IOPAINT, "run", "--model", "lama", "--device", "cpu",
         "--image", str(norm), "--mask", str(mask_path), "--output", str(work)],
        check=True, capture_output=True,
    )
    # iopaint writes <input stem>.png into the output dir; never pick the mask
    gen = work / "norm.png"
    if not gen.exists():
        gen = next((p for p in work.glob("*.png") if p != mask_path), None)
    if gen is None:
        sys.exit("no iopaint output")
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["magick", str(gen), "-auto-orient", "-quality", "85", "-strip", str(out)], check=True)
    print(f"OK: {out}", flush=True)


if __name__ == "__main__":
    main()
