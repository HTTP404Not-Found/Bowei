# 貢獻規範（CONTRIBUTING）

> 本文件適用於 `/home/ubuntu/hwyuan/` 工作區下所有 repo 與文件。
> 撰寫前請先讀：`README.md`、`STATUS-MATRIX.md`、`docs/INDEX.md`、`docs/CI.md`。

## 1. 分支（Branch）規則

- 主分支：`main`。禁止直接 force push 或直接在 `main` 上 commit（緊急除外，事後需補 PR）。
- 分支命名：`<type>/<kebab-case-描述>`，type 限用：
  - `feat/`：新功能（新 operator、新 chart、新頁面）
  - `fix/`：缺陷修復
  - `docs/`：文件（含 STATUS 更新）
  - `infra/`：Terraform / GitOps / 部署變更
  - `chore/`：重構、相依套件升級、CI 調整
- 範例：`feat/node-broker-retry`、`docs/status-phase2`、`fix/portal-cors`。
- 分支從最新的 `main` 切出；合併前 rebase 或 merge `main` 保持一致。

## 2. Commit 規則

- 格式：`<type>(<scope>): <subject>`，subject 用繁體中文或英文均可，一行講完重點。
  - type 同分支命名（feat/fix/docs/infra/chore）。
  - scope 建議用 repo 或元件名：`infra`、`gitops`、`charts`、`operators`、`portal`、`site`、`docs`、`lab`。
- 範例：`feat(portal): 後端新增租戶配额检查`、`docs(gitops): 更新 kyverno 政策測試結果`。
- 一個 commit 只做一件事；大改拆成數個可独立回滾的 commit。
- **禁止**把秘密寫進 commit：API key、kubeconfig token、password、`.env`  contents。
  - `lab/kubeconfig.yaml` 含 client token，權限 600，**永不提交**。
  - 提交前以 `git status` + `git diff --staged` 檢查；必要時跑 `docs/GITIGNORE-NOTE.md` 的規則確認 `.gitignore` 覆蓋。

## 3. PR 規則

- 一律透過 PR 合併，PR 標題格式同 commit subject。
- PR 描述必含：
  1. **變更摘要**：做了什麼、為什麼。
  2. **驗證方式**：本機跑過哪些指令、結果（貼實際輸出摘要，不可只寫「已測試」）。
  3. **STATUS 更新**：涉及的任務 id 與 `STATUS-MATRIX.md` / 各 repo `STATUS.md` 是否同步更新（見第 4 節）。
  4. **對外影響**：是否影響 Lab 資源、是否需要人工審核（如 `terraform apply` 綁 `environment: production`）。
- CI 必須全綠才可合併；`continue-on-error: true` 的檢查（如 tflint）失敗需在 PR 內說明原因。
-  reviewers 至少 1 人；涉及法遵條款（`docs/legal/`）或對外動作（如 PSL 申請、發公告）必須由使用者拍板，不可自行合併。
- 合併方式：squash merge 為預設，保持 `main` 線性歷史。

## 4. STATUS 文件更新規範

本工作區的核心制度：「**STATUS 寫部分即記部分；未 push／未 apply 的骨架不算完成**」。

- 每個 repo 根目錄有 `STATUS.md`（必要時另有 `VERIFY.md`），逐條對照 DoD；頂層 `STATUS-MATRIX.md` 是 166 項任務總覽。
- 變更任務狀態時，**同一次 PR 必須同步更新**：
  1. 該 repo 的 `STATUS.md`：狀態改為 完成／部分／未開始／本機無法，並在「依據」欄填入可查證的檔路徑或指令輸出。
  2. `STATUS-MATRIX.md` 對應列：狀態與備註同步，必要時更新統計表。
  3. 部署事實類變更（Lab 資源、apply 結果）：更新 `lab/DEPLOY_STATE.md`、`lab/APPLY_STATE.md`、`lab/AWS_RESOURCES.md`。
- 「部分完成」必須寫清楚：哪些 DoD 已做、哪些未做、卡在哪（例如缺憑證、需使用者確認）。
- 不可只用「已寫好程式碼」當完成依據；完成需附本機實際驗證證據（指令輸出、測試結果、唯讀 API 查詢）。
- 產生新文件時，加入 `docs/INDEX.md` 索引。

## 5. 測試要求

各 repo 的 CI 即最低測試標準（詳見 `docs/CI.md`）：

