"""Starts the server on a free local port and runs tests/e2e.py against it (no external network)."""
import os, socket, subprocess, sys, time, urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytest.importorskip("mcp.server.fastmcp", reason="needs mcp<2")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_local_server_end_to_end():
    port = free_port()
    env = {**os.environ, "MCP_HOST": "127.0.0.1", "MCP_PORT": str(port)}
    env.pop("MCP_STATS", None)
    p = subprocess.Popen([sys.executable, str(ROOT / "server.py")], cwd=ROOT, env=env,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                assert urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1).status == 200
                break
            except Exception:
                time.sleep(0.2)
        else:
            pytest.fail("server did not start")
        r = subprocess.run([sys.executable, str(ROOT / "tests/e2e.py"), f"http://127.0.0.1:{port}/mcp"],
                           capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stdout[-500:] + r.stderr[-500:]
        # unknown path and bad method must not leak internals
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/_stats", timeout=2)
            code = 200
        except urllib.error.HTTPError as e:
            code = e.code
        assert code == 404
    finally:
        p.terminate()
        p.wait(timeout=10)
