"""Consistency of manifests, versions and public prices: python -m pytest tests/test_consistency.py"""
import json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_server_json_version_matches_code():
    src = (ROOT / "server.py").read_text(encoding="utf-8")
    code = re.search(r'^VERSION = "([^"]+)"', src, re.M).group(1)
    assert json.loads((ROOT / "server.json").read_text())["version"] == code


def test_manifests_valid_and_point_to_mcp_endpoint():
    sj = json.loads((ROOT / "server.json").read_text())
    assert sj["remotes"][0]["url"] == "https://mcp.smartypos.us/mcp"
    json.loads((ROOT / "glama.json").read_text())
    assert "Dockerfile" in (ROOT / "smithery.yaml").read_text()


def test_readme_prices_match_data():
    prices = json.loads((ROOT / "data/pricing.json").read_text())["software_per_month"]
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for tier, v in prices.items():
        assert f"{tier} ${v['price']}" in readme, tier


def test_dockerfile_copies_runtime_files():
    df = (ROOT / "Dockerfile").read_text()
    for f in ("server.py", "mcp_stats.py", "stats_rules.json", "data"):
        assert f in df
    assert "USER " in df


def test_stats_rules_valid():
    r = json.loads((ROOT / "stats_rules.json").read_text(encoding="utf-8"))
    for k in ("bot", "probe", "client"):
        assert r[k] and all(isinstance(x, str) and x for x in r[k])


def test_llms_txt_prices_and_contacts_match_data():
    prices = json.loads((ROOT / "data/pricing.json").read_text())["software_per_month"]
    contact = json.loads((ROOT / "data/contact.json").read_text())
    for name in ("llms.txt", "llms-full.txt"):
        txt = (ROOT / "data" / name).read_text(encoding="utf-8")
        for tier, v in prices.items():
            assert f"${v['price']}" in txt, (name, tier)
        assert contact["email_general"] in txt, name
    full = (ROOT / "data/llms-full.txt").read_text(encoding="utf-8")
    assert contact["email_support"] in full and contact["email_partners"] in full
