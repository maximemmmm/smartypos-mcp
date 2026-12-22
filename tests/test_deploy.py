"""Static checks of deploy files (no nginx/systemd needed): python -m pytest tests/test_deploy.py"""
import re
from pathlib import Path

D = Path(__file__).resolve().parent.parent / "deploy"
unit = (D / "smartypos-public-mcp.service").read_text(encoding="utf-8")
loc = (D / "nginx-public-mcp-locations.conf").read_text(encoding="utf-8")
lim = (D / "public-mcp-limit.conf").read_text(encoding="utf-8")


def test_service_binds_loopback_and_hardened():
    assert "MCP_HOST=127.0.0.1" in unit
    for opt in ("NoNewPrivileges=true", "ProtectSystem=strict", "PrivateTmp=true"):
        assert opt in unit
    assert "User=root" not in unit and re.search(r"^User=\S+", unit, re.M)


def test_nginx_proxies_only_public_paths():
    locations = re.findall(r"location\s+=\s+(\S+)", loc)
    assert set(locations) == {"/mcp/", "/mcp", "/"}      # /_stats and /healthz are not exposed
    assert all("127.0.0.1" in u for u in re.findall(r"proxy_pass\s+(\S+);", loc))


def test_nginx_limits_and_sets_forwarded_for():
    assert "limit_req_zone" in lim and "zone=public_mcp" in lim
    assert loc.count("limit_req zone=public_mcp") >= 2
    assert "client_max_body_size 64k" in loc
    # X-Forwarded-For must be overwritten (not appended) so clients cannot spoof it
    assert "proxy_set_header X-Forwarded-For $remote_addr;" in loc
    assert "$proxy_add_x_forwarded_for" not in loc
