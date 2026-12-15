"""Security tests: /_stats access control, file permissions, input handling: python -m pytest tests/test_security.py"""
import asyncio, os, stat, sys, tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import mcp_stats as s

server = pytest.importorskip("server", reason="needs mcp<2")


def get(path, client="127.0.0.1", headers=(), qs=b""):
    sent = []
    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}
    async def send(m): sent.append(m)
    scope = {"type": "http", "path": path, "method": "GET", "query_string": qs, "client": (client, 1),
             "headers": [(k.encode(), v.encode()) for k, v in headers]}
    asyncio.run(server.build_app()(scope, receive, send))
    return sent[0]["status"]


@pytest.fixture
def stats_dir(monkeypatch):
    with tempfile.TemporaryDirectory() as t:
        d = Path(t) / "st"
        d.mkdir()
        (d / "token").write_text("s3cret-token\n")
        monkeypatch.setenv("MCP_STATS_DIR", str(d))
        monkeypatch.delenv("MCP_STATS", raising=False)
        yield d


AUTH = [("authorization", "Bearer s3cret-token")]


def test_stats_ok_with_token(stats_dir):
    assert get("/_stats", headers=AUTH) == 200


@pytest.mark.parametrize("kw", [
    dict(),                                              # no token
    dict(headers=[("authorization", "Bearer wrong")]),
    dict(headers=[("authorization", "")]),
    dict(headers=AUTH, client="8.8.8.8"),                # not loopback
    dict(headers=AUTH + [("x-forwarded-for", "8.8.8.8")]),  # came through proxy
    dict(headers=AUTH, qs=b"days=abc"),                  # bad input -> no crash, no data
])
def test_stats_denied(stats_dir, kw):
    assert get("/_stats", **kw) == 404


def test_stats_disabled_without_token_file(stats_dir):
    (stats_dir / "token").unlink()
    assert get("/_stats", headers=AUTH) == 404


def test_recorder_files_private():
    with tempfile.TemporaryDirectory() as t:
        d = Path(t) / "new"
        s.Recorder(d)
        assert stat.S_IMODE(d.stat().st_mode) == 0o700
        assert stat.S_IMODE((d / "salt").stat().st_mode) == 0o600
        assert stat.S_IMODE((d / "stats.db").stat().st_mode) == 0o600


def test_salt_race_does_not_crash():
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        assert s._salt(d) == s._salt(d)


def test_clean_strips_control_chars_and_truncates():
    assert s._clean("a\nb\x00c" + "x" * 200, 10) == "abc" + "x" * 5
    assert "\n" not in s._clean("a\nb", 10)
