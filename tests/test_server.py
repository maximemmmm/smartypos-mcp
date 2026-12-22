"""Offline tests for the content server (no network): python -m pytest tests/"""
import asyncio, json, sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
server = pytest.importorskip("server", reason="needs mcp<2 (see requirements.txt)")

EXPECTED_TOOLS = {"about_smartypos", "syrve_features", "ai_capabilities", "compare_pos", "pricing",
                  "integrations", "guides_and_faq", "case_studies", "iiko_in_usa", "contact_and_demo"}


def call(name, args=None):
    res = asyncio.run(server.mcp.call_tool(name, args or {}))
    content = res if isinstance(res, list) else getattr(res, "content", res)
    return content[0].text


def test_data_files_are_valid_json():
    files = sorted((ROOT / "data").glob("*.json"))
    assert files
    for f in files:
        json.loads(f.read_text(encoding="utf-8"))


def test_tools_registered_and_read_only():
    tools = asyncio.run(server.mcp.list_tools())
    assert {t.name for t in tools} == EXPECTED_TOOLS
    for t in tools:
        assert t.annotations and t.annotations.readOnlyHint and not t.annotations.destructiveHint


@pytest.mark.parametrize("name", sorted(EXPECTED_TOOLS - {"compare_pos"}))
def test_tools_return_json(name):
    assert call(name)


@pytest.mark.parametrize("c", ["toast", "clover", "square", "spoton", "lightspeed", "touchbistro", "skytab", "nope"])
def test_compare_pos(c):
    assert call("compare_pos", {"competitor": c})


def test_pricing_tiers():
    txt = call("pricing")
    for tier in ("Counter", "Service", "Group"):
        assert tier in txt


def test_resources_and_prompt():
    uris = {str(r.uri) for r in asyncio.run(server.mcp.list_resources())}
    assert uris == {"smartypos://llms.txt", "smartypos://llms-full.txt"}
    assert "choose_restaurant_pos" in {p.name for p in asyncio.run(server.mcp.list_prompts())}


def test_build_app_without_stats(monkeypatch):
    monkeypatch.delenv("MCP_STATS", raising=False)
    assert server.build_app() is not None
