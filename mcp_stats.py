"""Счётчик реальных вызовов MCP (tools/call) для публичного сервера SmartyPOS.

Включается переменной MCP_STATS=1. Любая ошибка счётчика глотается: запрос обрабатывается как обычно.
Хранит только: день, хэш IP (с солью), User-Agent (80 символов), clientInfo, метод, имя инструмента,
статус, длительность. Аргументы вызовов и ответы НЕ хранятся.
"""
import hashlib
import json
import os
import queue
import secrets
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/New_York")
MAX_BODY = 65536          # как client_max_body_size в nginx
MAX_RESP = 4 * 1024 * 1024
RETAIN_DAYS = 400
RULES_FILE = Path(__file__).parent / "stats_rules.json"
SCHEMA = """
CREATE TABLE IF NOT EXISTS events(
  ts INTEGER, day TEXT, client TEXT, ua TEXT, method TEXT, tool TEXT, status TEXT,
  dur_ms INTEGER, cname TEXT, cver TEXT, proto TEXT);
CREATE INDEX IF NOT EXISTS ev_day ON events(day);
"""


def stats_dir() -> Path:
    return Path(os.environ.get("MCP_STATS_DIR") or "/var/lib/smartypos-mcp")


def day_of(ts: float) -> str:
    return datetime.fromtimestamp(ts, TZ).strftime("%Y-%m-%d")


def load_rules(path=RULES_FILE) -> dict:
    try:
        r = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        r = {}
    return {k: [s.lower() for s in r.get(k, [])] for k in ("bot", "probe", "client")}


def _salt(d: Path) -> bytes:
    f = d / "salt"
    if not f.exists():
        try:
            fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as h:
                h.write(secrets.token_hex(32))
        except FileExistsError:   # второй процесс создал соль одновременно
            pass
    return f.read_text().strip().encode()


def _private(d: Path):
    """Каталог 0700, файлы БД 0600: внутри хэши IP и User-Agent (персональные данные)."""
    try:
        os.chmod(d, 0o700)
        for n in ("stats.db", "stats.db-wal", "stats.db-shm", "salt"):
            if (d / n).exists():
                os.chmod(d / n, 0o600)
    except OSError:
        pass


def connect(d: Path, readonly=False):
    if readonly:
        c = sqlite3.connect(f"file:{d / 'stats.db'}?mode=ro", uri=True, timeout=5)
    else:
        c = sqlite3.connect(d / "stats.db", timeout=5, check_same_thread=False)
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript(SCHEMA)
    return c


class Recorder:
    def __init__(self, d: Path, tool_names=None):
        d.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.dir = d
        self.salt = _salt(d)
        self.tool_names = tool_names or (lambda: None)
        self.q = queue.Queue(maxsize=5000)
        self.db = connect(d)
        self.db.execute("DELETE FROM events WHERE ts < ?", (int(time.time()) - RETAIN_DAYS * 86400,))
        self.db.commit()
        _private(d)
        threading.Thread(target=self._run, daemon=True, name="mcp-stats").start()

    def hash_ip(self, ip: str) -> str:
        return hashlib.sha256(self.salt + (ip or "").encode()).hexdigest()[:16]

    def put(self, row):
        try:
            self.q.put_nowait(row)
        except Exception:
            pass

    def _run(self):
        last_prune = time.time()
        while True:
            row = self.q.get()
            try:
                if time.time() - last_prune > 86400:
                    last_prune = time.time()
                    self.db.execute("DELETE FROM events WHERE ts < ?", (int(last_prune) - RETAIN_DAYS * 86400,))
                self.db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?,?)", row)
                self.db.commit()
            except Exception:
                pass


def _clean(s, n):
    return "".join(ch for ch in str(s or "")[:n] if ch.isprintable())


def parse_messages(body: bytes):
    """-> список JSON-RPC сообщений (dict) из тела запроса; ошибка парсинга = []"""
    try:
        j = json.loads(body)
    except Exception:
        return []
    items = j if isinstance(j, list) else [j]
    return [m for m in items if isinstance(m, dict)]


