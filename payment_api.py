"""HTTP API for Lösung callbacks + reverse-proxy to Streamlit UI."""

from __future__ import annotations

import os
from typing import Any

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from payments.entitlements import grant_access, summary_for
from payments.pricing import public_tiers
from payments.security import verify_losung_message

app = FastAPI(title="SignalIQ", docs_url=None, redoc_url=None)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

STREAMLIT_URL = os.environ.get("STREAMLIT_INTERNAL_URL", "http://127.0.0.1:8501")


def _secure_json(payload: dict, status: int = 200) -> JSONResponse:
    resp = JSONResponse(payload, status_code=status)
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@app.get("/api/health")
def health():
    return {"ok": True, "product": "signaliq"}


@app.get("/api/pricing")
def pricing():
    return _secure_json({"ok": True, "product": "signaliq", "tiers": public_tiers()})


@app.get("/api/entitlement")
def entitlement(phone: str = "", email: str = "", txn_id: str = ""):
    return _secure_json({"ok": True, **summary_for(phone=phone, email=email, txn_id=txn_id)})


@app.patch("/api/payments")
@app.patch("/api/payments/")
async def upi_unlock(request: Request):
    """Called by Lösung after Mark paid / Cancel. Same contract as Measulor."""
    try:
        body: dict[str, Any] = await request.json()
    except Exception:
        body = {}

    ok, payload, err = verify_losung_message(body)
    if not ok:
        return _secure_json({"ok": False, "message": err or "Unauthorized"}, 401)

    for banned in ("role", "admin", "premium", "is_admin", "user_id"):
        payload.pop(banned, None)

    txn_id = str(payload.get("txn_id") or payload.get("txnId") or "").strip()
    status = str(payload.get("status") or "").upper()
    if not txn_id or status not in ("PAID", "PENDING", "CANCELLED"):
        return _secure_json(
            {"ok": False, "message": "txn_id and status (PAID|PENDING|CANCELLED) required"},
            400,
        )
    if len(txn_id) > 128:
        return _secure_json({"ok": False, "message": "txn_id too long"}, 400)

    method = str(payload.get("method") or "upi").strip().lower()
    if method not in ("upi", "cash"):
        method = "upi"

    grant = grant_access(
        txn_id=txn_id,
        interval=str(payload.get("interval") or "month")[:32],
        tier=str(payload.get("tier") or "")[:64],
        phone=str(payload.get("phone") or "")[:32],
        email=str(payload.get("email") or "")[:256],
        name=str(payload.get("name") or "")[:256],
        amount=float(payload.get("amount") or 0),
        method=method,
        paid_until=payload.get("paid_until"),
        status=status,
    )

    phone = str(payload.get("phone") or "")
    email = str(payload.get("email") or "")
    return _secure_json(
        {
            "ok": True,
            "txn_id": txn_id,
            "status": status,
            "method": method,
            "grant": {
                "active": bool(grant.get("active")),
                "paid_until": grant.get("paid_until"),
            },
            "entitlement": summary_for(phone=phone, email=email, txn_id=txn_id),
        }
    )


@app.api_route("/", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"])
@app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"])
async def proxy_streamlit(request: Request, path: str = ""):
    if path.startswith("api/") or path == "api":
        return _secure_json({"ok": False, "message": "not found"}, 404)

    base = STREAMLIT_URL.rstrip("/")
    url = f"{base}/{path}" if path else f"{base}/"
    if request.url.query:
        url = f"{url}?{request.url.query}"

    headers = {
        k: v
        for k, v in request.headers.items()
        if k.lower() not in {"host", "content-length"}
    }
    body = await request.body()
    try:
        async with httpx.AsyncClient(timeout=120.0, follow_redirects=False) as client:
            upstream = await client.request(request.method, url, headers=headers, content=body)
    except Exception as e:
        return JSONResponse({"ok": False, "message": f"UI unavailable: {e}"}, status_code=502)

    excluded = {"content-encoding", "content-length", "transfer-encoding", "connection"}
    out_headers = {k: v for k, v in upstream.headers.items() if k.lower() not in excluded}
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        headers=out_headers,
        media_type=upstream.headers.get("content-type"),
    )
