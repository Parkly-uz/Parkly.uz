"""
Parkly.uz — Smart Parking Management System Main FastAPI Application
Barcha ANPR, algoritm, to'lov (Click, Payme, Uzum) va admin panel API endpointlarini boshqaruvchi asosiy server.
"""

import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

import requests
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from app.algorithms.gate_controller import GateAction, GateController
from app.algorithms.tariff_calculator import TariffCalculator
from app.anpr_worker import start_anpr_worker
from app.db import ParkingDB

app = FastAPI(
    title="Parkly.uz — Smart Parking API",
    version="2.12.0",
    description="No-Operator Cashless Smart Parking System with ANPR, ESP32 Integration & 10-Min SLA Watchdog.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

db = ParkingDB()


def _sync_oled_slots():
    """Push real DB free-slot bitmask (A01..A05, B01..B05) to ESP8266 OLED."""
    slots = db.get_all_slots()
    mask = 0
    for idx, s in enumerate(slots[:10]):
        if s["status"] == "FREE":
            mask |= (1 << idx)

    def _send():
        try:
            requests.post(
                f"http://192.168.4.1/api/sync?mask={mask}",
                timeout=1.2,
                proxies={"http": None, "https": None},
            )
        except Exception:
            pass

    threading.Thread(target=_send, daemon=True).start()


_sync_oled_slots()


def _normalize_plate(plate: str) -> str:
    return "".join(ch for ch in plate.upper() if ch.isalnum())


def _parse_entry_time(raw: Any) -> datetime:
    if isinstance(raw, datetime):
        return raw
    if isinstance(raw, str):
        return datetime.fromisoformat(raw)
    return datetime.now()


class VehicleEntryRequest(BaseModel):
    plate_number: str = Field(..., example="01A777AA")
    vehicle_type: str = Field(default="REGULAR", example="REGULAR")
    is_staff: bool = Field(default=False)
    available_slots: List[Dict[str, Any]] = Field(default_factory=list)


class VehicleExitRequest(BaseModel):
    plate_number: str = Field(..., example="01A777AA")
    session_data: Optional[Dict[str, Any]] = None
    payment_status: str = Field(default="PENDING", example="SUCCESS")


class PaymentWebhookRequest(BaseModel):
    provider: str = Field(..., example="PAYME")
    transaction_id: str
    amount: float
    session_id: str
    status: str


@app.get("/")
def read_root():
    return {
        "system": "Parkly.uz Smart Parking API",
        "status": "online",
        "version": "2.12.0",
        "sla_max_wait_minutes": 10.0,
    }


@app.get("/health")
def health_check():
    return {"status": "healthy", "timestamp": datetime.now().isoformat()}


@app.post("/api/v1/gate/entry")
def process_vehicle_entry(payload: VehicleEntryRequest):
    """
    Kirishda bazadan avtomobil parkovkada bor-yo'qligini tekshiradi.
    Yo'q bo'lsa bo'sh joy ajratib bazaga ACTIVE seans yozadi.
    """
    plate = _normalize_plate(payload.plate_number)
    if not plate:
        raise HTTPException(status_code=400, detail="Invalid plate_number")

    existing = db.get_active_session(plate)
    if existing is not None:
        return {
            "action": GateAction.DENY_ACCESS,
            "allow": False,
            "already_inside": True,
            "session_id": existing["session_id"],
            "assigned_slot": existing["slot_number"],
            "free_slots": len(db.get_free_slots()),
            "message": f"{plate} allaqachon parkovka ichida (joy: {existing['slot_number']})",
        }

    if payload.is_staff:
        sess_id = db.create_entry_session(
            plate=plate,
            slot_number="STAFF-ZONE",
            vehicle_type=payload.vehicle_type,
            is_staff=True,
            occupy_slot=False,
        )
        return {
            "action": GateAction.OPEN_BARRIER,
            "allow": True,
            "already_inside": False,
            "session_id": sess_id,
            "message": f"Xush kelibsiz, Hurmatli Xodim ({plate})!",
            "assigned_slot": "STAFF-ZONE",
            "is_staff": True,
            "free_slots": len(db.get_free_slots()),
        }

    slots_pool = payload.available_slots or db.get_free_slots()
    result = GateController.process_entry(
        plate_number=plate,
        vehicle_type=payload.vehicle_type,
        available_slots=slots_pool,
    )

    allowed = result.get("action") == GateAction.OPEN_BARRIER
    if allowed:
        slot_num = result.get("assigned_slot")
        sess_id = db.create_entry_session(
            plate=plate,
            slot_number=slot_num,
            vehicle_type=payload.vehicle_type,
            is_staff=False,
            occupy_slot=not bool(payload.available_slots),
        )
        result["session_id"] = sess_id
        _sync_oled_slots()

    result["allow"] = allowed
    result["already_inside"] = False
    result["free_slots"] = len(db.get_free_slots())
    return result


@app.post("/api/v1/gate/exit")
def process_vehicle_exit(payload: VehicleExitRequest):
    """
    Chiqishda bazadan avtomobil parkovkada bor-yo'qligini tekshiradi.
    Bozada topilsa tarif hisoblab, ruxsatda joyni bo'shatadi va seansni yopadi.
    """
    plate = _normalize_plate(payload.plate_number)
    if not plate:
        raise HTTPException(status_code=400, detail="Invalid plate_number")

    active = db.get_active_session(plate)
    if active is None and payload.session_data is None:
        return {
            "action": GateAction.DENY_ACCESS,
            "allow": False,
            "in_parking": False,
            "message": f"{plate} bazada parkovka ichida topilmadi",
            "amount_due": 0,
            "is_paid": False,
            "free_slots": len(db.get_free_slots()),
        }

    if active is not None:
        session_obj = active
        effective_payment = "SUCCESS" if payload.payment_status == "SUCCESS" else active["payment_status"]
    else:
        session_obj = dict(payload.session_data)
        session_obj["entry_time"] = _parse_entry_time(session_obj.get("entry_time"))
        effective_payment = payload.payment_status

    result = GateController.process_exit(
        plate_number=plate,
        session=session_obj,
        payment_status=effective_payment,
    )

    allowed = result.get("action") in (GateAction.OPEN_BARRIER, GateAction.EMERGENCY_FAIL_SAFE)
    if allowed and active is not None:
        freed = db.complete_exit_session(
            session_id=active["session_id"],
            slot_number=active.get("slot_number"),
            amount_paid=result.get("amount_due", 0),
        )
        result["slot_freed"] = freed
        _sync_oled_slots()

    result["allow"] = allowed
    result["in_parking"] = active is not None
    result["free_slots"] = len(db.get_free_slots())
    return result


@app.post("/api/v1/payments/webhook")
def payment_webhook(payload: PaymentWebhookRequest):
    if payload.status != "SUCCESS":
        raise HTTPException(status_code=400, detail="Payment failed or pending.")

    db.mark_session_paid(payload.session_id)
    return {
        "status": "OK",
        "message": f"To'lov qabul qilindi ({payload.provider}). Seans yopildi.",
        "session_id": payload.session_id,
    }


@app.get("/api/v1/slots/status")
def get_parking_slots_status():
    """Admin Panel va monitoring uchun bazadan barcha slotlar holatini qaytarish."""
    slots = db.get_all_slots()
    free_n = sum(1 for s in slots if s["status"] == "FREE")
    occ_n = sum(1 for s in slots if s["status"] == "OCCUPIED")
    res_n = sum(1 for s in slots if s["status"] == "RESERVED")
    return {
        "parking_lot": "Parkly.uz — CS-1-23 Smart Parking",
        "total_slots": len(slots),
        "free_slots": free_n,
        "occupied_slots": occ_n,
        "reserved_slots": res_n,
        "maintenance_slots": 0,
        "slots": slots,
    }


def _enrich_session(s: Dict[str, Any]) -> Dict[str, Any]:
    """Attach live dynamic duration and fee from TariffCalculator."""
    entry_dt = datetime.fromisoformat(s["entry_time"])
    exit_dt = datetime.fromisoformat(s["exit_time"]) if s.get("exit_time") else datetime.now()
    fee_info = TariffCalculator.calculate_fee(
        entry_time=entry_dt,
        exit_time=exit_dt,
        is_ev_charging=(s.get("vehicle_type") == "EV_CHARGING"),
    )
    out = dict(s)
    out["duration_minutes"] = fee_info["total_minutes"]
    out["billable_hours"] = fee_info["billable_hours"]
    out["is_grace_period"] = fee_info["is_grace_period"]
    out["current_fee"] = float(s["amount_paid"]) if s["status"] == "COMPLETED" else float(fee_info["final_amount"])
    return out


@app.get("/api/v1/sessions/active")
def get_active_sessions():
    """Bazadagi hozir parkovkada turgan mashinalar ro'yxati (jonli hisob-kitob bilan)."""
    items = [_enrich_session(s) for s in db.list_sessions(status="ACTIVE")]
    return {"count": len(items), "sessions": items}


@app.get("/api/v1/sessions/history")
def get_sessions_history(limit: int = 50):
    """Bazadagi barcha (faol va yakunlangan) seanslar tarixi (jonli hisob-kitob bilan)."""
    items = [_enrich_session(s) for s in db.list_sessions(status=None, limit=limit)]
    return {"count": len(items), "sessions": items}


class SlotUpdateRequest(BaseModel):
    status: str  # FREE, OCCUPIED, RESERVED
    plate_number: Optional[str] = None


@app.post("/api/v1/slots/{slot_number}/status")
def update_slot_status(slot_number: str, payload: SlotUpdateRequest):
    """3D xaritadan slotni qo'lda band qilish, bron qilish yoki bo'shatish."""
    st = payload.status.upper()
    if st not in ("FREE", "OCCUPIED", "RESERVED"):
        raise HTTPException(status_code=400, detail="Invalid slot status")
    plate = _normalize_plate(payload.plate_number) if payload.plate_number else None
    ok = db.set_slot_status(slot_number, st, plate)
    if not ok:
        raise HTTPException(status_code=404, detail="Slot not found")
    _sync_oled_slots()
    return {"ok": True, "slot_number": slot_number, "status": st, "plate_number": plate}


class ManualGateRequest(BaseModel):
    gate: str = "entry"  # entry | exit
    plate_number: Optional[str] = None


@app.post("/api/v1/gate/manual-open")
def manual_open_gate(payload: ManualGateRequest):
    """Admin paneldan shlagbaumni qo'lda ochish va kerak bo'lsa kirish/chiqish yozish."""
    gate = payload.gate.lower()
    if gate not in ("entry", "exit"):
        raise HTTPException(status_code=400, detail="gate must be entry or exit")

    plate = _normalize_plate(payload.plate_number) if payload.plate_number else ""
    db_result: Dict[str, Any] = {}
    if plate:
        if gate == "entry":
            db_result = process_vehicle_entry(VehicleEntryRequest(plate_number=plate))
        else:
            db_result = process_vehicle_exit(VehicleExitRequest(plate_number=plate, payment_status="SUCCESS"))

    cam_ip = "192.168.4.20" if gate == "entry" else "192.168.4.21"
    hw_ok = False
    try:
        r = requests.post(f"http://{cam_ip}/open", timeout=1.5, proxies={"http": None, "https": None})
        hw_ok = r.status_code == 200
        if gate == "exit":
            requests.post("http://192.168.4.1/open?gate=exit", timeout=1.5, proxies={"http": None, "https": None})
        if plate:
            requests.post(
                f"http://192.168.4.1/api/oled?gate={gate}&plate={plate}",
                timeout=1.5,
                proxies={"http": None, "https": None},
            )
    except Exception:
        hw_ok = False

    return {"ok": True, "gate": gate, "hardware_reached": hw_ok, "plate": plate or None, "db_result": db_result}


@app.post("/api/v1/gate/manual-close")
def manual_close_gate(payload: ManualGateRequest):
    """Admin paneldan shlagbaumni qo'lda yopish."""
    gate = payload.gate.lower()
    if gate not in ("entry", "exit"):
        raise HTTPException(status_code=400, detail="gate must be entry or exit")

    hw_ok = False
    try:
        r = requests.post(f"http://192.168.4.1/api/close?gate={gate}", timeout=1.5, proxies={"http": None, "https": None})
        hw_ok = r.status_code == 200
        requests.post("http://192.168.4.1/api/oled?clear=1", timeout=1.2, proxies={"http": None, "https": None})
    except Exception:
        hw_ok = False

    with _cam_lock:
        if gate in _cam_frames:
            _cam_frames[gate]["gate_open"] = False
            _cam_frames[gate]["plate"] = ""

    return {"ok": True, "gate": gate, "hardware_reached": hw_ok}


@app.get("/api/v1/devices/status")
def get_devices_status():
    """ESP8266 Hub va ESP32-CAM qurilmalarining real tarmoq holatini tekshirish."""
    devices = [
        {"id": "HUB-01", "name": "ESP8266 Markaziy Hub", "url": "http://192.168.4.1/"},
        {"id": "CAM-01", "name": "Kirish Kamerasi (Entry)", "url": "http://192.168.4.20/status"},
        {"id": "CAM-02", "name": "Chiqish Kamerasi (Exit)", "url": "http://192.168.4.21/status"},
    ]
    results = []
    for d in devices:
        online = False
        info: Any = None
        try:
            r = requests.get(d["url"], timeout=1.2, proxies={"http": None, "https": None})
            online = r.status_code == 200
            if "status" in d["url"] and online:
                info = r.json()
        except Exception:
            online = False
        results.append({"id": d["id"], "name": d["name"], "online": online, "info": info})
    return {"devices": results}


_cam_lock = threading.Lock()
_cam_frames: Dict[str, Dict[str, Any]] = {
    "entry": {"jpg": None, "ts": 0.0, "plate": "", "gate_open": False, "status": "offline"},
    "exit": {"jpg": None, "ts": 0.0, "plate": "", "gate_open": False, "status": "offline"},
}


@app.post("/api/v1/cameras/{gate}/frame")
async def push_camera_frame(gate: str, request: Request, plate: str = "", gate_open: bool = False, status: str = "live"):
    """cam_test_window.py dan kelayotgan jonli kadr va holatni qabul qilish."""
    g = gate.lower()
    if g not in ("entry", "exit"):
        raise HTTPException(status_code=400, detail="gate must be entry or exit")
    body = await request.body()
    if not body:
        raise HTTPException(status_code=400, detail="Empty frame")
    with _cam_lock:
        _cam_frames[g] = {
            "jpg": body,
            "ts": time.time(),
            "ext_ts": time.time(),
            "plate": plate,
            "gate_open": gate_open,
            "status": status,
        }
    return {"ok": True}


@app.get("/api/v1/cameras/live-status")
def get_cameras_live_status():
    """cam_test_window.py ulanishi va har bir kameraning jonli holati."""
    now = time.time()
    out: Dict[str, Any] = {}
    with _cam_lock:
        for g, info in _cam_frames.items():
            fresh = (now - info["ts"]) < 5.0
            out[g] = {
                "connected": fresh,
                "status": info["status"] if fresh else "offline",
                "plate": info["plate"] if fresh else "",
                "gate_open": bool(info["gate_open"]) if fresh else False,
                "age_s": round(now - info["ts"], 1) if info["ts"] else None,
            }
    return out


@app.get("/api/v1/cameras/{gate}/mjpeg")
def stream_camera_mjpeg(gate: str):
    """Brauzer uchun uzluksiz MJPEG stream (cam_test_window yoki to'g'ridan-to'g'ri ESP32-CAM)."""
    g = gate.lower()
    if g not in ("entry", "exit"):
        raise HTTPException(status_code=400, detail="gate must be entry or exit")

    ip = "192.168.4.20" if g == "entry" else "192.168.4.21"

    def _gen():
        last_ts = 0.0
        direct_sess = requests.Session()
        direct_sess.proxies = {"http": None, "https": None}
        while True:
            jpg = None
            now = time.time()
            with _cam_lock:
                info = _cam_frames.get(g)
                if info and info["jpg"] and (now - info["ts"]) < 3.0 and info["ts"] != last_ts:
                    jpg = info["jpg"]
                    last_ts = info["ts"]
                elif info and (now - info["ts"]) < 3.0:
                    # cam_test_window.py is active, wait briefly for next frame
                    jpg = None

            if jpg is None:
                # Fallback: if cam_test_window.py isn't pushing, pull directly from ESP32-CAM
                with _cam_lock:
                    stale = (now - _cam_frames[g]["ts"]) >= 3.0
                if stale:
                    try:
                        r = direct_sess.get(f"http://{ip}/capture", timeout=1.5)
                        if r.status_code == 200 and r.content:
                            jpg = r.content
                    except Exception:
                        time.sleep(0.5)

            if jpg is not None:
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(jpg)}\r\n\r\n".encode()
                    + jpg
                    + b"\r\n"
                )
            else:
                time.sleep(0.08)

    return StreamingResponse(_gen(), media_type="multipart/x-mixed-replace; boundary=frame")


