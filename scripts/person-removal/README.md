# Person Removal

Removes visible people (faces, bodies, mirror reflections) from review photos
before they are committed. Part of the photo ingest pipeline (see
`AGENTS.md`, step "Remove people").

## Setup

```bash
python3 -m venv .venv          # Python 3.10–3.12 (onnxruntime has no 3.13+ wheels yet)
.venv/bin/pip install -r requirements.txt
brew install imagemagick       # for `magick`
```

Optional, for the triage scan: [Ollama](https://ollama.com/) with `minicpm-v`
(`ollama pull minicpm-v`).

Model weights (`yolo11n-seg.pt`, `yolov8s-worldv2.pt`, LaMa) download
automatically on first use.

## Usage

```bash
# Triage (optional): flag photos that likely contain people
.venv/bin/python scripts/person-removal/scan_people.py scan-results.tsv

# Remove people from a photo (authoritative step)
.venv/bin/python scripts/person-removal/remove_people.py <input> <output.jpg>

# Batch: process every review photo, keep originals untouched
for f in static/images/reviews/*/*.{jpg,jpeg}; do
  .venv/bin/python scripts/person-removal/remove_people.py "$f" "cleaned/$(echo "$f" | tr / -)" || true
done
```

`remove_people.py` exits with `NO PERSON DETECTED` (code 1) when no person is
found — the photo is then left as-is. That is the normal case for most photos.

## How it works

1. **EXIF normalization** — `magick -auto-orient -strip` to a lossless PNG
   first. cv2/YOLO ignore EXIF orientation while iopaint/magick apply it;
   without this, masks land in the wrong place on rotated photos.
2. **Detection** — YOLO11-seg (conf 0.15) person masks; escalates to conf
   0.05 for faint reflections, then falls back to YOLO-World
   (`yolov8s-worldv2`, open-vocabulary) for small/low-contrast mirror
   reflections YOLO11-seg misses.
3. **Mask** — dilated ~31 px (ellipse) to cover edges and reflection halos.
4. **Inpainting** — LaMa via `iopaint` (CPU).
5. **Output** — JPEG quality 85, metadata stripped.

## Verification

After removal, verify before committing:

- **Detectors** (objective): run YOLO11-seg + YOLO-World (conf 0.10) on the
  output — no person may be detected.
- **Pixel diff**: only the person region may differ from the source.
- **VLM comparison** (minicpm-v, original vs cleaned side by side): no person
  visible, no artifacts. Standalone YES/NO questions are unreliable on
  bathroom mirrors (false positives) — always compare pairs.

## Known pitfalls

- minicpm-v alone is not a reliable person detector (hallucinates people in
  bathroom mirrors). Use it for triage only; YOLO detectors are the gate.
- YOLO11-seg misses small/low-contrast reflections — the YOLO-World fallback
  and the conf escalation exist for that reason.
- Never inpaint on a birefnet/rembg mask alone: it segments large non-person
  regions (mirrors, fixtures) and misses the actual person.
