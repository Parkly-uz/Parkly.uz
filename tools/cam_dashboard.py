#!/usr/bin/env python3
"""
Parkly.uz — Unified OpenCV Live Camera & ANPR Dashboard.

Displays both entry and exit ESP32-CAM MJPEG streams, connection status,
FPS, latest detected plate numbers, detection history, and hub status
in a single window.

Usage:
  python tools/cam_dashboard.py
  python tools/cam_dashboard.py --entry http://192.168.4.20 --exit http://192.168.4.21 --hub http://192.168.4.1
"""
import argparse
import os
import sys
import threading
import time
from collections import deque
from datetime import datetime

import cv2
import numpy as np
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cam_plate_test import read_plates  # noqa: E402

SAVE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "captures")
PANEL_W, PANEL_H = 640, 480
GAP = 16
HEADER_H = 48
FOOTER_H = 210
WIN_NAME = "Parkly.uz - Live Camera & ANPR Dashboard"

# Colors (BGR)
BG_DARK = (24, 24, 28)
BG_CARD = (36, 38, 44)
BG_HEADER = (18, 20, 24)
BORDER = (65, 70, 80)
TEXT_MAIN = (240, 242, 245)
TEXT_MUTED = (165, 172, 184)
GREEN = (90, 200, 90)
RED = (75, 80, 230)
AMBER = (60, 185, 245)
ACCENT = (220, 150, 50)


class StreamNode:
    """Manages one ESP32-CAM MJPEG stream and background OCR."""

    def __init__(self, label, base_url, on_plate):
        self.label = label
        self.base_url = base_url.rstrip("/")
        self.stream_url = f"{self.base_url}:81/stream"
        self.on_plate = on_plate

        self._lock = threading.Lock()
        self.frame = None
        self.fps = 0.0
        self.status = "connecting..."
        self.online = False
        self.busy = False
        self.stop = False

        self.last_plate = ""
        self.last_info = ""
        self.last_plate_ts = 0.0

        threading.Thread(target=self._grab_loop, daemon=True).start()

    def _grab_loop(self):
        while not self.stop:
            cap = cv2.VideoCapture(self.stream_url)
            if not cap.isOpened():
                self.online = False
                self.status = "offline"
                time.sleep(2.0)
                continue

            self.online = True
            self.status = "live"
            frames = 0
            t0 = time.perf_counter()

            while not self.stop:
                ok, frm = cap.read()
                if not ok:
                    self.online = False
                    self.status = "reconnecting..."
                    break
                frames += 1
                dt = time.perf_counter() - t0
                if dt >= 1.0:
                    self.fps = frames / dt
                    frames = 0
                    t0 = time.perf_counter()
                with self._lock:
                    self.frame = frm

            cap.release()
            time.sleep(1.0)

    def snapshot(self):
        with self._lock:
            return None if self.frame is None else self.frame.copy()

    def scan_async(self):
        if self.busy:
            return
        img = self.snapshot()
        if img is None:
            return
        self.busy = True

        def _work():
            try:
                res = read_plates(img)
                if res:
                    plate, kind, conf, _ = res[0]
                    self.last_plate = plate
                    self.last_info = f"{kind} | {conf * 100:.0f}%"
                    self.last_plate_ts = time.time()
                    self.on_plate(self.label, plate, kind, conf)
            except Exception as exc:
                print(f"[{self.label}] OCR error: {exc}")
            finally:
                self.busy = False

        threading.Thread(target=_work, daemon=True).start()


def probe_hub(hub_url, state_dict, stop_flag):
    """Periodically checks ESP8266 hub reachability."""
    url = hub_url.rstrip("/") + "/"
    while not stop_flag["stop"]:
        try:
            r = requests.get(url, timeout=1.5, proxies={"http": None, "https": None})
            state_dict["hub_ok"] = r.status_code == 200
        except Exception:
            state_dict["hub_ok"] = False
        time.sleep(3.0)


