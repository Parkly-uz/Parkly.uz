#!/usr/bin/env python3
"""
Parkly.uz — camera connection + plate reading test (no backend, no DB).

Join the hub hotspot (Parkly_IoT_Network) on this laptop, then:

  python tools/cam_plate_test.py                      # one shot, entry + exit cams
  python tools/cam_plate_test.py --watch 2            # repeat every 2 s
  python tools/cam_plate_test.py --entry http://192.168.4.20 --exit http://192.168.4.21
  python tools/cam_plate_test.py --file photo.jpg     # OCR a local image, no camera needed

Saves each frame to tools/captures/ so you can check framing and focus.
"""
import argparse
import itertools
import os
import sys
import time
from datetime import datetime

import cv2
import numpy as np
import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))
# Import the plate validator directly, avoiding the heavy app.vision package __init__.
import importlib.util
_spec = importlib.util.spec_from_file_location(
    "ocr_engine", os.path.join(ROOT, "backend", "app", "vision", "ocr_engine.py"))
_ocr_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_ocr_mod)
PlateRules = _ocr_mod.UzbekistanPlateOCR

SAVE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "captures")
_reader = None


def get_reader():
    global _reader
    if _reader is None:
        import easyocr
        print("Loading EasyOCR (first run downloads models)...")
        _reader = easyocr.Reader(["en"], gpu=False, verbose=False)
    return _reader


def fetch_frame(base_url, timeout=5.0):
    """GET {base}/capture -> BGR image, or (None, error message)."""
    url = base_url.rstrip("/") + "/capture"
    t0 = time.perf_counter()
    try:
        r = requests.get(url, timeout=timeout)
    except requests.RequestException as e:
        return None, f"cannot reach {url}: {e.__class__.__name__}"
    if r.status_code != 200:
        return None, f"{url} -> HTTP {r.status_code}"
    img = cv2.imdecode(np.frombuffer(r.content, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return None, "response was not a valid JPEG"
    ms = (time.perf_counter() - t0) * 1000
    return img, f"{img.shape[1]}x{img.shape[0]}, {len(r.content) // 1024} KB, {ms:.0f} ms"


def _variants(img):
    """Original + upscaled grayscale/CLAHE: cheap boosts for small plates."""
    yield "raw", img
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    g = cv2.resize(g, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    yield "gray2x", g
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
    yield "clahe2x", clahe.apply(g)


def read_plates(img):
    """Return list of (plate, type, ocr_confidence, variant) sorted best first."""
    reader = get_reader()
    found = {}
    for name, view in _variants(img):
        boxes = reader.readtext(view, allowlist="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", detail=1)
        # boxes: (corners, text, conf). Try each box, and runs of neighbours sorted left->right,
        # because "01 A 777 AA" is often split into several boxes.
        items = sorted(boxes, key=lambda b: (round(b[0][0][1] / 40), b[0][0][0]))
        for n in (1, 2, 3, 4):
            for i in range(len(items) - n + 1):
                run = items[i:i + n]
                text = "".join(b[1] for b in run)
                conf = min(b[2] for b in run)
                res = PlateRules.post_process_recognized_text(text)
                if res["is_valid"]:
                    key = res["plate_number"]
                    if key not in found or conf > found[key][2]:
                        found[key] = (key, res["type"], conf, name)
    return sorted(found.values(), key=lambda x: -x[2])


def run_one(label, img, info, save):
    print(f"\n[{label}] frame ok ({info})")
    if save:
        os.makedirs(SAVE_DIR, exist_ok=True)
        path = os.path.join(SAVE_DIR, f"{label}_{datetime.now():%H%M%S}.jpg")
        cv2.imwrite(path, img)
        print(f"[{label}] saved {path}")
    t0 = time.perf_counter()
    plates = read_plates(img)
    ms = (time.perf_counter() - t0) * 1000
    if not plates:
        print(f"[{label}] no valid plate found ({ms:.0f} ms)")
    for plate, kind, conf, how in plates[:3]:
        print(f"[{label}] PLATE {plate}  type={kind}  ocr_conf={conf:.2f}  via={how}  ({ms:.0f} ms)")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--entry", default="http://192.168.4.20", help="entry ESP32-CAM base URL")
    ap.add_argument("--exit", dest="exit_", default="http://192.168.4.21", help="exit ESP32-CAM base URL")
    ap.add_argument("--file", help="read plate from a local image instead of cameras")
    ap.add_argument("--watch", type=float, default=0, metavar="SEC", help="repeat every SEC seconds")
    ap.add_argument("--no-save", action="store_true")
    a = ap.parse_args()

    if a.file:
        img = cv2.imread(a.file)
        if img is None:
            sys.exit(f"cannot read {a.file}")
        run_one("file", img, f"{img.shape[1]}x{img.shape[0]}", save=False)
        return

    cams = [("entry", a.entry), ("exit", a.exit_)]
    for _ in itertools.count():
        for label, url in cams:
            img, info = fetch_frame(url)
            if img is None:
                print(f"\n[{label}] FAIL: {info}")
            else:
                run_one(label, img, info, save=not a.no_save)
        if not a.watch:
            break
        time.sleep(a.watch)


if __name__ == "__main__":
    main()