| Repo | 必跑測試 |
|---|---|
| hwyuan-infra | `terraform fmt -check -recursive`、`terraform init -backend=false` + `validate`；tflint 可選 |
| hwyuan-charts | `helm lint --strict`、`helm template`（default values ＋ 各 `examples/*.yaml`） |
| hwyuan-operators | Go：`go vet ./...` + `go test ./...`；Python：`pytest tests/`（billing-worker、tcp-gateway、node-broker、compose-normalizer） |
| hwyuan-portal | backend：Python 3.12 + `pytest`；frontend：Node 20 + `npm ci` + `npm run build` |
| hwyuan-gitops | yq 解析所有 YAML；`kubectl kustomize build`（如有 kustomization.yaml）；Kyverno CLI 跑 `policies/kyverno/tests/*/` |
| hwyuan-site | `python scripts/link-check.py`（或等效連結檢查） |

- 提交前在本機至少跑過上表對應測試，並在 PR 描述貼結果。
- 新功能需附新測試；修 bug 需先寫可重現的失敗測試再修（TDD 優先）。
- 政策類變更（Kyverno/VAP）必須附 CLI 實跑記錄（參照 `hwyuan-gitops/KYVERNO-CLI-TESTS.md` 格式）。

## 6. 程式碼風格

- **通用**：檔名用 kebab-case；註解與文件用繁體中文；不留除錯用的 `print`／`console.log`（除有意圖的日誌）。
- **Terraform**：`terraform fmt` 格式為唯一標準（CI 會 `fmt -check`）；模組參數需有 `description` 與 `type`；變數命名 snake_case；不寫死 account id / region 之外的機敏值，機敏值一律走 variable 或 Secrets Manager。
- **Go**：`gofmt` / `go vet` 通過為底線；error 需處理或明確標註忽略原因；元件結構參照 `hwyuan-operators/` 現有元件。
- **Python**：型別註解（`typing`）＋ `pytest`；格式化不強制特定工具，但不得與现有風格衝突。
- **YAML/Kubernetes**：2 空格縮排；manifest 必含 `labels`（app/component 等既有慣例）；映像引用一律用 ECR repo 路徑，不用 Docker Hub 公開映像。
- **前端**：遵循 repo 內 ESLint／既有 tsconfig 設定；元件命名 PascalCase。

## 7. 目錄慣例

| 路徑 | 用途 | 慣例 |
|---|---|---|
| `hwyuan-infra/` | Terraform | 模組放 `modules/<name>/`，環境配置放 `terraform/<env>/` |
| `hwyuan-gitops/` | Argo CD | `bootstrap/`（root-app）、`platform/`（平台元件）、`policies/`（Kyverno/VAP） |
| `hwyuan-charts/` | Helm | 每個 chart 一目錄：`tenant/`、`stack/`、`generic-app/`；附 `examples/` 與快照測試 |
| `hwyuan-operators/` | Go/Python 元件 | 每元件一子目錄，含 `STATUS.md`；共享測試放 `tests/` |
| `hwyuan-portal/` | portal | `backend/`（FastAPI + alembic migration）、`frontend/`（Next.js）、`deploy/` |
| `hwyuan-site/` | 靜態網站 | `site/`、`terraform/`、`diagrams/` |
| `docs/` | 文件 | 大寫命名為制度/狀態檔（STATUS.md、CI.md），小寫命名為指南（faq.md、glossary.md）；新檔需加入 `INDEX.md` |
| `lab/` | Lab 部署記錄 | 只放記錄與腳本；**含憑證的檔（kubeconfig）永不提交** |
| `scripts/` | 共用腳本 | 如 `link-check.py`；腳本開頭需有用途註解 |

- 不在 repo 根目錄散放暫存檔；暫存一律用工作區 scratch 目錄或已 gitignore 的路徑。
- 文件引用其他檔時用相對路徑，方便 repo 拆分後仍可讀。

## 8. 對外動作紅線

以下動作**不可**由貢獻者自行執行，需使用者明確確認：

- 任何對外發送（PSL 申請、公告、通知外部單位）。
- `terraform apply` 至非 Lab 環境、或任何會產生計費資源的操作。
- 修改法遵條款（`docs/legal/`）的實體內容（新增草稿可以，标注「待律師審閱」）。
- 推送含憑證、token、個資的任何檔案到任何遠端。

---

*本檔為文件，無 STATUS 任務對應；修改時直接更新本檔並同步 `docs/INDEX.md`（若尚未收錄）。*