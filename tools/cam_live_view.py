#!/usr/bin/env python3
"""
Parkly.uz — live OpenCV viewer for the entry and exit ESP32-CAMs, with plate overlay.

Join the hub hotspot first, then:
  python tools/cam_live_view.py
  python tools/cam_live_view.py --entry http://192.168.4.20 --exit http://192.168.4.21

Keys (click a video window first):  SPACE = read plate now   S = save frame   Q / ESC = quit
Plates are also read automatically every --interval seconds, in a background thread so
the video never freezes.
"""
import argparse
import os
import sys
import threading
import time
from datetime import datetime

import cv2

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cam_plate_test import read_plates  # noqa: E402  (reuses OCR + Uzbek plate rules)

SAVE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "captures")


class CamViewer:
    def __init__(self, label, base_url):
        self.label = label
        self.url = base_url.rstrip("/") + ":81/stream"
        self.frame = None            # latest BGR frame
        self.lock = threading.Lock()
        self.plate = ""              # last valid plate text
        self.plate_info = ""
        self.plate_ts = 0.0
        self.status = "connecting..."
        self.busy = False
        self.stop = False
        threading.Thread(target=self._grab_loop, daemon=True).start()

    def _grab_loop(self):
        """Keep reading the MJPEG stream; reconnect if it drops."""
        while not self.stop:
            cap = cv2.VideoCapture(self.url)
            if not cap.isOpened():
                self.status = f"cannot open {self.url}"
                time.sleep(2)
                continue
            self.status = "live"
            while not self.stop:
                ok, f = cap.read()
                if not ok:
                    self.status = "stream lost, reconnecting..."
                    break
                with self.lock:
                    self.frame = f
            cap.release()
            time.sleep(1)

    def snapshot(self):
        with self.lock:
            return None if self.frame is None else self.frame.copy()

    def read_plate_async(self):
        if self.busy:
            return
        img = self.snapshot()
        if img is None:
            return
        self.busy = True

        def work():
            try:
                res = read_plates(img)
                if res:
                    plate, kind, conf, _ = res[0]
                    self.plate, self.plate_info = plate, f"{kind} {conf:.2f}"
                    self.plate_ts = time.time()
                    print(f"[{self.label}] PLATE {plate} ({kind}, conf {conf:.2f})")
            finally:
                self.busy = False

        threading.Thread(target=work, daemon=True).start()

    def draw(self):
        img = self.snapshot()
        if img is None:
            import numpy as np
            img = np.zeros((480, 640, 3), np.uint8)
        h, w = img.shape[:2]
        cv2.rectangle(img, (0, 0), (w, 32), (0, 0, 0), -1)
        cv2.putText(img, f"{self.label.upper()}  {self.status}" + ("  [reading...]" if self.busy else ""),
                    (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
        if self.plate and time.time() - self.plate_ts < 10:     # show result for 10 s
            cv2.rectangle(img, (0, h - 50), (w, h), (0, 120, 0), -1)
            cv2.putText(img, f"{self.plate}   {self.plate_info}", (10, h - 15),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2, cv2.LINE_AA)
        return img


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--entry", default="http://192.168.4.20")
    ap.add_argument("--exit", dest="exit_", default="http://192.168.4.21")
    ap.add_argument("--interval", type=float, default=3.0, help="auto plate read period, seconds (0 = manual)")
    a = ap.parse_args()

    cams = [CamViewer("entry", a.entry), CamViewer("exit", a.exit_)]
    last_auto = 0.0
    print("Viewer running. SPACE=read plate  S=save  Q=quit")
    while True:
        for c in cams:
            cv2.imshow(c.label, c.draw())
        now = time.time()
        if a.interval and now - last_auto >= a.interval:
            last_auto = now
            for c in cams:
                c.read_plate_async()
        k = cv2.waitKey(30) & 0xFF
        if k in (ord("q"), 27):
            break
        if k == ord(" "):
            for c in cams:
                c.read_plate_async()
        if k == ord("s"):
            os.makedirs(SAVE_DIR, exist_ok=True)
            for c in cams:
                f = c.snapshot()
                if f is not None:
                    p = os.path.join(SAVE_DIR, f"{c.label}_{datetime.now():%H%M%S}.jpg")
                    cv2.imwrite(p, f)
                    print("saved", p)
    for c in cams:
        c.stop = True
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
