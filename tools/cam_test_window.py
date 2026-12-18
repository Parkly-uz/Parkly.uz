#!/usr/bin/env python3
"""
Parkly.uz — OpenCV Auto-Gate, OLED Plate Display & Capture Window.

1. Watches Entry (192.168.4.20) & Exit (192.168.4.21) ESP32-CAM feeds.
2. When a car arrives, recognizes the license plate via OCR.
3. Shows the plate on the ESP8266 OLED screen (/api/oled) and opens the barrier (/open).
4. Keeps the barrier OPEN while the plate remains visible on screen; once the car
   leaves the screen, stops keep-alive so the barrier closes automatically.
"""
import os
import sys
import threading
import time
from datetime import datetime

import cv2
import numpy as np
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cam_plate_test import read_plates  # noqa: E402

SAVE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "captures")
WIN_NAME = "Parkly.uz - Camera Test & Capture"
HUB_URL = "http://192.168.4.1"
BACKEND_URL = "http://127.0.0.1:8000"

CAM_W, CAM_H = 640, 480
GAP = 16
TOP_H = 44
BTN_ROW_H = 52
RESULT_H = 160

# Colors (BGR)
BG = (24, 25, 30)
CARD = (36, 38, 46)
BORDER = (70, 75, 88)
TEXT = (240, 242, 245)
MUTED = (165, 172, 185)
GREEN = (85, 195, 85)
RED = (75, 80, 225)
BLUE = (210, 130, 45)
BLUE_HOVER = (235, 155, 65)
DARK_BTN = (58, 62, 74)
DARK_BTN_HOVER = (80, 86, 102)


class CameraStream:
    """Background reader: tries :81/stream MJPEG, falls back to /capture polling."""

    def __init__(self, name, base_url):
        self.name = name
        self.base_url = base_url.rstrip("/")
        self.stream_url = f"{self.base_url}:81/stream"
        self.capture_url = f"{self.base_url}/capture"
        self._lock = threading.Lock()
        self.frame = None
        self.online = False
        self.status = "connecting..."
        self.stop = False
        threading.Thread(target=self._loop, daemon=True).start()

    def _set_frame(self, jpg_bytes):
        arr = np.frombuffer(jpg_bytes, dtype=np.uint8)
        frm = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if frm is not None:
            with self._lock:
                self.frame = frm
            return True
        return False

    def _read_mjpeg(self, session):
        r = session.get(self.stream_url, stream=True, timeout=2.5)
        if r.status_code != 200:
            r.close()
            return
        self.online = True
        self.status = "live (stream)"
        buf = bytearray()
        try:
            for chunk in r.iter_content(chunk_size=4096):
                if self.stop:
                    break
                buf.extend(chunk)
                while True:
                    start = buf.find(b"\xff\xd8")
                    if start == -1:
                        if len(buf) > 65536:
                            buf.clear()
                        break
                    end = buf.find(b"\xff\xd9", start + 2)
                    if end == -1:
                        if start > 0:
                            del buf[:start]
                        break
                    jpg = bytes(buf[start:end + 2])
                    del buf[:end + 2]
                    self._set_frame(jpg)
        finally:
            r.close()

    def _read_capture_loop(self, session):
        misses = 0
        t_start = time.time()
        # Stay in tight keep-alive /capture loop for 60s before re-checking :81/stream
        while not self.stop and misses < 8 and (time.time() - t_start < 60.0):
            try:
                r = session.get(self.capture_url, timeout=1.5)
                if r.status_code == 200 and self._set_frame(r.content):
                    self.online = True
                    self.status = "live (fast)"
                    misses = 0
                else:
                    misses += 1
            except Exception:
                misses += 1
                time.sleep(0.15)

    def _loop(self):
        session = requests.Session()
        session.proxies = {"http": None, "https": None}
        skip_stream_until = 0.0
        while not self.stop:
            if time.time() >= skip_stream_until:
                try:
                    self._read_mjpeg(session)
                except Exception:
                    skip_stream_until = time.time() + 60.0
            if self.stop:
                break
            self._read_capture_loop(session)
            if not self.stop:
                self.online = False
                self.status = "reconnecting..."
                time.sleep(0.5)

    def snapshot(self, mirror=True):
        with self._lock:
            if self.frame is None:
                return None
            frm = self.frame.copy()
            return cv2.flip(frm, 1) if mirror else frm


