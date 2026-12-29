"""Talk to Lösung (saas-admin): ingest checkout + poll status."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

import requests

from .pricing import get_tier
from .security import saas_admin_url, webhook_secret


def _secret() -> str:
    return webhook_secret()


def create_checkout(
    *,
    name: str,
    phone: str,
    email: str = "",
    tier: str = "Pro",
    interval: str = "month",
    method: str = "upi",
    upi_note: str = "",
) -> dict[str, Any]:
    """POST pending payment to Lösung /api/ingest. Returns txn_id and amount."""
    base = saas_admin_url()
    if not base:
        raise RuntimeError("SAAS_ADMIN_URL is not set")
    secret = _secret()
    if not secret:
        raise RuntimeError("PAYMENT_WEBHOOK_SECRET is not set")

    plan = get_tier(tier) or get_tier("Pro")
    assert plan is not None
    amount = plan.amount(interval)
    txn_id = f"signaliq-{uuid.uuid4().hex[:16]}"
    method = "cash" if str(method).lower() == "cash" else "upi"

    payment = {
        "txn_id": txn_id,
        "product": "signaliq",
        "name": (name or "").strip()[:256],
        "email": (email or "").strip().lower()[:256],
        "phone": (phone or "").strip()[:32],
        "amount": amount,
        "status": "PENDING",
        "method": method,
        "tier": plan.name,
        "interval": "year" if str(interval).lower() in {"year", "yearly", "annual"} else "month",
        "upi_note": (upi_note or "").strip()[:256],
    }

    body = {"secret": secret, "payment": payment}
    r = requests.post(
        f"{base}/api/ingest",
        json=body,
        headers={"Content-Type": "application/json"},
        timeout=20,
    )
    data = {}
    try:
        data = r.json()
    except Exception:
        data = {}
    if not r.ok or data.get("ok") is False:
        raise RuntimeError(data.get("message") or f"Ingest failed ({r.status_code})")

    return {
        "ok": True,
        "txn_id": txn_id,
        "amount": amount,
        "tier": plan.name,
        "interval": payment["interval"],
        "method": method,
        "payment": data.get("payment") or payment,
    }


def poll_status(txn_id: str) -> dict[str, Any]:
    """GET Lösung /api/payment-status?txn_id=..."""
    base = saas_admin_url()
    if not base:
        return {"ok": False, "message": "SAAS_ADMIN_URL not set"}
    r = requests.get(
        f"{base}/api/payment-status",
        params={"txn_id": txn_id},
        timeout=15,
    )
    try:
        data = r.json()
    except Exception:
        data = {"ok": False, "message": "Bad response"}
    return data
