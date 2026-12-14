# Changelog: smartypos-mcp (public informational MCP server)

Times are US Eastern. Newest first.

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

## Backfill for 2026-11-18 and 2026-11-19 (added 2026-12-14 from git history)

Rollback for any entry: `git revert <commit>`, then `sudo systemctl restart smartypos-public-mcp`. A registry publication is not undone by a revert.

### 2026-11-19 ET
- 18:43: new `guides_and_faq` tool (summary of the Toast lawsuit allegations, guide and tool links, FAQ highlights); llms files refreshed. Commit `07fe17e`.
- 14:59: TouchBistro and SkyTab comparison pages and new alternatives links added to the data and llms files. Commit `efaca22`.

### 2026-11-18 ET
- 09:37: publishing instructions corrected (login flag); version 1.0.0 recorded as published to the official registry. Commit `b3d69c6`.
- 07:41: first release of the public read-only MCP server (Syrve / iiko USA). Commit `da0f39c` (initial import: do not revert as a whole).
