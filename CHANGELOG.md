# Changelog: smartypos-mcp (public informational MCP server)

Times are US Eastern. Newest first.

## 2026-12-22 ET: drop committed `.coverage`
- What: removed the binary coverage database that was committed by mistake (public repo) and ignored it. No code change. Roll back: `git revert`.

## 2026-12-14 ET: tests, leak scan, README
- What: added `tests/test_server.py` (offline tests of tools, resources, prompt, data files) and `tests/test_no_leaks.py` (secret/private-key/private-IP scan of tracked files); README gained a Tests section and an English statistics section; Dockerfile now copies `mcp_stats.py` and `stats_rules.json` (the image previously lacked them, so the counter silently could not load). No server behavior change.
- Security audit (code, history, dependencies): stats directory and DB/salt files now 0700/0600 (they hold IP hashes and User-Agent); salt creation no longer fails if two processes start at once; Docker image runs as non-root; `pip-audit` clean; no secrets in files or history. New `tests/test_security.py` covers `/_stats` access control, file modes, input cleaning.
- CI: `.github/workflows/tests.yml` runs pytest and pip-audit on PRs (read-only permissions); `STATE.md` records decisions.
- `tests/test_consistency.py`: server.json version vs code, manifests, README prices vs data, Dockerfile contents, stats rules.
- llms.txt and llms-full.txt prices and contact emails are checked against data/*.json.
- `tests/test_local_e2e.py`: starts the server on a free local port and runs `tests/e2e.py` over HTTP (no external network); also checks `/_stats` is 404 without a token.
- `tests/test_deploy.py`: static checks of the systemd unit and nginx files (loopback bind, hardening, only /mcp and / exposed, rate limit, spoof-proof X-Forwarded-For).
- `tests/test_edges.py`: rules loading, classification order, SSE parsing, empty reports, landing and /healthz, no internal data on the landing page. Coverage of server.py and mcp_stats.py about 90%.
- `tests/test_no_leaks.py`: guards that removed brand names do not return and case studies link only to smartypos.us.
- Checked: 58 tests pass on mcp 1.x.
- Rollback: git revert the commit.

## 2026-12-14 ET: счётчик реальных вызовов (tools/call)
- Что: новый модуль `mcp_stats.py` считает JSON-RPC запросы к /mcp по дням: initialize (clientInfo), tools/list, tools/call (имя инструмента, ok/error, длительность), прочее. Класс клиента bot/probe/client по правилам `stats_rules.json` (User-Agent и clientInfo) и по поведению; «реальный вызов» = tools/call от клиента класса client. Хранится в SQLite `/var/lib/smartypos-mcp/stats.db` (вне git): IP только как хэш с солью, User-Agent до 80 символов, аргументы и ответы не сохраняются. Отчёт: `mcp-stats --days N` (`--json`, `--weekly`); JSON `GET /_stats` только с 127.0.0.1 и токеном из файла `/var/lib/smartypos-mcp/token`, снаружи nginx его не отдаёт. Ошибка счётчика не влияет на ответ. Ограничение: транспорт без сессий (stateless), поэтому клиент = хэш IP + User-Agent за день (клиенты за общим NAT с одним UA сливаются); tools/call без id и без подтверждённого ответа не считаются реальными. Включается флагом `MCP_STATS=1` в юните.
- Зачем: nginx не видит тело запроса и не отличает tools/call от проверок каталогов; владелец хочет видеть настоящих ИИ-клиентов.
- Включено на проде 2026-12-14 (MCP_STATS=1 в юните).
- Откат: в юните `MCP_STATS=0` + `sudo systemctl daemon-reload && sudo systemctl restart smartypos-public-mcp`; полностью: git revert коммита.

## 2026-11-24 ET: Redman brand names removed
- What: the Redman group and its venue names are replaced by "Restaurant group (3 restaurants: bar & grill, barbecue, deli), Russia" in case_studies, ai, features, README, tool description and llms files.
- Rollback: git revert the commit, then sudo systemctl restart smartypos-public-mcp.

## 2026-11-23 ET: restaurant names removed from the public data
- What: case studies, features, AI, integrations, README, tool description and llms files now use anonymized labels (concept, city, state) with the same numbers as smartypos.us. No restaurant names, no site URLs of clients. llms files copied from the site (webroot) after its 2026-11-23 update. Case study URLs point to the new anonymous pages.
- Why: owner request, same as the site.
- Rollback: git revert the commit, then sudo systemctl restart smartypos-public-mcp.
