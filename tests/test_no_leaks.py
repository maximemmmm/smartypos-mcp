"""Scan tracked files for secrets and private data before publishing: python -m pytest tests/test_no_leaks.py"""
import re, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SECRET_PATTERNS = {
    "private key block": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "AWS access key": r"AKIA[0-9A-Z]{16}",
    "GitHub token": r"gh[pousr]_[A-Za-z0-9]{30,}",
    "API key (sk-)": r"\bsk-[A-Za-z0-9_-]{20,}",
    "Slack token": r"xox[abprs]-[A-Za-z0-9-]{10,}",
    "Google API key": r"AIza[0-9A-Za-z_-]{35}",
    "hex secret literal": r"(?i)(secret|token|password|passwd|api[_-]?key)\s*[:=]\s*[\"']?[0-9a-f]{32,}",
    "credentials in URL": r"https?://[^/\s:@]+:[^/\s:@]+@",
}
# private IPv4 ranges (public docs must not expose internal hosts)
PRIVATE_IP = r"\b(10\.\d+\.\d+\.\d+|192\.168\.\d+\.\d+|172\.(1[6-9]|2\d|3[01])\.\d+\.\d+)\b"
FORBIDDEN_FILES = re.compile(r"(^|/)(\.env.*|.*\.pem|.*\.key|.*\.db|.*\.sqlite3?|token|private-key.*)$")


def tracked():
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [p for p in out.splitlines() if (ROOT / p).is_file()]


def test_no_secret_patterns():
    hits = []
    for p in tracked():
        if p == "tests/test_no_leaks.py":
            continue
        try:
            text = (ROOT / p).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for name, pat in SECRET_PATTERNS.items():
            if re.search(pat, text):
                hits.append((p, name))
        if re.search(PRIVATE_IP, text):
            hits.append((p, "private IP"))
    assert not hits, hits


def test_no_secret_files_tracked():
    assert not [p for p in tracked() if FORBIDDEN_FILES.search(p)]


def test_removed_brand_names_do_not_return():
    """Names removed from public data on 2026-11-23/24 (see CHANGELOG) must not reappear."""
    banned = ["redman"]
    skip = {"CHANGELOG.md", "STATE.md", "tests/test_no_leaks.py"}
    hits = []
    for p in tracked():
        if p in skip:
            continue
        try:
            low = (ROOT / p).read_text(encoding="utf-8").lower()
        except UnicodeDecodeError:
            continue
        hits += [(p, b) for b in banned if b in low]
    assert not hits, hits


def test_case_studies_have_no_client_site_urls():
    """Case studies may link only to smartypos.us pages, never to client sites."""
    import json
    txt = (ROOT / "data/case_studies.json").read_text(encoding="utf-8")
    hosts = set(re.findall(r"https?://([A-Za-z0-9.-]+)", txt))
    assert hosts <= {"smartypos.us", "www.smartypos.us"}, hosts
    json.loads(txt)