def response_status(body: bytes):
    """-> {id: 'ok'|'error'} по JSON-ответу (json_response=True); SSE тоже разбираем построчно."""
    out = {}
    try:
        txt = body.decode("utf-8", "replace")
        chunks = [l[5:].strip() for l in txt.splitlines() if l.startswith("data:")] if txt.lstrip().startswith(("event:", "data:")) else [txt]
        for ch in chunks:
            try:
                j = json.loads(ch)
            except Exception:
                continue
            for m in (j if isinstance(j, list) else [j]):
                if isinstance(m, dict) and isinstance(m.get("id"), (int, str)):
                    bad = "error" in m or (isinstance(m.get("result"), dict) and m["result"].get("isError"))
                    out[m["id"]] = "error" if bad else "ok"
    except Exception:
        pass
    return out


def make_middleware(inner, rec: Recorder, ready_token=None):
    names = lambda: None
    try:
        names = rec.tool_names
    except Exception:
        pass

    async def app(scope, receive, send):
        if scope.get("type") != "http" or scope.get("path") != "/mcp" or scope.get("method") != "POST":
            return await inner(scope, receive, send)
        try:
            chunks, total, more = [], 0, True
            while more:
                m = await receive()
                if m["type"] != "http.request":
                    chunks.append(m)
                    break
                chunks.append(m)
                total += len(m.get("body", b""))
                more = m.get("more_body", False)
                if total > MAX_BODY:
                    break  # дальше читает сам сервер через orig(); не буферизуем
            idx = 0
            orig = receive

            async def replay():
                nonlocal idx
                if idx < len(chunks):
                    idx += 1
                    return chunks[idx - 1]
                return await orig()

            body = b"".join(c.get("body", b"") for c in chunks if c["type"] == "http.request")
            t0 = time.time()
            msgs = parse_messages(body) if total <= MAX_BODY else []
        except Exception:
            return await inner(scope, receive, send)

        buf, st = bytearray(), {"code": 0}
        want = any(m.get("method") == "tools/call" for m in msgs)

        async def send2(message):
            try:
                if message["type"] == "http.response.start":
                    st["code"] = message["status"]
                elif message["type"] == "http.response.body" and want and len(buf) < MAX_RESP:
                    buf.extend(message.get("body", b""))
            except Exception:
                pass
            await send(message)

        try:
            await inner(scope, replay, send2)
        finally:
            try:
                _record(rec, scope, msgs, st["code"], bytes(buf), t0, names)
            except Exception:
                pass

    return app


def _record(rec, scope, msgs, code, resp, t0, names):
    now = time.time()
    hdr = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope["headers"]}
    ip = (scope.get("client") or ("",))[0]
    ua = _clean(hdr.get("user-agent"), 80)
    cl = rec.hash_ip(ip)
    dur = int((now - t0) * 1000)
    sts = response_status(resp) if resp else {}
    known = None
    try:
        known = names()
    except Exception:
        pass
    if not msgs:
        rec.put((int(now), day_of(now), cl, ua, "(unparsed)", None, f"http{code}", dur, None, None, None))
        return
    for m in msgs:
        method = _clean(m.get("method") or "(response)", 40)
        tool = cname = cver = proto = None
        p = m.get("params") if isinstance(m.get("params"), dict) else {}
        if method == "tools/call":
            tool = _clean(p.get("name"), 60)
            if known is not None and tool not in known:
                tool = "(unknown)"
        elif method == "initialize":
            ci = p.get("clientInfo") if isinstance(p.get("clientInfo"), dict) else {}
            cname, cver = _clean(ci.get("name"), 60), _clean(ci.get("version"), 30)
            proto = _clean(p.get("protocolVersion"), 20)
        mid = m.get("id")
        okcode = 200 <= code < 300
        if method == "tools/call" and not isinstance(mid, (int, str)):
            method = "tools/call(notification)"   # без id сервер вызов не выполняет
            tool = None
        if not okcode:
            status = f"http{code}"
        elif method == "tools/call":
            status = sts.get(mid, "unknown")      # результат не подтверждён ответом
        else:
            status = "ok"
        rec.put((int(now), day_of(now), cl, ua, method, tool, status, dur, cname, cver, proto))


# ---------------- отчёт ----------------
def classify(rules, ua, cname, has_call):
    hay = f"{ua or ''} {cname or ''}".lower()
    for cls in ("bot", "probe", "client"):
        if any(p in hay for p in rules[cls]):
            return cls
    return "client" if has_call else "probe"


