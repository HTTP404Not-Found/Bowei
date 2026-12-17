# TEST-RUN-final2 — 全測試重跑（2026-12-16 傍晚場，ES 工作包）

> 執行日期：2026-12-16（Asia/Taipei），執行時間 15:34–15:41
> 執行位置：`/home/ubuntu/hwyuan/`
> 工作包：ES（見 `docs/WORKPKG-ES.md`）
> 工具版本：Python 3.14.9（`hwyuan-portal/backend/.venv`）、Go 1.27.1 linux/arm64、Helm v4.3.3+gcd79a89（helm-unittest plugin 1.3.0）、Kyverno CLI v1.19.2
> 原則：只讀驗證＋執行測試，未修改任何 code 或測試；未刪除或搬移任何檔案；本場僅新增 `docs/TEST-RUN-final2.md` 與 `docs/WORKPKG-ES.md` 兩檔。
> 基準對照：`docs/TEST-RUN-final.md`（DC 場，15:05–15:10）；指令來源 `docs/VERIFY-ALL.md`。

## 總表（含全部 exit code）

| # | 標的 | 指令 | rc | 結果 | 通過／失敗 | 備註 |
|---|------|------|----|------|-----------|------|
| 1 | hwyuan-portal/backend | `.venv/bin/python -m pytest -q`（於 backend 目錄） | **0** | ✅ | **291 passed / 0 failed**（16.42s） | 與 DC 基準 291 一致。首跑曾見 5 個瞬態失敗，見下方「backend 瞬態失敗註記」；其後 3 次全量重跑＋1 次單檔重跑全過，且確認執行期間原始碼無變動 |
| 2 | operators/abuse-worker | `pytest -q` | **0** | ✅ | 50 / 0 | 與 DC 同 |
| 3 | operators/app-reconciler | `pytest -q` | **0** | ✅ | 14 / 0 | 與 DC 同 |
| 4 | operators/billing-worker | `pytest -q` | **0** | ✅ | 51 / 0 | 與 DC 同 |
| 5 | operators/compose-normalizer | `pytest -q` | **0** | ✅ | 30 / 0 | 與 DC 同 |
| 6 | operators/image-importer | `pytest -q` | **0** | ✅ | **105 / 0** | DC 基準 39；15:18 新增 SSRF 防護（`ssrf.py`、`egress_policy.py`、`test_ssrf.py` 等）帶入 +66 測試，全過 |
| 7 | operators/node-broker | `pytest -q` | **0** | ✅ | 38 / 0 | 與 DC 同 |
| 8 | operators/tcp-gateway | `pytest -q` | **0** | ✅ | 28 / 0 | 與 DC 同 |
| 9 | operators/dispatch-engine | `pytest -q` | **0** | ✅ | 52 / 0 | 與 DC 同 |
| 10 | operators/docker-run-parser | `pytest -q` | **0** | ✅ | 30 / 0 | 與 DC 同 |
| 11 | operators/plan-controller（附加，非 DC 基準組） | `pytest -q` | **0** | ✅ | 32 / 0 | DC 場未跑；本場「operators 全部」範圍一併執行 |
| 12 | operators/tenant-backup-api（附加） | `pytest -q` | **0** | ✅ | 47 / 0（1 warning） | 同上；其 `scripts/live_smoke.py` 15:28 有變動（非測試檔） |
| 13 | operators/image-inspector（附加） | `pytest -q` | **0** | ✅ | 57 / 0 | 同上 |
| 14 | operators（Go 兩套件） | `go test -count=1 -v ./node-attestor/... ./compose-converter/...` | **0** | ✅ | **47 PASS / 0 FAIL** | 與 DC 基準 47 一致（node-attestor 20、compose-converter 27）；15:05 後無 Go 檔變動 |
| 15 | charts/generic-app（helm unittest） | `helm unittest hwyuan-charts/charts/generic-app` | **0** | ✅ | **50 tests / 50 total，Snapshot 5/5** | 與 DC 同 |
| 16 | charts/stack（helm unittest） | `helm unittest hwyuan-charts/charts/stack` | **0** | ✅ | **26 tests / 26 total** | 與 DC 同 |
| 17 | charts/tenant（helm unittest） | `helm unittest hwyuan-charts/charts/tenant` | **0** | ✅ | **27 tests / 27 total** | DC 基準 21；15:26（測試檔 15:38:35 再版）EK 新增 `globalnetworkpolicy.yaml`、`limitrange.yaml` 等帶入 +6 測試，全過；15:40:51 重跑確認執行期間檔案無變動 |
| 18 | charts ×3（helm lint，附加） | `helm lint hwyuan-charts/charts/<c>` | **0** ×3 | ✅ | 3/3，0 failed | |
| 19 | charts examples（helm template，附加） | `helm template <chart> -f examples/<v>.yaml` ×7 | **0** ×7 | ✅ | 7 檔（manifests 6/1/2/3/3/14/5） | `stack/examples/cycle.yaml` rc=**1** 為**預期負例**（訊息含「偵測到循環依賴」），非缺陷 |
| 20 | gitops kyverno policy tests（DC 基準 5 目錄） | `kyverno test tests/<dir>/` | **0** ×5 | ✅ | **20 passed / 0 failed**（2+3+3+8+4） | 與 DC 基準一致。15:39–15:40 有另一工作包改 `tenant-images.yaml` 與測試檔，本場於 15:40:30 對最新版重跑確認全過 |
| 21 | kyverno tests/windows-validate（附加） | `kyverno test tests/windows-validate/` | **0** | ✅ | **6 passed / 0 failed** | 工作包 R 於 07:02 新增，DC 場與 VERIFY-ALL 清單均未含；本場一併執行 |
| 22 | kyverno tests/tenant-images-configured（附加，執行中新增） | `kyverno test tests/tenant-images-configured/` | **0** | ✅ | **5 passed / 0 failed** | 15:40 前後由另一工作包新建；本場收尾時執行，全過 |

