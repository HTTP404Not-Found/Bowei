# STATUS-CATALOG — tasks 1.34 / 1.35

日期：2026-12-16。範圍：`/home/ubuntu/hwyuan/hwyuan-portal/backend/`。
约束：只新增檔案，不改既有檔（另一子代理同時在改 backend）。

## 1.34 catalog：Docker Hub 搜尋與快取

| DoD 項目 | 狀態 | 說明 |
|---|---|---|
| Docker Hub 搜尋介面（HTTP GET search API） | ✅ | `app/services/dockerhub.py`：`DockerHubSearchClient.search()`，打 `https://hub.docker.com/v2/search/repositories`；client 可注入（protocol duck-typing，测试用 mock，不真连网） |
| 結果快取（記憶體 dict + TTL） | ✅ | `TTLCache`（query+limit 為 key，可注入時鐘）；命中時 `cached=True` |
| 速率限制 / 退避 | ✅ | 最小呼叫間隔（min_interval，單進程 sliding window）＋ 429/5xx 指數退避（含 jitter，sleep 可注入）；重試耗盡拋 `DockerHubUpstreamError` |
| 單元測試（mock client） | ✅ | `tests/test_catalog_templates.py`（快取命中、TTL 過期、429 退避、重試耗盡、結果正規化、min_interval 節流） |
| 接入 router | ✅ 已接線（WORKPKG-DW 2026-12-16 回填） | ~~`app/routers/catalog.py` 仍是 stub~~ → 本檔為「只新增不改既有檔」限制期的時點記錄；其後 router 已接線：`catalog.py` 116 行、3 端點、import `PostgresTTLCache`、`CATALOG_CACHE_BACKEND` 預設 postgres（見 `STATUS.md` 1.34 與 `docs/WORKPKG-AK.md`）。 |

## 1.35 catalog：精選範本

| DoD 項目 | 狀態 | 說明 |
|---|---|---|
| ≥ 30 個熱門映像範本 | ✅ | `data/templates.yaml`：36 筆 |
| 每筆含 name、image、ports、env、volume、persistent、plan、描述（繁中） | ✅ | schema 見 `app/services/templates_data.py`；資料庫類 persistent=true |
| 載入＋驗証＋查詢 | ✅ | `app/services/templates_data.py`：`load_templates()`、`TemplateCatalog.get(id)`、`.search(q, category=, plan=)`、`get_catalog()`；schema 錯誤拋 `TemplateSchemaError` |

## 範本清單（36 筆）

web：nginx、apache、httpd-alpine、traefik、caddy、tomcat、ghost、wordpress、joomla、drupal
資料庫：mysql、mariadb、postgres、mongodb、redis、memcached、elasticsearch、influxdb、cassandra
訊息/佇列/儲存：rabbitmq、kafka、minio
devops/監控：jenkins、gitea、gitlab-ce、sonarqube、grafana、prometheus、alertmanager、registry、vaultwarden
工具/其他：uptime-kuma、n8n、nextcloud、metabase、superset

> plan 值使用 `free` / `standard` / `pro`【推定】——`Plan` 模型只有 `code: str`，無 seed 檔可對照；接線時需與實際 plans 資料對齊。

## 測試

實際執行（2026-12-16）：

```
$ .venv/bin/python -m pytest tests/test_catalog_templates.py -q
14 passed, 1 warning in 1.50s

$ .venv/bin/python -m pytest tests/ -q
70 passed, 1 warning in 3.66s
```

## 已知事項 / 未解決

1. ~~`routers/catalog.py` 未接線（限制不改既有檔）。~~ → **已接線**（WORKPKG-DW 2026-12-16 回填；後續工作包已接，見 `STATUS.md` 1.34）。
2. `pyyaml` 已裝在 `.venv`（6.0.5）但不在 `requirements.txt`；因限制不改既有檔，未加入 → 部署前需補。
3. STATUS-MATRIX 標「Docker Hub 條款待確認」：本實作只用公開 search API（無認證、無批量拉取），仍建議法务確認。
4. DoD 原文（tasks.md 第 198–201 行）在本機找不到對應檔案，依任務描述執行。