def summarize(days=7, d: Path = None, rules=None, now=None):
    d = d or stats_dir()
    rules = rules or load_rules()
    now = now or time.time()
    since = (datetime.fromtimestamp(now, TZ) - timedelta(days=days - 1)).strftime("%Y-%m-%d")
    out = {}
    if not (d / "stats.db").exists():
        return out
    c = connect(d, readonly=True)
    rows = c.execute("SELECT day,client,ua,method,tool,status,cname,cver FROM events WHERE day>=? ORDER BY ts", (since,)).fetchall()
    groups = {}
    for day, cl, ua, method, tool, status, cname, cver in rows:
        g = groups.setdefault((day, cl, ua), {"ev": [], "cname": None, "cver": None})
        g["ev"].append((method, tool, status))
        if cname:
            g["cname"], g["cver"] = cname, cver
    for (day, cl, ua), g in groups.items():
        has_call = any(m == "tools/call" and st in ("ok", "error") for m, _, st in g["ev"])
        cls = classify(rules, ua, g["cname"], has_call)
        o = out.setdefault(day, {"requests": 0, "by_class": {"bot": 0, "probe": 0, "client": 0}, "clients": {"bot": set(), "probe": set(), "client": set()},
                                 "real_calls": 0, "real_calls_error": 0, "bot_calls": 0, "initialize": 0, "tools_list": 0, "other_methods": 0,
                                 "tools": {}, "client_info": {}})
        o["clients"][cls].add(cl)
        for method, tool, status in g["ev"]:
            o["requests"] += 1
            o["by_class"][cls] += 1
            if method == "initialize":
                o["initialize"] += 1
            elif method == "tools/list":
                o["tools_list"] += 1
            elif method == "tools/call":
                if cls == "client":
                    o["real_calls"] += 1
                    o["real_calls_error"] += status == "error"
                    o["tools"][tool] = o["tools"].get(tool, 0) + 1
                else:
                    o["bot_calls"] += 1
            else:
                o["other_methods"] += 1
        if g["cname"]:
            k = f"{g['cname']} {g['cver'] or ''}".strip()
            o["client_info"][k] = o["client_info"].get(k, 0) + 1
    for o in out.values():
        o["unique"] = {k: len(v) for k, v in o.pop("clients").items()}
    return dict(sorted(out.items()))


def top(dct, n=5):
    return sorted(dct.items(), key=lambda x: -x[1])[:n]


def format_report(res) -> str:
    if not res:
        return "нет данных"
    lines = ["день        запросов  bot  probe client | уник.клиентов(real) | реальных tools/call (ошибок) | топ инструментов | топ clientInfo"]
    for day, o in res.items():
        lines.append(f"{day}  {o['requests']:>7}  {o['by_class']['bot']:>4} {o['by_class']['probe']:>5} {o['by_class']['client']:>6} | {o['unique']['client']:>4} | "
                     f"{o['real_calls']:>3} ({o['real_calls_error']}) | {', '.join(f'{k}:{v}' for k, v in top(o['tools'], 3)) or '-'} | "
                     f"{', '.join(f'{k}:{v}' for k, v in top(o['client_info'], 3)) or '-'}")
    tot = sum(o["real_calls"] for o in res.values())
    lines.append(f"ИТОГО реальных tools/call: {tot}; запросов: {sum(o['requests'] for o in res.values())}")
    return "\n".join(lines)


def weekly_line(d: Path = None, now=None) -> str:
    """Строка для еженедельного среза сайта (не подключена автоматически)."""
    res = summarize(7, d, now=now)
    if not res:
        return "MCP smartypos: нет данных счётчика"
    req = sum(o["requests"] for o in res.values())
    bots = sum(o["by_class"]["bot"] + o["by_class"]["probe"] for o in res.values())
    calls = sum(o["real_calls"] for o in res.values())
    uniq = max((o["unique"]["client"] for o in res.values()), default=0)
    tools = {}
    for o in res.values():
        for k, v in o["tools"].items():
            tools[k] = tools.get(k, 0) + v
    tp = ", ".join(f"{k} {v}" for k, v in top(tools, 3)) or "-"
    return f"MCP smartypos за 7 дн.: запросов {req} (боты/проверки {bots}), реальных вызовов инструментов {calls}, пик уникальных клиентов за день {uniq}, топ: {tp}"