class Button:
    """Simple clickable button for OpenCV window."""

    def __init__(self, key, label, rect, primary=True):
        self.key = key
        self.label = label
        self.rect = rect
        self.primary = primary

    def contains(self, x, y):
        x1, y1, x2, y2 = self.rect
        return x1 <= x <= x2 and y1 <= y <= y2

    def draw(self, canvas, hovered=False):
        x1, y1, x2, y2 = self.rect
        if self.primary:
            bg = BLUE_HOVER if hovered else BLUE
        else:
            bg = DARK_BTN_HOVER if hovered else DARK_BTN
        cv2.rectangle(canvas, (x1, y1), (x2, y2), bg, -1)
        cv2.rectangle(canvas, (x1, y1), (x2, y2), (200, 210, 225) if hovered else BORDER, 1)
        (tw, th), _ = cv2.getTextSize(self.label, cv2.FONT_HERSHEY_SIMPLEX, 0.54, 2)
        tx = x1 + (x2 - x1 - tw) // 2
        ty = y1 + (y2 - y1 + th) // 2
        cv2.putText(canvas, self.label, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.54, (255, 255, 255), 2, cv2.LINE_AA)


class MotionDetector:
    """Detects scene change (car arrival)."""

    def __init__(self, threshold_pct=3.5):
        self.threshold_pct = threshold_pct
        self.bg = None
        self.frames = 0
        self.motion_pct = 0.0

    def update(self, frm):
        if frm is None:
            return 0.0
        small = cv2.resize(frm, (160, 120))
        gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (9, 9), 0).astype(np.float32)
        if self.bg is None:
            self.bg = gray
            return 0.0
        diff = cv2.absdiff(gray, self.bg)
        changed = np.count_nonzero(diff > 25.0)
        self.motion_pct = (changed / diff.size) * 100.0
        cv2.accumulateWeighted(gray, self.bg, 0.03)
        self.frames += 1
        return self.motion_pct


def http_post(url):
    try:
        requests.post(url, timeout=1.8, proxies={"http": None, "https": None})
    except Exception:
        pass


def ask_backend_gate(gate_role, plate):
    """Calls FastAPI backend /api/v1/gate/{entry|exit}. Returns (allow, info_msg)."""
    endpoint = f"{BACKEND_URL}/api/v1/gate/{gate_role}"
    try:
        r = requests.post(
            endpoint,
            json={"plate_number": plate},
            timeout=2.0,
            proxies={"http": None, "https": None},
        )
        if r.status_code == 200:
            data = r.json()
            allow = bool(data.get("allow", False))
            slot = data.get("assigned_slot") or data.get("slot_freed")
            free_n = data.get("free_slots")
            msg = data.get("message", "")
            extra = []
            if slot:
                extra.append(f"Joy: {slot}")
            if free_n is not None:
                extra.append(f"Bo'sh: {free_n}")
            return allow, (" | ".join(extra) if extra else msg), msg
        return False, f"Backend HTTP {r.status_code}", f"Backend HTTP {r.status_code}"
    except Exception:
        return True, "Backend oflayn (lokal rejim)", "Backend oflayn"


def open_gate_and_oled(cam, plate):
    gate_role = cam.name.lower()
    threading.Thread(target=http_post, args=(f"{HUB_URL}/api/oled?gate={gate_role}&plate={plate}",), daemon=True).start()
    threading.Thread(target=http_post, args=(f"{cam.base_url}/open",), daemon=True).start()
    if gate_role == "exit":
        threading.Thread(target=http_post, args=(f"{HUB_URL}/open?gate=exit",), daemon=True).start()


def keepalive_gate(cam, plate):
    gate_role = cam.name.lower()
    threading.Thread(target=http_post, args=(f"{cam.base_url}/open",), daemon=True).start()
    if gate_role == "exit":
        threading.Thread(target=http_post, args=(f"{HUB_URL}/open?gate=exit",), daemon=True).start()


def clear_oled():
    threading.Thread(target=http_post, args=(f"{HUB_URL}/api/oled?clear=1",), daemon=True).start()


class GateSession:
    """Tracks plate presence & holds barrier open until the plate leaves the screen."""

    def __init__(self, cam):
        self.cam = cam
        self.gate_open = False
        self.active_plate = ""
        self.last_seen_ts = 0.0
        self.last_keepalive_ts = 0.0
        self.last_oled_ts = 0.0
        self.last_scan_ts = 0.0
        self.scanning = False


