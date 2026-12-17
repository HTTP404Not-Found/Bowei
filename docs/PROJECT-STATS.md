# PROJECT-STATS — 全專案量化統計

> 產出日期：2026-12-16（Asia/Taipei）
> 統計根目錄：`/home/ubuntu/hwyuan/`
> 計數方式：`os.walk` / `find` + `wc -l`，排除 `.git`、`.venv`、`node_modules`、`__pycache__`、`.pytest_cache`、`dist`、`build`、`vendor`。

## 1. 總覽

| 指標 | 數值 | 算法說明 |
|---|---|---|
| 頂層目錄（repo/工作區）數 | 9 | `hwyuan-charts`、`hwyuan-gitops`、`hwyuan-infra`、`hwyuan-operators`、`hwyuan-portal`、`hwyuan-site`、`lab`、`scripts`、`docs` |
| 檔案總數 | 741 | 各目錄檔案數加總（排除上述快取目錄） |
| 五大類程式碼總行數 | 40,108 | py + go + yaml/yml + tf + md 行數加總 |

## 2. 各目錄檔案數與行數

| 目錄 | 檔案數 | py 行 | go 行 | yaml/yml 行 | tf 行 | md 行 |
|---|---|---|---|---|---|---|
| hwyuan-portal | 247 | 7,587 | 0 | 1,107 | 0 | 986 |
| hwyuan-operators | 123 | 7,001 | （見下） | 417 | 0 | 1,178 |
| hwyuan-gitops | 91 | 0 | 0 | 2,005 | 0 | 808 |
| docs | 80 | 0 | 0 | 0 | 0 | 8,226 |
| hwyuan-charts | 66 | 0 | 0 | 2,508 | 0 | 1,844 |
| hwyuan-site | 56 | 176 | 0 | 77 | 283 | 276 |
| lab | 38 | 64 | 0 | 607 | 0 | 1,093 |
| hwyuan-infra | 39 | 0 | 0 | 97 | 1,370 | 293 |
| scripts | 1 | 196 | 0 | 0 | 0 | 0 |
| **合計** | **741** | **15,024** | **1,909** | **6,818** | **1,653** | **14,704** |

- Go 行數（1,909）來自 `find . -name '*.go' -exec cat {} + | wc -l`：全專案僅 5 個 `.go` 檔（node-attestor 2、compose-converter 3），均在 `hwyuan-operators/` 下。
- 行數以「换行字元計」（`sum(1 for _ in fh)`），UTF-8 讀取、無法解碼的檔以 ignore 模式計。

## 3. 元件目錄數

| 類別 | 數值 | 明細 |
|---|---|---|
| operators 元件目錄 | 12 | node-attestor、billing-worker、tcp-gateway、node-broker、abuse-worker、compose-converter、compose-normalizer、app-reconciler、dispatch-engine、image-importer、docker-run-parser、image-inspector（另 `scripts/`、`manifests/`、`tests/` 為工具與共用目錄，不計元件） |
| Helm charts | 3 | generic-app、stack、tenant（`hwyuan-charts/charts/`） |
| Terraform infra 模組 | 9 | s3、sns、network、guardduty、cognito、rds、dedicated-node、eventbridge、ecr（`hwyuan-infra/terraform/modules/`，根 stack 為 `terraform/lab/`） |
| GitOps platform 目錄 | 16 | argocd、cluster-autoscaler、descheduler、external-dns、external-secrets、kube-prometheus-stack、kyverno、kyverno-policies、loki、opencost、runtimeclasses、system-upgrade-controller、traefik、usage-dashboard、validating-admission-policies、velero |
| Kyverno policy test 目錄 | 5 | dedicated-mutate、dedicated-validate、shared-pool-mutate、shared-pool-validate、tenant-images |

## 4. 測試數

引用 `docs/TEST-RUN-2026-12-16.md`（2026-12-16 全 repo 重跑，全部通過）：

| 層 | 結果 |
|---|---|
| Python（backend 148 + operators 九元件 207） | **355 passed / 0 failed** |
| Go（node-attestor 18 + compose-converter 11） | **29 passed / 0 failed** |
| Kyverno policy tests（5 目錄） | **20 passed / 0 failed** |
| Helm lint | 3 charts 全過；`helm template` examples 8 組（含 1 組預期負例 cycle.yaml） |

静态盤點（`grep -c "def test_"`，排除 `.venv`）：pytest 測試函式 394 個、Go `func Test` 29 個、測試檔 32 個。函式數 > 實際跑出的 passed 數，因部分測試使用 parametrize 計法不同；以 TEST-RUN 的 355+29 為準。

## 5. 文件數

| 範圍 | .md 數 |
|---|---|
| `docs/`（含 evaluations/ops/runbooks/windows/phase3/legal 子目錄） | 80 |
| 全專案 md 行數 | 14,704（見 §2） |

## 6. AWS 資源數

- **無法實測live資源**：本機 `aws sts get-caller-identity` 回 `InvalidClientTokenId`（無有效憑證），且 repo 內無 `.tfstate`，故無法盤點實際部署數量。
- 以 Terraform 宣告計（`grep -c '^resource "'`）：**49 個 resource 區塊**，分布在 `hwyuan-infra/terraform/`（modules ×9 + lab 根 stack）與 `hwyuan-site/terraform/`。
- 已知限制：Learner Lab 環境下 infra 根模組刻意不含任何 IAM 資源（見 `hwyuan-infra/STATUS-1.25.md`）。

## 7. 備註

- 本檔為唯讀統計產物，未修改任何程式碼。
- 所有數字可用 §1–§6 標註的指令重現；行數會隨 commit 變動，建議每次大版本後重跑。