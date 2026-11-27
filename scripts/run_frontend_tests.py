"""Run browser checks against a server and database owned only by this test.

The server is stopped and its temporary directory removed even on test failure.
No existing local server or application database is used.
"""

import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

import httpx
import uvicorn

ROOT = Path(__file__).resolve().parents[1]


def main():
    checker = "verify_governance_frontend.mjs" if "--governance" in sys.argv[1:] else "verify_matching_frontend.mjs" if "--matching" in sys.argv[1:] else "verify_normalization_frontend.mjs" if "--normalization" in sys.argv[1:] else "verify_frontend.mjs"
    node = os.environ.get("MATRIQ_NODE_PATH") or shutil.which("node")
    if not node:
        # Codex's bundled runtime may be present without Node on the user's PATH.
        bundled = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin" / ("node.exe" if os.name == "nt" else "node")
        if bundled.is_file():
            node = str(bundled)
    if not node:
        raise SystemExit("Node.js is required. Install Node.js 20+ and run npm install, or set MATRIQ_NODE_PATH.")
    with tempfile.TemporaryDirectory(prefix="matriq-browser-") as temporary:
        test_dir = Path(temporary)
        environment = os.environ.copy()
        environment["MATRIQ_DB_PATH"] = str(test_dir / "browser-test.db")
        environment["MATRIQ_TEST_OUTPUT"] = str(Path(os.environ["MATRIQ_BROWSER_ARTIFACTS"]).resolve()) if os.environ.get("MATRIQ_BROWSER_ARTIFACTS") else str(test_dir)
        os.environ["MATRIQ_DB_PATH"] = environment["MATRIQ_DB_PATH"]
        sys.path.insert(0, str(ROOT))
        # Keep ownership of the listening socket and server thread. Windows venv
        # launchers can leave a child server alive when only the launcher is killed.
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            base = f"http://127.0.0.1:{port}"
            server = uvicorn.Server(uvicorn.Config("backend.main:app", log_level="warning"))
            thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
            thread.start()
            try:
                with httpx.Client(timeout=1) as connection:
                    for _ in range(100):
                        if not thread.is_alive():
                            raise RuntimeError("Temporary server failed to start.")
                        try:
                            if connection.get(base + "/api/health").status_code == 200:
                                break
                        except httpx.TransportError:
                            pass
                        time.sleep(0.1)
                    else:
                        raise RuntimeError("Temporary server did not become ready within 10 seconds.")
                    assert (test_dir / "browser-test.db").is_file()
                    assert connection.get(base + "/api/stats").json()["total_materials"] == 0
                result = subprocess.run(
                    [node, str(ROOT / "scripts" / checker), base],
                    cwd=ROOT, env=environment, timeout=150,
                )
                return result.returncode
            finally:
                server.should_exit = True
                thread.join(timeout=10)
                if thread.is_alive():
                    server.force_exit = True
                    thread.join(timeout=5)
                if thread.is_alive():
                    raise RuntimeError("Temporary server did not shut down cleanly.")


if __name__ == "__main__":
    sys.exit(main())
