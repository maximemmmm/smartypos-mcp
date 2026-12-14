"""Тесты счётчика: python -m pytest tests/test_stats.py  (или python tests/test_stats.py)"""
import asyncio, json, os, sqlite3, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import mcp_stats as s


def run_req(mw, body: bytes, ua="x", ip="1.2.3.4", path="/mcp", method="POST"):
    sent = []
    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}
    async def send(m): sent.append(m)
    scope = {"type": "http", "path": path, "method": method, "headers": [(b"user-agent", ua.encode())], "client": (ip, 1)}
    asyncio.run(mw(scope, receive, send))
    return sent


def make(tmp, boom=False):
    seen = {}
    async def inner(scope, receive, send):
        m = await receive()
        seen["body"] = m["body"]
        if boom:
            raise RuntimeError("inner failed")
        try:
            j = json.loads(m["body"]); j = j[0] if isinstance(j, list) else j
        except Exception:
            j = {}
        res = {"jsonrpc": "2.0", "id": j.get("id"), "result": {"isError": j.get("params", {}).get("name") == "bad"}}
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": json.dumps(res).encode()})
    rec = s.Recorder(Path(tmp), tool_names=lambda: {"pricing", "bad"})
    return s.make_middleware(inner, rec), rec, seen


def drain(rec):
    for _ in range(100):
        if rec.q.empty():
            time.sleep(0.4); return
        time.sleep(0.05)


def rpc(method, params=None, id=1):
    return json.dumps({"jsonrpc": "2.0", "id": id, "method": method, "params": params or {}}).encode()


def test_flow_and_privacy():
    with tempfile.TemporaryDirectory() as t:
        mw, rec, seen = make(t)
        body = rpc("tools/call", {"name": "pricing", "arguments": {"secret": "SECRETVAL"}})
        out = run_req(mw, body, ua="Claude-User/1.0")
        assert seen["body"] == body and out[0]["status"] == 200   # тело дошло без изменений
        run_req(mw, rpc("initialize", {"clientInfo": {"name": "claude-ai", "version": "0.1"}, "protocolVersion": "2025-06-18"}), ua="Claude-User/1.0")
        run_req(mw, rpc("tools/call", {"name": "bad"}), ua="Claude-User/1.0")
        run_req(mw, rpc("tools/call", {"name": "evil\x00name"}), ua="Claude-User/1.0")
        run_req(mw, rpc("initialize", {"clientInfo": {"name": "x"}}), ua="mcpbeat/0.1", ip="9.9.9.9")
        run_req(mw, rpc("tools/call", {"name": "pricing"}), ua="mcpbeat/0.1", ip="9.9.9.9")      # бот с вызовом - не реальный
        run_req(mw, rpc("tools/list"), ua="curl/8", ip="8.8.8.8")                                    # проба по поведению
        run_req(mw, b"not json", ua="u" * 200, ip="7.7.7.7")
        drain(rec)
        raw = sqlite3.connect(Path(t) / "stats.db").execute("SELECT * FROM events").fetchall()
        dump = json.dumps(raw)
        assert "SECRETVAL" not in dump and "1.2.3.4" not in dump and "arguments" not in dump
        assert all(len(r[3]) <= 80 for r in raw)
        res = s.summarize(1, Path(t))
        o = list(res.values())[0]
        assert o["real_calls"] == 3 and o["real_calls_error"] == 1 and o["bot_calls"] == 1
        assert o["tools"].get("(unknown)") == 1 and o["tools"]["pricing"] == 1
        assert o["unique"] == {"bot": 1, "probe": 2, "client": 1}, o["unique"]
        assert "claude-ai 0.1" in o["client_info"]
        assert "реальных вызовов инструментов 3" in s.weekly_line(Path(t))
        assert "ИТОГО" in s.format_report(res)


def test_batch_and_failure_isolation():
    with tempfile.TemporaryDirectory() as t:
        mw, rec, _ = make(t)
        run_req(mw, json.dumps([json.loads(rpc("tools/list")), json.loads(rpc("tools/call", {"name": "pricing"}, id=2))]).encode())
        drain(rec)
        assert sqlite3.connect(Path(t) / "stats.db").execute("SELECT count(*) FROM events").fetchone()[0] == 2
        mw2, _, _ = make(t, boom=True)
        try:
            run_req(mw2, rpc("tools/list"))
            assert False
        except RuntimeError:
            pass  # ошибка самого сервера пробрасывается как раньше, счётчик её не маскирует
        rec.db = None  # сломанная БД не должна ронять запрос
        rec.put(("bad",))
        out = run_req(mw, rpc("tools/list")); assert out[0]["status"] == 200


def test_notification_and_oversize():
    with tempfile.TemporaryDirectory() as t:
        mw, rec, seen = make(t)
        n = json.dumps({"jsonrpc": "2.0", "method": "tools/call", "params": {"name": "pricing"}}).encode()
        run_req(mw, n, ua="zzz")                      # без id: не реальный вызов
        big = b" " * (s.MAX_BODY + 10) + rpc("tools/list")
        run_req(mw, big)                              # слишком большое тело: разбор пропущен, сервер получил тело
        drain(rec)
        o = list(s.summarize(1, Path(t)).values())[0]
        assert o["real_calls"] == 0 and o["by_class"]["client"] == 0, o
        assert len(seen["body"]) > s.MAX_BODY


def test_non_mcp_passthrough():
    with tempfile.TemporaryDirectory() as t:
        mw, rec, _ = make(t)
        run_req(mw, rpc("tools/list"), method="GET")
        assert rec.q.empty()


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f(); print("ok", n)
