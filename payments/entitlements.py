"""Local access grants for SignalIQ (SQLite). Lösung mark-paid writes here via PATCH."""

from __future__ import annotations

import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

INTERVAL_DAYS = {
    "month": 30,
    "monthly": 30,
    "year": 365,
    "yearly": 365,
    "annual": 365,
}

DB_PATH = Path(os.environ.get("SIGNALIQ_ENTITLEMENTS_DB", "data/entitlements.sqlite"))


def normalize_phone(phone: str) -> str:
    """Keep digits only; empty if none."""
    return re.sub(r"\D+", "", str(phone or "").strip())


def phones_match(a: str, b: str) -> bool:
    """Match full digit string or last 10 digits (handles +91 / 0 prefix)."""
    da, db = normalize_phone(a), normalize_phone(b)
    if not da or not db:
        return False
    if da == db:
        return True
    if len(da) >= 10 and len(db) >= 10 and da[-10:] == db[-10:]:
        return True
    return False


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS access_grants (
            txn_id TEXT PRIMARY KEY,
            phone TEXT,
            email TEXT,
            name TEXT,
            tier TEXT,
            interval TEXT,
            status TEXT,
            paid_until TEXT,
            amount REAL,
            method TEXT,
            updated_at TEXT
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_grants_phone ON access_grants(phone)"
    )
    conn.commit()
    return conn


def _parse_time(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def grant_access(
    *,
    txn_id: str,
    interval: str = "month",
    tier: str = "",
    phone: str = "",
    email: str = "",
    name: str = "",
    amount: float = 0,
    method: str = "upi",
    paid_until: Optional[str] = None,
    status: str = "PAID",
) -> dict[str, Any]:
    txn_id = str(txn_id or "").strip()
    if not txn_id:
        raise ValueError("txn_id required")

    interval_key = (interval or "month").strip().lower()
    days = INTERVAL_DAYS.get(interval_key, 30)
    now = _utcnow()
    status_u = str(status or "").upper()
    phone_store = normalize_phone(phone) or (phone or "").strip()[:32] or None

    conn = _connect()
    try:
        if status_u != "PAID":
            conn.execute(
                "UPDATE access_grants SET status=?, updated_at=? WHERE txn_id=?",
                (status_u.lower() if status_u == "CANCELLED" else "pending", now.isoformat(), txn_id),
            )
            conn.commit()
            return {"txn_id": txn_id, "status": status_u, "paid_until": None, "active": False}

        until_dt = _parse_time(paid_until) if paid_until else (now + timedelta(days=days))
        if until_dt is None:
            until_dt = now + timedelta(days=days)

        conn.execute(
            """
            INSERT INTO access_grants
              (txn_id, phone, email, name, tier, interval, status, paid_until, amount, method, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?)
            ON CONFLICT(txn_id) DO UPDATE SET
              phone=COALESCE(excluded.phone, access_grants.phone),
              email=COALESCE(excluded.email, access_grants.email),
              name=COALESCE(excluded.name, access_grants.name),
              tier=COALESCE(excluded.tier, access_grants.tier),
              interval=excluded.interval,
              status='active',
              paid_until=excluded.paid_until,
              amount=excluded.amount,
              method=excluded.method,
              updated_at=excluded.updated_at
            """,
            (
                txn_id,
                phone_store,
                (email or "").strip().lower()[:256] or None,
                (name or "").strip()[:256] or None,
                (tier or "")[:64],
                interval_key if interval_key in INTERVAL_DAYS else "month",
                until_dt.isoformat() + "Z",
                float(amount or 0),
                (method or "upi").lower(),
                now.isoformat(),
            ),
        )
        conn.commit()
        return {
            "txn_id": txn_id,
            "status": "active",
            "paid_until": until_dt.isoformat() + "Z",
            "tier": tier,
            "interval": interval_key,
            "active": True,
        }
    finally:
        conn.close()


def active_grant(*, phone: str = "", email: str = "", txn_id: str = "") -> Optional[dict]:
    now = _utcnow()
    conn = _connect()
    try:
        if txn_id:
            row = conn.execute(
                "SELECT * FROM access_grants WHERE status = 'active' AND txn_id = ? "
                "ORDER BY paid_until DESC LIMIT 1",
                (txn_id.strip(),),
            ).fetchone()
        elif phone:
            rows = conn.execute(
                "SELECT * FROM access_grants WHERE status = 'active' "
                "ORDER BY paid_until DESC LIMIT 200"
            ).fetchall()
            row = None
            for r in rows:
                if phones_match(phone, r["phone"] or ""):
                    row = r
                    break
        elif email:
            row = conn.execute(
                "SELECT * FROM access_grants WHERE status = 'active' AND email = ? "
                "ORDER BY paid_until DESC LIMIT 1",
                (email.strip().lower(),),
            ).fetchone()
        else:
            return None

        if not row:
            return None
        until = _parse_time(row["paid_until"])
        if until and until < now:
            return None
        return {
            "txn_id": row["txn_id"],
            "tier": row["tier"] or "",
            "interval": row["interval"] or "month",
            "paid_until": row["paid_until"],
            "phone": row["phone"] or "",
            "email": row["email"] or "",
            "name": row["name"] or "",
            "active": True,
        }
    finally:
        conn.close()


def summary_for(*, phone: str = "", email: str = "", txn_id: str = "") -> dict:
    grant = active_grant(phone=phone, email=email, txn_id=txn_id)
    return {
        "plan_active": bool(grant),
        "paid_until": grant["paid_until"] if grant else None,
        "tier": grant["tier"] if grant else "",
        "interval": grant["interval"] if grant else "",
        "txn_id": grant["txn_id"] if grant else "",
        "can_use": bool(grant),
    }
