# WORKPKG-QC2-probe — Bowei 倉庫現況定位（唯讀，2026-12-18）

## 1. 倉庫狀態
- 路徑：`/home/ubuntu/hwyuan/.upload-bowei`（隐藏目錄；頂層無 `upload-bowei/`）。remote=`git@github.com:HTTP404Not-Found/Bowei.git`。
- HEAD=`c00ac9d`＝origin/main（fetch 後無 ahead/behind）→ **PZ1 已 push 且已驗證**（`200dbdf` 全量同步＋`c00ac9d` 報告）。
- tracked：**3,035** 檔（PZ1 報告記 3,034，ls-files 實測 3,035）。untracked：僅 `docs/WORKPKG-QG1.md` 1 檔。
- 另有 `hwyuan-gitops/.git`（remote=hwyuan-gitops.git，HEAD `6d5b0fe`），與 Bowei 無直接關係。

## 2. HEAD 內容範圍
- 頂層：docs/、hwyuan-charts/、hwyuan-gitops/、hwyuan-infra/、hwyuan-operators/、hwyuan-portal/、hwyuan-site/、lab/、plan/、scripts/＋README.md、REBUILD.md、STATUS-MATRIX.md。
- Terraform：`hwyuan-infra/terraform/*`（ca-iam、dns、lab-cluster、lab-cluster-kvm 等，含 .tfvars.example）。lab/ tracked 1,252 檔。無 awsacademy 命名檔（README 述 AWS Academy Learner Lab 背景；lab/AWS_RESOURCES.md 在）。
- **部署文檔存在**：`REBUILD.md`（「在另一張 AWS 帳號從零重建」，含排除清單 §5）、`docs/INSTALL.md`、`docs/SECRETS-MANAGEMENT.md`、`docs/REBUILD-BX1.md`、`docs/DEPLOY-PIPELINE-AUDIT.md`。

## 3. 上次同步後新檔案（rsync dry-run，未真同步）
- 排除清單檔（cz1/pz1-rsync-excludes.txt）**已不存在**；按 PZ1 §1.2 重建 37 條（scratch `qc2-rsync-excludes.txt`）＋保護 filter（REBUILD.md、WORKPKG-CY2.md）。
- Dry-run 結果：**174 檔會新增/更新**（另 84 目錄項）。主要：docs/WORKPKG-QA1–QZ1 等新報告、portal backend/frontend 改動、charts 新 templates/tests、site status 檔、`.pytest_cache/`（可加排除）。
- ⚠️ 含 `lab/ki-git-local/.../kube-prometheus-stack/manifests.yaml`——CZ1/PZ1 兩次 recurrence 點（本機 Grafana base64 明碼會覆寫 REDACTED-BX1），下次同步前須先清掃。

## 4. 敏感檔（只列檔名）
- Repo tracked：僅 names 含 secret/cred/token 的 manifests 與 rke2-token-*.sh（SSM 腳本）——PZ1 11 類掃描已確認 benign；無 tfvars/tfstate/kubeconfig/pem/token.txt 入庫。
- 本機存在但未追蹤（30 檔，全被排除規則覆蓋）：lab/{operators-temp-password.txt, sy-temp-password.txt, tenant-token.txt, admin-token.txt, kubeconfig.yaml(+bak), .sg_id, cognito-test/{pw_fingerprint.txt, bi1_token.json, token_meta.json}, tls/*.key×2}、terraform {staging.tfvars, lab-control-asg.tfvars, ca-iam.tfvars, tfstate×4(+backup×2)}、portal backend dev.db、billing-worker billing-live.sqlite、venv 內 cacert.pem（benign）。
- 建議排除新增：`.pytest_cache/`。

## 5. 結論
仓库已同步至 PZ1（3,035 檔、已 push）；距上次同步累積 174 檔改動＋1 untracked 報告；第二帳號部署文檔（REBUILD.md＋INSTALL.md）已在 repo 內。下次同步前：清掃 Grafana base64 recurrence、補 .pytest_cache 排除、重建排除清單檔。