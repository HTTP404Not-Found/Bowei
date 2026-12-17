# CI Workflow 總覽（任務 0.10 及各 repo CI）

> 本文件列出 hwyuan 各 repo 的 GitHub Actions workflow、對應任務與假設。
> 全部為「純寫檔」狀態：未 commit、未 push、未在 GitHub 上實際執行過。

## Workflow 清單

| Repo | Workflow 檔 | 觸發 | 內容 | 對應任務 |
|---|---|---|---|---|
| hwyuan-infra | `.github/workflows/terraform.yml` | PR（terraform/**）、push main | PR：`terraform fmt -check -recursive`、`init -backend=false`、`validate`、tflint（`continue-on-error: true`，失敗不阻擋只標記）、plan placeholder；push main：`apply`，綁 `environment: production` 需人工審核 | 0.10 |
| hwyuan-charts | `.github/workflows/helm.yml` | PR／push main（charts/**） | matrix（generic-app/tenant/stack）：`helm lint --strict`、`helm template`（default values + 各 `examples/*.yaml`） | Helm chart CI |
| hwyuan-portal | `.github/workflows/ci.yml` | PR／push main（backend/**、frontend/**） | backend：Python 3.12、`pip install -e ".[dev]"`、`pytest`；frontend：Node 20、`npm ci`、`npm run build` | Portal CI |
| hwyuan-gitops | `.github/workflows/validate.yml` | PR／push main | 1) yq 逐一解析所有 YAML；2) `kubectl kustomize`（僅當存在 kustomization.yaml，否則跳過）；3) `kyverno` job：Kyverno CLI **v1.20.0** 跑 `policies/kyverno/tests/` 的 7 個非 legacy 目錄（45 斷言）；4) `kyverno-legacy` job（過渡期）：CLI **v1.19.2** 跑 legacy `kyverno.io/v1` 4 目錄（16 斷言）。雙版本合計 61/61，見 WORKPKG-LO | GitOps 驗證 CI |
| hwyuan-operators | `.github/workflows/tests.yml` | PR／push main | Python matrix（billing-worker、tcp-gateway、node-broker、compose-normalizer）跑 `pytest tests/`；Go：`go vet ./...` + `go test ./...`（同一 module，含 node-attestor、compose-converter） | Operators 測試 CI |
| hwyuan-operators | `.github/workflows/isolation-test.yml` | 排程每日 16:30 UTC（00:30 CST）＋workflow_dispatch | 3.1 每日租戶隔離測試；`runs-on: [self-hosted, linux]`（需 kubeconfig，留本機 `lab/kubeconfig.yaml`；未註冊 runner 時 job pending 為預期行為） | 3.1 |
| hwyuan-operators | `.github/workflows/security-admission-test.yml` | 排程每日 16:45 UTC（00:45 CST）＋workflow_dispatch | 補 isolation-test「未測」三項 DoD：T4 偽造節點（VAP `system-nodes-create-only`）、T5 受限標籤／欄位竄改（VAP `tenant-host-isolation`、`tenant-runtimeclass-and-nodes`、`tenant-kata-annotations-and-svc`）、T6 VXLAN 偽造；self-hosted；只建／刪 `test-security-*` namespace | 3.1 延伸 |
| hwyuan-operators | `.github/workflows/exposure-scan.yml` | 排程每日 17:00 UTC（01:00 CST）＋workflow_dispatch | 3.1a 每日 TCP 埠連通性掃描；託管 runner（ubuntu-latest）不需 kubeconfig；託管 runner 出口 IP 不在 SG 6443/9345 允許清單 `140.245.120.154/32` 內 | 3.1a |
| hwyuan-site | `.github/workflows/deploy.yml` | （既有，來自 zip） | 既有部署 workflow，本次未修改 | — |

## 任務 0.10（Terraform CI）DoD 對照

- ✅ PR 自動跑 `terraform fmt -check` / `validate`（`init -backend=false`）／tflint（可選，失敗不阻擋）→ `check` job
- ⚠️ PR 自動跑 plan 並留言 → 僅做 **placeholder**：repo 目前無 AWS 認證與 remote backend 設定，無法實際 plan；plan 留言需另接 GitHub App／第三方 action（如 terraform-plan-comment）。已在 workflow 內以註解标明。
- ✅ merge（push main）後 apply 需環境審核 → `apply` job 設 `environment: production`，需先在 repo Settings → Environments 設定 required reviewers。

## 主要假設（【推定】，與實際不符時以實際為準）

1. **Terraform**：工作目錄為 `terraform/lab`（`main.tf` 所在處）；版本採 `1.9.x`（未見 `.terraform-version` 檔，以 `versions.tf` 內容為準，若 pinned 版本不同請調整）。AWS 認證、backend、plan 留言皆為 placeholder。
2. **Helm**：以 v3.16.2 執行；lint 假設 chart 可通過 `--strict`（若 examples 需要必填 values，lint 只跑 default values，template 才套 examples）。
3. **Portal backend**：`pyproject.toml` 聲明 `requires-python >=3.12`、dev extra 含 pytest；frontend 假設為 npm lockfile（`package-lock.json`）之 Next.js 專案，Node 20。
4. **GitOps**：Kyverno CLI 雙版本（WORKPKG-LO，2026-12-16）：主 `kyverno` job 用 **v1.20.0**（現行口徑，跑 7 個 CEL／新測試目錄）＋ `kyverno-legacy` job 用 **v1.19.2**（過渡期，跑 legacy `kyverno.io/v1` 4 目錄；v1.20 已移除 legacy 執行支援，無法載入）。owner 清理 legacy 政策後（WORKPKG-HE §4.6）可移除 `kyverno-legacy` job。kustomize 步驟對 repo 內所有含 `kustomization.yaml` 的目錄自動執行（`policies/kyverno`、`platform/*` 等），無任何 kustomization.yaml 時才跳過。
5. **Operators**：Python 各 service 以 `pytest tests/` 執行；`compose-normalizer` 的依賴安裝方式（pyproject/requirements）若缺漏需按其 STATUS.md 調整；Go module 根在 repo 頂層（`go.mod`、go 1.24）。
6. 所有 workflow 目前**未在任何 GitHub repo 上實際跑過**（本機無 push 權限／未初始化 git remote 之驗證）；YAML 已以 `python -c "yaml.safe_load(...)"` 驗證語法。〔WORKPKG-UA13 註（2026-12-17）：經 `gh repo view` 實測，GitHub 帳號 `HTTP404Not-Found` 下 **6 個 hwyuan-* repo 皆不存在**；本機 6 產品 repo 無 `.git`（count=0）；不能 push——原因與 BL-004（GitHub vs Gitea 平台歸屬矛盾，待 owner 裁決）書面化於 `decisions.md` §七.5〕
7. **Workflow 檔實際數量為 9 個**（2026-12-17 實測）：上表 6 repo 中 hwyuan-operators 實有 4 個（tests／isolation-test／security-admission-test／exposure-scan，後三者為每日排程，已補列）。

## 驗證方式

```bash
python3 - <<'EOF'
import yaml, glob
for f in sorted(glob.glob('/home/ubuntu/hwyuan/*/.github/workflows/*.yml')):
    yaml.safe_load(open(f))
    print('OK', f)
EOF
```

## UA13 驗證回填（WORKPKG-UA13，2026-12-17）

任務 0.10 之「檔案層」本機驗證結果（唯讀／本機指令，未 push、未在 GitHub 執行）：

| 驗證項 | 指令 | 結果 |
|---|---|---|
| YAML 語法 | `yaml.safe_load` 逐一解析 9 個 workflow | **9/9 OK**（`ok=9 fail=0`） |
| Terraform 格式 | `terraform fmt -check -recursive terraform/`（hwyuan-infra） | **exit 0**（無格式偏差） |
| Terraform 語法／參數 | `terraform validate`（`hwyuan-infra/terraform/lab`） | **`valid=true, errors=0`**（本機 Terraform；provider 快取存在） |
| yamllint（default profile） | `yamllint */.github/workflows/*.yml` | **1 PASS／8 FAIL**：僅 `hwyuan-portal/ci.yml` 通過；其餘 8 檔之 findings 全屬**風格級**——`line-length`（>80 欄，error 級）、`document-start`、`truthy`（`on:` 鍵之已知誤報）、`comments`（warning 級）。repo 內**無 `.yamllint` 設定檔**；GitHub Actions 未以 yamllint 為 gate → 非阻塞，列為 finding（修 workflow 檔超出「只動 docs」範圍，**待處理**） |

**0.10 DoD 對照結論**：check job 內容（fmt／validate）本機等價驗證通過；plan 維持 placeholder（無 AWS 認證／remote backend）；apply 綁 `environment: production` 需人工審核。**執行層（GitHub Actions 實際跑）阻塞於 0.7**（repo 不存在、不能 push，待 owner BL-004 裁決）與 **0.9 OIDC**（Learner Lab deny `iam:CreateRole`；替代＝LabRole／LabInstanceProfile，WORKPKG-RC3）。矩陣 0.7 列「yamllint 零錯誤」與本輪 default profile 實測不一致——本包不改矩陣，如實記錄於此與 `decisions.md` §七.6。
