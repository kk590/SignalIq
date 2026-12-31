"""SignalIQ Streamlit main (payment gate + agents) — loads from base64 parts."""
from __future__ import annotations
import base64
from pathlib import Path

_dir = Path(__file__).parent
_b64 = "".join((_dir / f"ac.b64.{i}").read_text() for i in range(6))
_src = base64.b64decode(_b64.encode("ascii")).decode("utf-8")
_ns = {"__name__": "payments.agent_core", "__file__": str(Path(__file__).resolve())}
exec(compile(_src, str(Path(__file__).resolve()), "exec"), _ns)
main = _ns["main"]
