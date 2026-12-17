# GITIGNORE-NOTE — 2026-12-16

## 目的
為 6 個 repo 補上 `.gitignore`，避免 Terraform state、虛擬環境、
node_modules、密钥（kubeconfig、.env、憑證）等被誤提交。

## 處理方式
- **只新增或輕度追加，未刪除任何既有內容。**
- `hwyuan-site` 原已有 `.gitignore`（3 行：`tools/node_modules/`、
  `__pycache__/`、`.terraform/`），全數保留，僅在檔尾追加標準化規則。
- 其餘 5 個 repo 原本沒有 `.gitignore`，全部新建。

## 各 repo 結果（有效規則數＝非註解、非空行）
| Repo | 原有 .gitignore | 動作 | 有效行數 |
|---|---|---|---|
| hwyuan-infra | 無 | 新建 | 20 |
| hwyuan-gitops | 無 | 新建 | 18 |
| hwyuan-charts | 無 | 新建 | 16 |
| hwyuan-operators | 無 | 新建 | 21 |
| hwyuan-portal | 無 | 新建 | 16 |
| hwyuan-site | 有（3 行） | 尾部追加 | 22 |

## 通用規則內容
- **Terraform**：`.terraform/`、`*.tfstate`、`*.tfstate.*`、`*.tfvars`（`!*.tfvars.example` 保留範例檔）
- **Secrets／憑證**：`.env`、`.env.*`（保留 `.env.example`）、`kubeconfig*`、`*.pem`、`*.key`；gitops 另加 secrets.yaml（ignore 規則條目、非 repo 檔）
- **Python**：`.venv/`、`__pycache__/`、`*.pyc`
- **Node／前端**：`node_modules/`、`.next/`；portal 另加 `dist/`、`build/`
- **Go（operators）**：`bin/`、`vendor/`、`cover.out`、`*.test`
- **Helm（charts）**：`*.tgz`、`charts/*.lock`
- **編輯器／OS**：`.vscode/`、`.idea/`、`.DS_Store`

## 驗收
6 個 repo 皆存在 `.gitignore` 且有效行數 ≥ 8（实際 16–22 行）。