@app.get("/api/v1/cameras/{gate}/snapshot")
def get_camera_snapshot(gate: str):
    """Avval cam_test_window.py yuborgan kadrni, bo'lmasa ESP32-CAM dan to'g'ridan-to'g'ri kadr oladi."""
    g = gate.lower()
    with _cam_lock:
        info = _cam_frames.get(g)
        if info and info["jpg"] and (time.time() - info["ts"]) < 5.0:
            return Response(content=info["jpg"], media_type="image/jpeg")

    ip = "192.168.4.20" if g == "entry" else "192.168.4.21"
    try:
        r = requests.get(f"http://{ip}/capture", timeout=2.0, proxies={"http": None, "https": None})
        if r.status_code == 200:
            return Response(content=r.content, media_type="image/jpeg")
    except Exception:
        pass
    raise HTTPException(status_code=503, detail=f"{gate} camera unreachable")


@app.on_event("startup")
def _on_startup():
    start_anpr_worker(
        cam_frames=_cam_frames,
        cam_lock=_cam_lock,
        on_entry=lambda plate: process_vehicle_entry(VehicleEntryRequest(plate_number=plate)),
        on_exit=lambda plate: process_vehicle_exit(VehicleExitRequest(plate_number=plate, payment_status="SUCCESS")),
        sync_oled=_sync_oled_slots,
    )
