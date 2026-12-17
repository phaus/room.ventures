#!/usr/bin/env python3
"""Triage scan: flag review photos that likely contain people (minicpm-v).

Usage: scan_people.py [output.tsv]

Scans every image under static/images/reviews/ with the local Ollama
minicpm-v model and writes "<path>\\tYES|NO|ERROR" lines to the output TSV
(default: person-scan-results.tsv in the current directory). Resumable:
paths already in the output file are skipped.

This is a fast triage step only — minicpm-v produces false positives on
bathroom mirrors. Treat YES hits as candidates and confirm with
remove_people.py (YOLO detectors), which is the authoritative gate.

Requires: Ollama running locally with minicpm-v pulled.
"""
import base64
import json
import sys
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "static" / "images" / "reviews"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("person-scan-results.tsv")
PROMPT = ("Person detection: does this photo show one or more people? "
          "Include faces, bodies, silhouettes, and reflections in mirrors or windows. "
          "Answer with only YES or NO.")

lock = threading.Lock()
done = {"n": 0}


def already_done():
    if not OUT.exists():
        return set()
    paths = set()
    for line in OUT.read_text().splitlines():
        if "\t" in line:
            paths.add(line.split("\t", 1)[0])
    return paths


def scan(path: str):
    try:
        img = base64.b64encode(Path(path).read_bytes()).decode()
        body = json.dumps({
            "model": "minicpm-v", "prompt": PROMPT, "images": [img],
            "stream": False, "options": {"num_predict": 8, "temperature": 0},
        }).encode()
        req = urllib.request.Request("http://localhost:11434/api/generate",
                                     data=body, headers={"Content-Type": "application/json"})
        r = json.load(urllib.request.urlopen(req, timeout=300))
        ans = r["response"].strip().upper()
        verdict = "YES" if "YES" in ans else ("NO" if "NO" in ans else f"UNCLEAR:{ans[:40]}")
    except Exception as e:
        verdict = f"ERROR:{type(e).__name__}"
    with lock:
        with OUT.open("a") as f:
            f.write(f"{path}\t{verdict}\n")
        done["n"] += 1
        if done["n"] % 10 == 0:
            print(f"progress: {done['n']}", flush=True)


def main():
    files = sorted(str(p) for p in ROOT.rglob("*")
                   if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") and p.is_file())
    skip = already_done()
    todo = [f for f in files if f not in skip]
    print(f"total={len(files)} todo={len(todo)}", flush=True)
    with ThreadPoolExecutor(max_workers=3) as ex:
        list(ex.map(scan, todo))
    print(f"DONE {len(todo)} scanned", flush=True)


if __name__ == "__main__":
    main()
