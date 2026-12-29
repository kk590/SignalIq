"""Single public port: FastAPI (payments + proxy) + Streamlit UI on 8501."""

from __future__ import annotations

import os
import subprocess
import sys
import time


def main() -> None:
    port = int(os.environ.get("PORT", "8000"))
    # Internal Streamlit
    st_port = 8501
    env = os.environ.copy()
    env["STREAMLIT_SERVER_PORT"] = str(st_port)
    env["STREAMLIT_SERVER_ADDRESS"] = "127.0.0.1"
    env["STREAMLIT_SERVER_HEADLESS"] = "true"
    env["STREAMLIT_BROWSER_GATHER_USAGE_STATS"] = "false"

    st_proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            "app.py",
            "--server.port",
            str(st_port),
            "--server.address",
            "127.0.0.1",
            "--server.headless",
            "true",
            "--browser.gatherUsageStats",
            "false",
        ],
        env=env,
    )
    # Give Streamlit a moment
    time.sleep(2)
    os.environ["STREAMLIT_INTERNAL_URL"] = f"http://127.0.0.1:{st_port}"

    try:
        import uvicorn

        uvicorn.run(
            "payment_api:app",
            host="0.0.0.0",
            port=port,
            log_level="info",
        )
    finally:
        st_proc.terminate()
        try:
            st_proc.wait(timeout=5)
        except Exception:
            st_proc.kill()


if __name__ == "__main__":
    main()