## 彙總數字

- **Python（DC 可比口徑）：689 passed / 0 failed**（backend 291 ＋ operators 九元件 398＝50+14+51+30+105+38+28+52+30）。DC 基準 623；差異全部來自 image-importer 的 SSRF 新測試（+66），無任何失敗。
- **Python（含附加三元件）：825 passed / 0 failed**（另加 plan-controller 32、tenant-backup-api 47、image-inspector 57）。
- **Go：47 PASS / 0 FAIL**，與基準一致。
- **Helm unittest：103 tests 全過**（generic-app 50、stack 26、tenant 27），三 chart rc=0；DC 基準 97，tenant +6 屬 EK 新增功能測試。
- **Kyverno：基準 5 目錄 20 passed / 0 failed**（與 DC 一致）；含附加目錄共 **7 目錄 31 passed / 0 failed**（windows-validate 6、tenant-images-configured 5）。
- **helm lint 3/3、template examples 7/7 rc=0**（cycle.yaml 負例 rc=1 為預期）。

## 與 DC 基準（TEST-RUN-final.md，15:05）對照

| 項目 | DC 場 | 本場 | 變化原因 |
|------|--------|------|----------|
| backend pytest | 291 | 291 | 無變化（15:33–15:36 有原始碼改動但未增減測試數，詳見下方註記） |
| operators Python（九元件） | 332 | 398 | image-importer SSRF 工作包 +66（全過） |
| Go test | 47 | 47 | 無變化 |
| helm unittest | 97 | 103 | tenant chart EK 新增 globalnetworkpolicy 等 +6（全過） |
| kyverno（基準 5 目錄） | 20 | 20 | 無變化；另有兩個附加目錄 11 tests 全過 |

## 15:05 後（DC 場之後）的變動盤點

以檔案 mtime 盤點（15:05–15:41）：

1. **image-importer（15:18）**：`tests/test_ssrf.py`、`image_importer/ssrf.py`、`egress_policy.py`、`crane.py`、`paths.py`、`planner.py`、`__init__.py` → 測試 39→105，全過。
2. **tenant chart（15:26，測試檔 15:38:35 再版）**：`templates/globalnetworkpolicy.yaml`（新）、`templates/limitrange.yaml`、`templates/_helpers.tpl`、`values.yaml`、`tests/tenant_test.yaml` → unittest 21→27，全過。
3. **backend（15:33:17–15:36:28）**：`app/schemas.py`、`app/models.py`、`app/services/route53.py`、`alembic/versions/d4e5f6a1540b_nodes_usage_and_rebalance_state_1_54.py` → 測試數不變（291），全過。
4. **tenant-backup-api（15:28）**：`scripts/live_smoke.py`（腳本，非測試檔）。
5. **gitops platform/*（15:05 後）**：kyverno、traefik、traefik-security、traefik-admin、velero、loki、argocd、external-secrets、kube-prometheus-stack、ecr-secret-refresh 等目錄的 kustomization／namespace／manifest 多處改動 → **不在 ES 範圍**（kustomize build 屬 VERIFY-ALL §5，DC 場亦未跑），如需請另行派包。
6. **kyverno tenant-images（15:39:22 policy、15:40:03 測試檔、15:40 前後新建 tests/tenant-images-configured/）**：另一工作包執行期間仍在編輯；本場已於 15:40:30–15:40:51 對最新版重跑，tenant-images 4/4、tenant-images-configured 5/5 全過，且重跑期間 mtime 無進一步變動。

## backend 瞬態失敗註記

- 首跑（約 15:34–15:35）：`5 failed / 286 passed`，5 個失敗全部集中在 `tests/test_builds_wpv.py`（fastapi exceptions）。
- 同時段另一工作包正在改 backend 原始碼：`models.py` 15:36:28 重寫、`schemas.py`／`route53.py`／alembic migration 15:33 落盤 → 首跑落在併發編輯窗口內。
- 其後：單跑 `test_builds_wpv.py` 6/6 過；全量重跑 ×3 均 **291 passed / 0 failed（rc=0）**；最後一次全量重跑前後核對 `models.py`、`schemas.py` mtime 未變（15:36:28／15:33:19），確認結果反映穩定版程式碼。
- 判定：瞬態、非回歸。最終確認狀態 291/291 與 DC 基準一致。

## 未跑項目（超出 ES 範圍）

- `kubectl kustomize`（platform 15 目錄，VERIFY-ALL §5）：platform/* 15:05 後有多處改動，本場未驗證；如需請另行派包。
- `lab/smoke.sh`（§8）：需 Lab 環境可達，不在範圍。
- Terraform validate、link-check：不在 ES 任务書範圍（link-check 會改寫 `docs/LINK-CHECK.md`，違反本包「只寫兩份新檔」限制）。

## 結論

**無回歸。** pytest（backend 291＋operators 九元件 398，另附加三元件 136）、Go 47、helm unittest 103、helm lint 3/3、template examples 7/7、kyverno 基準 20（含附加目錄 31）全部 0 失敗，所有 step rc=0（唯一 rc=1 為 cycle.yaml 預期負例）。DC 場（15:05）之後 EK 等包的改動（image-importer SSRF、tenant chart globalnetworkpolicy、backend nodes/route53、tenant-images policy）均已被本場測試覆蓋並通過。唯一留意事項：執行期間仍有工作包在編輯 gitops platform 與 tenant-images（15:39–15:40），本場對其最新版重跑確認通過；platform kustomize build 不在本場範圍。