def render_camera_panel(cam):
    """Render one 640x480 camera panel with HUD overlays."""
    img = cam.snapshot()
    if img is None:
        panel = np.full((PANEL_H, PANEL_W, 3), BG_CARD, dtype=np.uint8)
        msg = f"{cam.label.upper()}: {cam.status}"
        cv2.putText(panel, msg, (30, PANEL_H // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.8, TEXT_MUTED, 2, cv2.LINE_AA)
        cv2.putText(panel, cam.stream_url, (30, PANEL_H // 2 + 34), cv2.FONT_HERSHEY_SIMPLEX, 0.55, TEXT_MUTED, 1, cv2.LINE_AA)
    else:
        panel = cv2.resize(img, (PANEL_W, PANEL_H), interpolation=cv2.INTER_LINEAR)

    # Top bar overlay
    overlay = panel.copy()
    cv2.rectangle(overlay, (0, 0), (PANEL_W, 38), (15, 15, 18), -1)
    cv2.addWeighted(overlay, 0.72, panel, 0.28, 0, panel)

    dot_color = GREEN if cam.online else (AMBER if "reconnect" in cam.status else RED)
    cv2.circle(panel, (18, 19), 6, dot_color, -1)

    res_txt = ""
    raw = cam.snapshot()
    if raw is not None:
        res_txt = f"{raw.shape[1]}x{raw.shape[0]}  {cam.fps:.1f} FPS"

    title = f"{cam.label.upper()}  [{cam.status.upper()}]"
    cv2.putText(panel, title, (34, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, TEXT_MAIN, 1, cv2.LINE_AA)

    right_txt = ("[OCR...]" if cam.busy else res_txt)
    if right_txt:
        (tw, _), _ = cv2.getTextSize(right_txt, cv2.FONT_HERSHEY_SIMPLEX, 0.52, 1)
        cv2.putText(panel, right_txt, (PANEL_W - tw - 12, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.52, TEXT_MUTED, 1, cv2.LINE_AA)

    # Bottom plate banner
    if cam.last_plate:
        age = int(time.time() - cam.last_plate_ts)
        fresh = age < 15
        bar_col = (25, 115, 45) if fresh else (45, 48, 56)
        cv2.rectangle(panel, (0, PANEL_H - 54), (PANEL_W, PANEL_H), bar_col, -1)
        cv2.putText(panel, cam.last_plate, (14, PANEL_H - 16), cv2.FONT_HERSHEY_SIMPLEX, 1.05, (255, 255, 255), 2, cv2.LINE_AA)
        meta = f"{cam.last_info}  ({age}s oldin)"
        (mw, _), _ = cv2.getTextSize(meta, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 1)
        cv2.putText(panel, meta, (PANEL_W - mw - 14, PANEL_H - 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (230, 235, 240), 1, cv2.LINE_AA)

    cv2.rectangle(panel, (0, 0), (PANEL_W - 1, PANEL_H - 1), BORDER, 1)
    return panel


def render_dashboard(cams, history, auto_ocr, interval, hub_ok, status_msg):
    """Compose the full unified dashboard canvas."""
    total_w = GAP * 3 + PANEL_W * 2
    total_h = HEADER_H + GAP + PANEL_H + GAP + FOOTER_H + GAP
    canvas = np.full((total_h, total_w, 3), BG_DARK, dtype=np.uint8)

    # Header
    cv2.rectangle(canvas, (0, 0), (total_w, HEADER_H), BG_HEADER, -1)
    cv2.putText(canvas, "PARKLY.UZ  |  LIVE KAMERA VA ANPR MONITORING", (GAP, 31),
                cv2.FONT_HERSHEY_SIMPLEX, 0.72, TEXT_MAIN, 2, cv2.LINE_AA)

    hub_txt = "HUB: ONLINE (192.168.4.1)" if hub_ok else "HUB: OFFLINE"
    hub_col = GREEN if hub_ok else RED
    ocr_txt = f"AUTO OCR: {'ON' if auto_ocr else 'OFF'} ({interval:.0f}s)"
    ocr_col = GREEN if auto_ocr else AMBER
    clock_txt = datetime.now().strftime("%H:%M:%S")

    cv2.putText(canvas, hub_txt, (total_w - 560, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.55, hub_col, 1, cv2.LINE_AA)
    cv2.putText(canvas, ocr_txt, (total_w - 300, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.55, ocr_col, 1, cv2.LINE_AA)
    cv2.putText(canvas, clock_txt, (total_w - 105, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, TEXT_MAIN, 1, cv2.LINE_AA)

    # Camera panels
    y_cam = HEADER_H + GAP
    for idx, cam in enumerate(cams):
        x_cam = GAP + idx * (PANEL_W + GAP)
        canvas[y_cam:y_cam + PANEL_H, x_cam:x_cam + PANEL_W] = render_camera_panel(cam)

    # Footer / History Card
    y_foot = y_cam + PANEL_H + GAP
    card_w = total_w - 2 * GAP
    cv2.rectangle(canvas, (GAP, y_foot), (GAP + card_w, y_foot + FOOTER_H), BG_CARD, -1)
    cv2.rectangle(canvas, (GAP, y_foot), (GAP + card_w, y_foot + FOOTER_H), BORDER, 1)

    cv2.putText(canvas, "ANIQLANGAN DAVLAT RAQAMLARI TARIXI", (GAP + 14, y_foot + 26),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, ACCENT, 1, cv2.LINE_AA)

    if status_msg:
        (sw, _), _ = cv2.getTextSize(status_msg, cv2.FONT_HERSHEY_SIMPLEX, 0.52, 1)
        cv2.putText(canvas, status_msg, (GAP + card_w - sw - 14, y_foot + 26),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.52, GREEN, 1, cv2.LINE_AA)

    if not history:
        cv2.putText(canvas, "Hali raqam aniqlanmadi. Kameraga raqam ko'rsating yoki [SPACE] bosing.",
                    (GAP + 14, y_foot + 64), cv2.FONT_HERSHEY_SIMPLEX, 0.55, TEXT_MUTED, 1, cv2.LINE_AA)
    else:
        for i, item in enumerate(list(history)[:6]):
            row_y = y_foot + 54 + i * 22
            col = 0 if i < 6 else 1
            x_off = GAP + 14 + col * (card_w // 2)
            line = f"[{item['time']}]  {item['cam']:<5}  |  {item['plate']:<10}  |  {item['kind']} ({item['conf']*100:.0f}%)"
            cv2.putText(canvas, line, (x_off, row_y), cv2.FONT_HERSHEY_SIMPLEX, 0.52, TEXT_MAIN, 1, cv2.LINE_AA)

    # Controls bar at bottom of footer
    controls = "[SPACE] Raqamni hozir o'qish    [A] Avto-OCR yoqish/o'chirish    [S] Kadrni saqlash    [C] Tarixni tozalash    [Q/ESC] Chiqish"
    cv2.line(canvas, (GAP + 12, y_foot + FOOTER_H - 32), (GAP + card_w - 12, y_foot + FOOTER_H - 32), BORDER, 1)
    cv2.putText(canvas, controls, (GAP + 14, y_foot + FOOTER_H - 11),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, TEXT_MUTED, 1, cv2.LINE_AA)

    return canvas


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--entry", default="http://192.168.4.20")
    ap.add_argument("--exit", dest="exit_", default="http://192.168.4.21")
    ap.add_argument("--hub", default="http://192.168.4.1")
    ap.add_argument("--interval", type=float, default=3.0, help="Auto OCR interval in seconds")
    args = ap.parse_args()

    history = deque(maxlen=20)
    hist_lock = threading.Lock()
    status_state = {"msg": "", "ts": 0.0}

    def on_plate(cam_label, plate, kind, conf):
        with hist_lock:
            history.appendleft({
                "time": datetime.now().strftime("%H:%M:%S"),
                "cam": cam_label.upper(),
                "plate": plate,
                "kind": kind,
                "conf": conf,
            })
        print(f"[{cam_label.upper()}] {plate} ({kind}, {conf:.2f})")

    cams = [
        StreamNode("entry", args.entry, on_plate),
        StreamNode("exit", args.exit_, on_plate),
    ]

    hub_state = {"hub_ok": False}
    stop_flag = {"stop": False}
    threading.Thread(target=probe_hub, args=(args.hub, hub_state, stop_flag), daemon=True).start()

    cv2.namedWindow(WIN_NAME, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WIN_NAME, 1328, 770)

    auto_ocr = args.interval > 0
    last_auto = 0.0

    while True:
        now = time.time()
        if auto_ocr and args.interval > 0 and now - last_auto >= args.interval:
            last_auto = now
            for c in cams:
                c.scan_async()

        msg = status_state["msg"] if now - status_state["ts"] < 3.0 else ""
        with hist_lock:
            frame = render_dashboard(cams, history, auto_ocr, args.interval, hub_state["hub_ok"], msg)

        cv2.imshow(WIN_NAME, frame)
        k = cv2.waitKey(30) & 0xFF
        if k in (ord("q"), 27):
            break
        elif k == ord(" "):
            for c in cams:
                c.scan_async()
            status_state["msg"] = "Skanerlanmoqda..."
            status_state["ts"] = time.time()
        elif k == ord("a"):
            auto_ocr = not auto_ocr
            status_state["msg"] = f"Avto-OCR: {'ON' if auto_ocr else 'OFF'}"
            status_state["ts"] = time.time()
        elif k == ord("c"):
            with hist_lock:
                history.clear()
            status_state["msg"] = "Tarix tozalandi"
            status_state["ts"] = time.time()
        elif k == ord("s"):
            os.makedirs(SAVE_DIR, exist_ok=True)
            saved = 0
            for c in cams:
                snap = c.snapshot()
                if snap is not None:
                    p = os.path.join(SAVE_DIR, f"{c.label}_{datetime.now():%H%M%S}.jpg")
                    cv2.imwrite(p, snap)
                    saved += 1
            status_state["msg"] = f"{saved} ta kadr saqlandi"
            status_state["ts"] = time.time()

    stop_flag["stop"] = True
    for c in cams:
        c.stop = True
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
