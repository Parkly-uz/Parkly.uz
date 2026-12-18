"""
Parkly.uz — Automatic Background ANPR, Gate & OLED Worker.

Runs inside FastAPI so automatic plate recognition, barrier control,
SQLite DB logging, and ESP8266 OLED updates work continuously even when
only the Web Admin Panel is open.
"""

import importlib.util
import os
import threading
import time
from typing import Any, Callable, Dict, Optional

import cv2
import numpy as np
import requests

_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_PLATE_TEST_PATH = os.path.join(_ROOT, "tools", "cam_plate_test.py")

_read_plates_fn: Optional[Callable] = None
_ocr_load_lock = threading.Lock()


def _get_read_plates() -> Callable:
    global _read_plates_fn
    if _read_plates_fn is None:
        with _ocr_load_lock:
            if _read_plates_fn is None:
                spec = importlib.util.spec_from_file_location("cam_plate_test", _PLATE_TEST_PATH)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                _read_plates_fn = mod.read_plates
    return _read_plates_fn


class GateWorkerState:
    def __init__(self, gate: str, cam_ip: str):
        self.gate = gate
        self.cam_ip = cam_ip
        self.gate_open = False
        self.active_plate = ""
        self.last_seen_ts = 0.0
        self.last_keepalive_ts = 0.0
        self.last_scan_ts = 0.0
        self.last_notice = ""
        self.last_notice_ts = 0.0


def start_anpr_worker(
    cam_frames: Dict[str, Dict[str, Any]],
    cam_lock: threading.Lock,
    on_entry: Callable[[str], Dict[str, Any]],
    on_exit: Callable[[str], Dict[str, Any]],
    sync_oled: Callable[[], None],
) -> None:
    """Starts the background ANPR + Gate + OLED loop."""
    states = {
        "entry": GateWorkerState("entry", "192.168.4.20"),
        "exit": GateWorkerState("exit", "192.168.4.21"),
    }
    http_sess = requests.Session()
    http_sess.proxies = {"http": None, "https": None}
    ocr_lock = threading.Lock()

    def _post_bg(url: str):
        def _run():
            try:
                http_sess.post(url, timeout=1.2)
            except Exception:
                pass

        threading.Thread(target=_run, daemon=True).start()

    def _open_hw(st: GateWorkerState, plate: str):
        _post_bg(f"http://{st.cam_ip}/open")
        if st.gate == "exit":
            _post_bg("http://192.168.4.1/api/open?gate=exit")
        _post_bg(f"http://192.168.4.1/api/oled?gate={st.gate}&plate={plate}")
        sync_oled()

    def _keepalive_hw(st: GateWorkerState):
        _post_bg(f"http://{st.cam_ip}/open")
        if st.gate == "exit":
            _post_bg("http://192.168.4.1/api/open?gate=exit")

    def _cam_grab_loop(st: GateWorkerState):
        while True:
            now = time.time()
            # If external cam_test_window.py is actively pushing frames, yield to it
            with cam_lock:
                ext_ts = cam_frames[st.gate].get("ext_ts", 0.0)
            if (now - ext_ts) < 3.0:
                time.sleep(0.5)
                continue

            try:
                r = http_sess.get(f"http://{st.cam_ip}/capture", timeout=1.5)
                if r.status_code == 200 and r.content:
                    arr = np.frombuffer(r.content, dtype=np.uint8)
                    frm = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                    if frm is not None:
                        mirrored = cv2.flip(frm, 1)
                        ok, enc = cv2.imencode(".jpg", mirrored, [cv2.IMWRITE_JPEG_QUALITY, 75])
                        if ok:
                            with cam_lock:
                                info = cam_frames[st.gate]
                                info["jpg"] = enc.tobytes()
                                info["raw_bgr"] = mirrored
                                info["ts"] = time.time()
                                info["status"] = "live (auto)"
                                info["gate_open"] = st.gate_open
                                info["plate"] = st.active_plate or st.last_notice
                else:
                    time.sleep(0.4)
            except Exception:
                time.sleep(0.8)

    def _ocr_loop():
        # Small startup delay so FastAPI binds port immediately
        time.sleep(2.0)
        read_plates = _get_read_plates()
        while True:
            for gate_name in ("entry", "exit"):
                st = states[gate_name]
                now = time.time()
                with cam_lock:
                    ext_ts = cam_frames[gate_name].get("ext_ts", 0.0)
                    frm = cam_frames[gate_name].get("raw_bgr")
                    frame_ts = cam_frames[gate_name].get("ts", 0.0)

                if (now - ext_ts) < 3.0 or frm is None or (now - frame_ts) > 3.0:
                    continue

                if (now - st.last_scan_ts) >= 1.2:
                    st.last_scan_ts = now
                    try:
                        with ocr_lock:
                            res = read_plates(frm)
                    except Exception:
                        res = []

                    if res:
                        plate, kind, conf, _ = res[0]
                        st.last_seen_ts = now
                        if not st.gate_open:
                            if gate_name == "entry":
                                ans = on_entry(plate)
                                if ans.get("allow"):
                                    st.gate_open = True
                                    st.active_plate = plate
                                    st.last_keepalive_ts = now
                                    slot = ans.get("assigned_slot", "")
                                    st.last_notice = f"OCHILDI: {plate} ({slot})"
                                    _open_hw(st, plate)
                                elif ans.get("already_inside"):
                                    slot = ans.get("assigned_slot", "")
                                    st.last_notice = f"ICHIDA: {plate} ({slot})"
                                    _post_bg(f"http://192.168.4.1/api/oled?gate=entry&plate=ICHIDA:{plate}")
                                else:
                                    st.last_notice = f"RAD ETILDI: {plate}"
                            else:
                                ans = on_exit(plate)
                                if ans.get("allow"):
                                    st.gate_open = True
                                    st.active_plate = plate
                                    st.last_keepalive_ts = now
                                    st.last_notice = f"CHIQDI: {plate}"
                                    _open_hw(st, plate)
                                else:
                                    st.last_notice = f"BAZADA YO'Q: {plate}"
                            st.last_notice_ts = now

                # Presence hold & auto-close
                if st.gate_open:
                    if (now - st.last_seen_ts) < 3.0:
                        if (now - st.last_keepalive_ts) >= 2.3:
                            st.last_keepalive_ts = now
                            _keepalive_hw(st)
                    else:
                        st.gate_open = False
                        st.active_plate = ""
                        _post_bg("http://192.168.4.1/api/oled?clear=1")
                        sync_oled()

                with cam_lock:
                    info = cam_frames[gate_name]
                    info["gate_open"] = st.gate_open
                    if st.gate_open:
                        info["plate"] = st.active_plate
                    elif (now - st.last_notice_ts) < 6.0:
                        info["plate"] = st.last_notice
                    else:
                        info["plate"] = ""

            time.sleep(0.15)

    for st in states.values():
        threading.Thread(target=_cam_grab_loop, args=(st,), daemon=True).start()
    threading.Thread(target=_ocr_loop, daemon=True).start()
