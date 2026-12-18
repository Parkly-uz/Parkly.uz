"""
Parkly.uz — SQLite Database Persistence Layer
Parkovka slotlari, faol seanslar va chiqish tarixini diskdagi SQLite bazada saqlaydi.
"""

import os
import sqlite3
import threading
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

DB_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "database", "parkly.db")
)


class ParkingDB:
    """Thread-safe SQLite store for slots and parking sessions."""

    def __init__(self, db_path: str = DB_PATH):
        self.db_path = db_path
        self.lock = threading.Lock()
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self.lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS parking_slots (
                    slot_number TEXT PRIMARY KEY,
                    floor INTEGER NOT NULL DEFAULT 1,
                    zone TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'FREE',
                    slot_type TEXT NOT NULL DEFAULT 'REGULAR',
                    pos_x INTEGER NOT NULL,
                    pos_y INTEGER NOT NULL,
                    plate_number TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS parking_sessions (
                    session_id TEXT PRIMARY KEY,
                    plate_number TEXT NOT NULL,
                    slot_number TEXT,
                    entry_time TEXT NOT NULL,
                    exit_time TEXT,
                    vehicle_type TEXT NOT NULL DEFAULT 'REGULAR',
                    is_staff INTEGER NOT NULL DEFAULT 0,
                    payment_status TEXT NOT NULL DEFAULT 'PENDING',
                    amount_paid REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'ACTIVE'
                )
                """
            )
            conn.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_unique_active_plate
                ON parking_sessions(plate_number)
                WHERE status = 'ACTIVE'
                """
            )
            rows = []
            for zone, y in [("A", 50), ("B", 180)]:
                for idx in range(1, 6):
                    rows.append((f"{zone}{idx:02d}", 1, zone, "FREE", "REGULAR", 50 + (idx - 1) * 80, y, None))
            conn.executemany(
                "INSERT OR IGNORE INTO parking_slots (slot_number, floor, zone, status, slot_type, pos_x, pos_y, plate_number) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
            conn.commit()

    def get_all_slots(self) -> List[Dict[str, Any]]:
        with self.lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM parking_slots ORDER BY slot_number").fetchall()
            return [dict(r) for r in rows]

    def get_free_slots(self) -> List[Dict[str, Any]]:
        with self.lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM parking_slots WHERE status = 'FREE' ORDER BY slot_number"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_active_session(self, plate: str) -> Optional[Dict[str, Any]]:
        with self.lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM parking_sessions WHERE plate_number = ? AND status = 'ACTIVE' ORDER BY entry_time DESC LIMIT 1",
                (plate,),
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            d["entry_time"] = datetime.fromisoformat(d["entry_time"])
            d["is_staff"] = bool(d["is_staff"])
            d["is_ev_charging"] = d["vehicle_type"] == "EV_CHARGING"
            return d

    def create_entry_session(
        self,
        plate: str,
        slot_number: Optional[str],
        vehicle_type: str = "REGULAR",
        is_staff: bool = False,
        occupy_slot: bool = True,
    ) -> str:
        sess_id = str(uuid.uuid4())[:8]
        now_iso = datetime.now().isoformat()
        pay_status = "SUCCESS" if is_staff else "PENDING"
        with self.lock, self._connect() as conn:
            if occupy_slot and slot_number:
                conn.execute(
                    "UPDATE parking_slots SET status = 'OCCUPIED', plate_number = ? WHERE slot_number = ?",
                    (plate, slot_number),
                )
            conn.execute(
                """
                INSERT INTO parking_sessions (session_id, plate_number, slot_number, entry_time, vehicle_type, is_staff, payment_status, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'ACTIVE')
                """,
                (sess_id, plate, slot_number, now_iso, vehicle_type, 1 if is_staff else 0, pay_status),
            )
            conn.commit()
        return sess_id

    def complete_exit_session(self, session_id: str, slot_number: Optional[str], amount_paid: float) -> Optional[str]:
        now_iso = datetime.now().isoformat()
        with self.lock, self._connect() as conn:
            if slot_number:
                conn.execute(
                    "UPDATE parking_slots SET status = 'FREE', plate_number = NULL WHERE slot_number = ?",
                    (slot_number,),
                )
            conn.execute(
                "UPDATE parking_sessions SET status = 'COMPLETED', exit_time = ?, amount_paid = ?, payment_status = 'SUCCESS' WHERE session_id = ?",
                (now_iso, float(amount_paid), session_id),
            )
            conn.commit()
        return slot_number

    def mark_session_paid(self, session_id: str) -> bool:
        with self.lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE parking_sessions SET payment_status = 'SUCCESS' WHERE session_id = ? AND status = 'ACTIVE'",
                (session_id,),
            )
            conn.commit()
            return cur.rowcount > 0

    def set_slot_status(self, slot_number: str, status: str, plate_number: Optional[str] = None) -> bool:
        with self.lock, self._connect() as conn:
            cur = conn.execute(
                "UPDATE parking_slots SET status = ?, plate_number = ? WHERE slot_number = ?",
                (status, plate_number if status != "FREE" else None, slot_number),
            )
            if status == "FREE":
                conn.execute(
                    "UPDATE parking_sessions SET status = 'COMPLETED', exit_time = ? WHERE slot_number = ? AND status = 'ACTIVE'",
                    (datetime.now().isoformat(), slot_number),
                )
            conn.commit()
            return cur.rowcount > 0

    def list_sessions(self, status: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        with self.lock, self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM parking_sessions WHERE status = ? ORDER BY entry_time DESC LIMIT ?",
                    (status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM parking_sessions ORDER BY entry_time DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            return [dict(r) for r in rows]
