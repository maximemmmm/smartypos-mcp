"""Edge cases: rules, SSE parsing, empty reports, public landing endpoints."""
import asyncio, json, sys, tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import mcp_stats as s


def test_load_rules_bad_or_missing_file_gives_empty_rules():
    with tempfile.TemporaryDirectory() as t:
        bad = Path(t) / "r.json"
        bad.write_text("{not json")
        for p in (bad, Path(t) / "missing.json"):
            assert s.load_rules(p) == {"bot": [], "probe": [], "client": []}


def test_classify_order_and_behavior():
    r = {"bot": ["crawler"], "probe": ["monitor"], "client": ["claude"]}
    assert s.classify(r, "Crawler/1", "claude", True) == "bot"      # bot wins over client
    assert s.classify(r, "x", "Claude", False) == "client"
    assert s.classify(r, "x", None, True) == "client"               # behavior: has real call
    assert s.classify(r, "x", None, False) == "probe"


def test_response_status_sse_json_and_error():
    sse = b'event: message\ndata: {"jsonrpc":"2.0","id":1,"result":{"isError":true}}\n\ndata: {"id":2,"result":{}}\n'
    assert s.response_status(sse) == {1: "error", 2: "ok"}
    assert s.response_status(b'{"id":"a","error":{"code":-1}}') == {"a": "error"}
    assert s.response_status(b"garbage") == {}


def test_parse_messages_variants():
    assert s.parse_messages(b"[1, {\"a\": 1}]") == [{"a": 1}]
    assert s.parse_messages(b"\xff\xfe") == []
    assert s.parse_messages(b"123") == []


def test_summarize_empty_and_report():
    with tempfile.TemporaryDirectory() as t:
        assert s.summarize(7, Path(t)) == {}
        assert s.format_report({}) == "нет данных"
        assert "нет данных" in s.weekly_line(Path(t))


server = pytest.importorskip("server", reason="needs mcp<2")


def get(path, accept="application/json"):
    sent = []
    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}
    async def send(m): sent.append(m)
    scope = {"type": "http", "path": path, "method": "GET", "query_string": b"", "client": ("8.8.8.8", 1),
             "headers": [(b"accept", accept.encode())]}
    asyncio.run(server.build_app()(scope, receive, send))
    body = b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")
    return sent[0]["status"], body


def test_landing_and_health():
    for path in ("/", "/mcp"):
        code, body = get(path)
        assert code == 200 and json.loads(body)["version"] == server.VERSION
    assert get("/healthz") == (200, b'{"ok":true}')


def test_landing_has_no_internal_data():
    _, body = get("/")
    low = body.decode().lower()
    assert "/home/" not in low and "openclaw" not in low and "token" not in low
