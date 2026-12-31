"""Re-export Streamlit main from agent_core.

FORCE_REDEPLOY: pure Python agent_core (no PLACEHOLDER).
"""
from payments.agent_core import main

__all__ = ["main"]