def main():
    entry_cam = CameraStream("ENTRY", "http://192.168.4.20")
    exit_cam = CameraStream("EXIT", "http://192.168.4.21")
    cams = [entry_cam, exit_cam]
    detectors = [MotionDetector(threshold_pct=3.5) for _ in cams]
    sessions = [GateSession(c) for c in cams]

    total_w = GAP * 3 + CAM_W * 2
    total_h = TOP_H + GAP + CAM_H + GAP + BTN_ROW_H + GAP + RESULT_H + GAP

    y_cam = TOP_H + GAP
    y_btn = y_cam + CAM_H + GAP
    y_res = y_btn + BTN_ROW_H + GAP

    buttons = [
        Button("cap_entry", "CAPTURE ENTRY", (GAP, y_btn, GAP + 200, y_btn + 44), primary=True),
        Button("cap_exit", "CAPTURE EXIT", (GAP * 2 + CAM_W, y_btn, GAP * 2 + CAM_W + 200, y_btn + 44), primary=True),
        Button("auto", "AUTO: ON (A)", (total_w - 780 - GAP, y_btn, total_w - 610 - GAP, y_btn + 44), primary=False),
        Button("mirror", "MIRROR: ON (M)", (total_w - 596 - GAP, y_btn, total_w - 416 - GAP, y_btn + 44), primary=False),
        Button("cap_all", "CAPTURE BOTH (SPACE)", (total_w - 402 - GAP, y_btn, total_w - 146 - GAP, y_btn + 44), primary=False),
        Button("quit", "QUIT (Q)", (total_w - 132 - GAP, y_btn, total_w - GAP, y_btn + 44), primary=False),
    ]

    state = {
        "hover": None,
        "busy": False,
        "auto": True,
        "mirror": True,
        "last_plate": "Avto-shlagbaum tayyor",
        "last_detail": "Raqam aniqlansa shlagbaum ochiladi va OLED ekranda ko'rinadi.",
        "last_file": "",
        "thumb": None,
        "should_quit": False,
    }
    lock = threading.Lock()

    def handle_ocr_result(sess, img, res, source):
        now = time.time()
        if res:
            plate, kind, conf, _ = res[0]
            is_new = not sess.gate_open
            sess.last_seen_ts = now

            if is_new:
                allow, extra, full_msg = ask_backend_gate(sess.cam.name.lower(), plate)
                os.makedirs(SAVE_DIR, exist_ok=True)
                fname = f"{sess.cam.name.lower()}_{plate}_{datetime.now():%H%M%S}.jpg"
                fpath = os.path.join(SAVE_DIR, fname)
                cv2.imwrite(fpath, img)

                if allow:
                    sess.gate_open = True
                    sess.active_plate = plate
                    sess.last_keepalive_ts = now
                    sess.last_oled_ts = now
                    open_gate_and_oled(sess.cam, plate)
                    detail = f"[{source}] OCHILDI | {extra} | {kind} ({conf*100:.0f}%)"
                    print(f"[{sess.cam.name}] OCHILDI: {plate} ({extra})")
                else:
                    detail = f"[{source}] RAD ETILDI: {full_msg}"
                    print(f"[{sess.cam.name}] RAD ETILDI: {plate} -> {full_msg}")

                with lock:
                    state["thumb"] = cv2.resize(img, (190, 130))
                    state["last_plate"] = f"{plate}  ({sess.cam.name})"
                    state["last_detail"] = detail
                    state["last_file"] = f"Saqlandi: {fname}"
            return True
        return False

    ocr_lock = threading.Lock()

    def scan_session_async(sess, img, source="AUTO"):
        if sess.scanning:
            return
        sess.scanning = True
        sess.last_scan_ts = time.time()

        def _work():
            try:
                with ocr_lock:
                    res = read_plates(img)
                found = handle_ocr_result(sess, img, res, source)
                if not found and source == "MANUAL":
                    os.makedirs(SAVE_DIR, exist_ok=True)
                    fname = f"{sess.cam.name.lower()}_{datetime.now():%Y%m%d_%H%M%S}.jpg"
                    cv2.imwrite(os.path.join(SAVE_DIR, fname), img)
                    with lock:
                        state["thumb"] = cv2.resize(img, (190, 130))
                        state["last_plate"] = "Raqam topilmadi"
                        state["last_detail"] = f"{sess.cam.name} kadri saqlandi, lekin raqam o'qilmadi."
                        state["last_file"] = f"Saqlandi: {fname}"
            except Exception as exc:
                print(f"[{sess.cam.name}] OCR error: {exc}")
            finally:
                sess.scanning = False

        threading.Thread(target=_work, daemon=True).start()

    def trigger_manual(targets):
        for cam in targets:
            idx = 0 if cam is entry_cam else 1
            img = cam.snapshot(mirror=state["mirror"])
            if img is not None:
                scan_session_async(sessions[idx], img, source="MANUAL")

    def on_mouse(event, x, y, flags, param):
        if event == cv2.EVENT_MOUSEMOVE:
            hovered = None
            for b in buttons:
                if b.contains(x, y):
                    hovered = b.key
                    break
            state["hover"] = hovered
        elif event == cv2.EVENT_LBUTTONDOWN:
            for b in buttons:
                if b.contains(x, y):
                    if b.key == "cap_entry":
                        trigger_manual([entry_cam])
                    elif b.key == "cap_exit":
                        trigger_manual([exit_cam])
                    elif b.key == "auto":
                        state["auto"] = not state["auto"]
                        b.label = f"AUTO: {'ON' if state['auto'] else 'OFF'} (A)"
                    elif b.key == "mirror":
                        state["mirror"] = not state["mirror"]
                        b.label = f"MIRROR: {'ON' if state['mirror'] else 'OFF'} (M)"
                    elif b.key == "cap_all":
                        trigger_manual([entry_cam, exit_cam])
                    elif b.key == "quit":
                        state["should_quit"] = True
                    break

    def publish_to_admin():
        pub_sess = requests.Session()
        pub_sess.proxies = {"http": None, "https": None}
        while not state["should_quit"]:
            for idx, cam in enumerate(cams):
                frm = cam.snapshot(mirror=state["mirror"])
                if frm is None:
                    continue
                ok, enc = cv2.imencode(".jpg", frm, [cv2.IMWRITE_JPEG_QUALITY, 72])
                if not ok:
                    continue
                sess = sessions[idx]
                url = (
                    f"{BACKEND_URL}/api/v1/cameras/{cam.name.lower()}/frame"
                    f"?plate={sess.active_plate}&gate_open={'true' if sess.gate_open else 'false'}"
                    f"&status={cam.status}"
                )
                try:
                    pub_sess.post(url, data=enc.tobytes(), headers={"Content-Type": "image/jpeg"}, timeout=0.8)
                except Exception:
                    pass
            time.sleep(0.12)

    threading.Thread(target=publish_to_admin, daemon=True).start()

    cv2.namedWindow(WIN_NAME, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(WIN_NAME, total_w, total_h)
    cv2.setMouseCallback(WIN_NAME, on_mouse)

    while not state["should_quit"]:
        now = time.time()
        canvas = np.full((total_h, total_w, 3), BG, dtype=np.uint8)

        # Header
        cv2.rectangle(canvas, (0, 0), (total_w, TOP_H), (18, 19, 24), -1)
        cv2.putText(canvas, "PARKLY.UZ  -  AVTO SHLAGBAUM VA OLED MONITORING", (GAP, 29),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, TEXT, 2, cv2.LINE_AA)
        cv2.putText(canvas, datetime.now().strftime("%H:%M:%S"), (total_w - 110, 29),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.62, MUTED, 1, cv2.LINE_AA)

        # Camera feeds & auto-gate state machine
        for idx, cam in enumerate(cams):
            sess = sessions[idx]
            x_cam = GAP + idx * (CAM_W + GAP)
            frm = cam.snapshot(mirror=state["mirror"])
            motion_pct = 0.0

            if frm is None:
                panel = np.full((CAM_H, CAM_W, 3), CARD, dtype=np.uint8)
                cv2.putText(panel, f"{cam.name}: {cam.status}", (30, CAM_H // 2),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, MUTED, 2, cv2.LINE_AA)
            else:
                motion_pct = detectors[idx].update(frm)
                if state["auto"] and detectors[idx].frames > 15:
                    if not sess.gate_open:
                        # Scan when car enters (motion >= 2.0%) or slow 4s idle fallback
                        if (motion_pct >= 2.0 and now - sess.last_scan_ts >= 1.2) or (now - sess.last_scan_ts >= 4.0):
                            scan_session_async(sess, frm, source="AUTO")
                    else:
                        # Gate is open: keep checking if plate is still on screen
                        if now - sess.last_scan_ts >= 1.4:
                            scan_session_async(sess, frm, source="HOLD")

                        # Keep barrier UP while plate was seen within last 3.0s
                        if now - sess.last_seen_ts < 3.0:
                            if now - sess.last_keepalive_ts >= 2.4:
                                sess.last_keepalive_ts = now
                                keepalive_gate(cam, sess.active_plate)
                            if now - sess.last_oled_ts >= 8.0:
                                sess.last_oled_ts = now
                                http_post_url = f"{HUB_URL}/api/oled?gate={cam.name.lower()}&plate={sess.active_plate}"
                                threading.Thread(target=http_post, args=(http_post_url,), daemon=True).start()
                        else:
                            # Plate gone from screen -> stop keepalive so barrier drops
                            old_plate = sess.active_plate
                            sess.gate_open = False
                            sess.active_plate = ""
                            clear_oled()
                            with lock:
                                state["last_detail"] = f"[{cam.name}] {old_plate} ketdi -> shlagbaum yopilmoqda"
                            print(f"[{cam.name}] KETDI: {old_plate} -> shlagbaum tushirilmoqda")

                panel = cv2.resize(frm, (CAM_W, CAM_H))

            cv2.rectangle(panel, (0, 0), (CAM_W, 34), (15, 16, 20), -1)
            dot = GREEN if cam.online else RED
            cv2.circle(panel, (18, 17), 6, dot, -1)
            cv2.putText(panel, f"{cam.name} ({cam.status.upper()})", (34, 23),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.54, TEXT, 1, cv2.LINE_AA)

            gate_txt = f"OCHIQ: {sess.active_plate}" if sess.gate_open else f"YOPIQ | HARAKAT:{motion_pct:.1f}%"
            gate_col = GREEN if sess.gate_open else MUTED
            (gw, _), _ = cv2.getTextSize(gate_txt, cv2.FONT_HERSHEY_SIMPLEX, 0.48, 1)
            cv2.putText(panel, gate_txt, (CAM_W - gw - 12, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.48, gate_col, 1, cv2.LINE_AA)
            cv2.rectangle(panel, (0, 0), (CAM_W - 1, CAM_H - 1), BORDER, 1)
            canvas[y_cam:y_cam + CAM_H, x_cam:x_cam + CAM_W] = panel

        # Buttons
        for b in buttons:
            b.draw(canvas, hovered=(state["hover"] == b.key))

        # Capture result panel
        res_w = total_w - 2 * GAP
        cv2.rectangle(canvas, (GAP, y_res), (GAP + res_w, y_res + RESULT_H), CARD, -1)
        cv2.rectangle(canvas, (GAP, y_res), (GAP + res_w, y_res + RESULT_H), BORDER, 1)

        with lock:
            thumb = state["thumb"]
            plate_txt = state["last_plate"]
            detail_txt = state["last_detail"]
            file_txt = state["last_file"]

        text_x = GAP + 18
        if thumb is not None:
            canvas[y_res + 15:y_res + 145, GAP + 15:GAP + 205] = thumb
            cv2.rectangle(canvas, (GAP + 15, y_res + 15), (GAP + 205, y_res + 145), BORDER, 1)
            text_x = GAP + 225

        cv2.putText(canvas, "SHLAGBAUM VA OLED HOLATI:", (text_x, y_res + 34),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.56, MUTED, 1, cv2.LINE_AA)
        cv2.putText(canvas, plate_txt, (text_x, y_res + 80),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.05, GREEN, 2, cv2.LINE_AA)
        cv2.putText(canvas, detail_txt, (text_x, y_res + 114),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.54, TEXT, 1, cv2.LINE_AA)
        if file_txt:
            cv2.putText(canvas, file_txt, (text_x, y_res + 140),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, MUTED, 1, cv2.LINE_AA)

        cv2.imshow(WIN_NAME, canvas)
        k = cv2.waitKey(30) & 0xFF
        if k in (ord("q"), 27):
            break
        elif k == ord(" "):
            trigger_manual([entry_cam, exit_cam])
        elif k == ord("a"):
            state["auto"] = not state["auto"]
            buttons[2].label = f"AUTO: {'ON' if state['auto'] else 'OFF'} (A)"
        elif k == ord("m"):
            state["mirror"] = not state["mirror"]
            buttons[3].label = f"MIRROR: {'ON' if state['mirror'] else 'OFF'} (M)"

    for c in cams:
        c.stop = True
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
