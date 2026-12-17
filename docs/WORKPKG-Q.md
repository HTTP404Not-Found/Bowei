# WORKPKG-Q — Phase 2 備份、升級、安全與營運強化：盤點與收尾

> 產生：2026-12-16｜依據：`docs/WORK-BREAKDOWN-REMAIN.md`「## Q」節（13 項、42h）
> 方法：① 盤點既有交付（gitops platform/、portal backend、docs/ops/、docs/evaluations/、Lab 叢集實際狀態）→ ② 範圍內小幅對齊修正 → ③ STATUS 對齊說明 → ④ 本文件逐項狀態。
> 範圍限制：僅寫 `hwyuan-gitops/platform/*`（小改）、`hwyuan-portal/backend`（未改 code、未碰測試）、本檔。未寫入任何金鑰。

## 一、盤點總覽

| # | 任務 | 狀態 | 既有交付（證據） | 缺口 |
|---|---|---|---|---|
| 1 | 2.1 Velero | 🟡 部分（骨架＋本次對齊） | `hwyuan-gitops/platform/velero/`（kustomization、namespace、schedule、restore-example、values）；`hwyuan-gitops/STATUS-PHASE2.md` §2.1 | 未 apply 到 Lab 叢集（無 velero namespace）；IRSA role ARN placeholder（Lab 不可建 IAM role）；租戶 namespace 還原演練未做 |
| 2 | 2.1a 租戶自助備份 | ⚪ 未開始 | 僅 `platform/velero/schedule.yaml` 預留 `hwyuan.uk/backup: "true"` labelSelector | 自助流程、配額、UI 全部未做 |
| 3 | 2.1b AWS Backup 跨帳號跨 Region | ⚪ 未開始（正式環境任務） | 無；`STATUS-PHASE2.md` 明示不在範圍 | 單帳號 Lab 做不了，標正式環境 |
| 4 | 2.2 system-upgrade-controller | 🟡 部分（骨架＋本次對齊） | `platform/system-upgrade-controller/`（plan-server、plan-agent、versions-configmap、values） | SUC 未安裝到叢集；CI 逐 minor 檢查與不可降版 gate 未實作；AMI 同步更新未做；server→agent 順序控制未實作 |
| 5 | 2.3 濫用防護進階 | ⚪ 未開始（有設計文件） | `docs/evaluations/phase2-remaining.md` §一；基線已存在：`docs/abuse-baseline.md`、backend `app/routers/abuse.py`（檢舉 API） | 手機 OTP、高風險映像清單、出網流量告警、CPU 滿載告警四項未實作；門檻依賴 2.22／2.26 數值 |
| 6 | 2.4 自訂網域綁定 | 🟡 部分（資料層骨架） | `platform/external-dns/`（kustomization、namespace、values） | 未 apply；blocked by B 包 DNS（Route 53 不確定）＋IRSA；ACM/NLB SNI、憑證配額未確認 |
| 7 | 2.5 租戶用量儀表板 | 🟡 部分（資料層骨架） | `platform/usage-dashboard/`（kustomization、namespace、queries-configmap：CPU／記憶體／流量 PromQL 樣板） | 前端顯示屬 portal（M 包）範疇；費用資料來源 placeholder（待 3.10／1.44）；流量指標名【推定】 |
| 8 | 2.6 docker-compose 進階＋CLI | ⚪ 未開始（有設計文件） | `docs/evaluations/phase2-remaining.md` §二 | 全部未實作 |
| 9 | 2.22 方案與配額模板 | 🟢 文件＋資料層完成 | `docs/ops/plans-and-quotas.md`（131 行，6 方案）；backend `data/plans.yaml`（task 2.22 資料層，含 quota／limits／埠數／映像上限）＋`app/services/plans_data.py`＋`tests/test_plans_data.py`（通過） | 價格與配額數值全【推定】待 3.10 成本模型與 benchmark；Windows 映像大小待 2.13／2.21 |
| 10 | 2.23 日誌與稽核保留 | 🟡 文件草稿 | `docs/ops/retention-policy.md`（101 行：Loki 30d、Flow Logs 90d、CloudTrail 90d/365d、audit_logs 365d） | 法規保存年限【待確認】；`platform/loki/` 僅 placeholder（保留設定未落地） |
| 11 | 2.24 帳號刪除與資料匯出 | 🟢 backend 已實作（有測試） | `app/routers/account.py`：`GET /v1/export`（apps＋settings JSON）、`DELETE /v1/tenants/me`（**不真刪**，回傳清理 task list＋寫 audit log；secret 只回 ref 不含明文）＋`tests/test_account.py`（通過）；文件 `docs/ops/account-deletion.md` | 實際清理執行器（namespace／ECR／Secrets／DNS 銷毀 worker）未接線；冷靜期 30d【推定】 |
| 12 | 2.25 SLA、支援與狀態頁 | 🟡 文件草稿 | `docs/ops/sla-and-status.md`（78 行：單控制節點不承諾 SLA；99.5%／99.9%【推定】；status.hwyuan.uk 構想） | SLA 數字與補償待確認；狀態頁 blocked by CloudFront（Lab 不可用） |
| 13 | 2.26 每租戶成本保護 | 🟢 backend 已實作（有測試）＋文件草稿 | `app/services/cost_guard.py`（出網流量／埠數／單月費用三類檢查 → ALLOW／PAUSE 決策＋通知）＋`app/services/suspension.py`（1.46 狀態機）＋`tests/test_cost_guard.py`、`tests/test_suspension.py`（通過）；文件 `docs/ops/cost-protection.md`（85 行） | 門檻【推定】；共享池 OpenCost 歸戶[待實測]（1.44 僅骨架 `platform/opencost/`）；AWS Budgets tag 權限未驗；異常暫停未接叢集實際執行 |

狀態圖例：🟢 完成（文件／資料層／後端＋測試）｜🟡 部分（骨架或草稿，未落地叢集）｜⚪ 未開始（可能已有設計文件）。

**統計**：🟢 3（2.22、2.24、2.26）｜🟡 5（2.1、2.2、2.4、2.5、2.23、2.25 中草稿類）｜⚪ 5（2.1a、2.1b、2.3、2.6 及 2.25 之狀態頁落地）。
精確計：🟢 3 項；🟡 6 項（2.1、2.2、2.4、2.5、2.23、2.25）；⚪ 4 項（2.1a、2.1b、2.3、2.6）。

## 二、本次盤點發現的事實（工具證據，2026-12-16）

1. **Lab 叢集實際狀態**（`kubectl get nodes`／`get ns`／`helm list -A`）：
   - 4 節點、RKE2 **v1.37.3+rke2r1**（1 控制＋3 agent，Age ~3h，疑似剛重建）。
   - **沒有** velero、system-upgrade、external-dns、opencost、loki、usage-dashboard namespace；helm 僅 RKE2 內建 chart；無 Argo CD CRD（1.1 未安裝）→ 所有 platform 骨架**皆未 apply**。
   - 節點標籤實測：control-plane 節點帶 `node-role.kubernetes.io/control-plane: "true"`（server plan selector 正確）；**agent 節點沒有任何 node-role 標籤**（原 agent plan 的 `worker: "true"` selector 會匹配 0 節點）。
2. **S3 bucket 實際名稱**（`aws s3 ls`，profile `hwyuan`、us-west-2）：
   - 存在的是 **`hwyuan-lab-artifacts-175827184138`**（2026-12-16 03:30 UTC 建立）。
   - WORK-BREAKDOWN-REMAIN.md Q 節所載 `hwyuan-lab-artifacts`（無後綴）**不存在**（`get-bucket-location` → NoSuchBucket）。該檔不在本包可寫範圍，未改；建議 owner 回填正確名稱。
3. **Backend 測試基線**（`pytest tests/ -q`，未改任何 code／測試）：**199 passed**, 1 warning（StarletteDeprecation），16.5s。含 `test_account.py`（2.24）、`test_plans_data.py`（2.22）、`test_cost_guard.py`／`test_suspension.py`（2.26／1.46）。
4. **既有文件交叉核對**：`docs/phase2-coverage.md`、`docs/STATUS-PHASE2-DOCS.md`、`hwyuan-gitops/STATUS-PHASE2.md` 與本盤點一致；唯 `STATUS-MATRIX.md` 第 143、166–170 行仍標 2.1／2.22–2.26「未開始」，**已過時**（該檔不在本包可寫範圍，未改；建議更新列見 §四）。

## 三、本次範圍內修正（小幅對齊，全部已驗證）

| 檔案 | 修正 | 依據 |
|---|---|---|
| `platform/velero/values.yaml` | bucket placeholder → `hwyuan-lab-artifacts-175827184138`；region `ap-northeast-1`【推定】→ `us-west-2`（2 處） | `aws s3 ls` 實測；`docs/INSTALL.md`（profile `hwyuan`、us-west-2） |
| `platform/system-upgrade-controller/versions-configmap.yaml` | `RKE2_VERSION` `v1.30.5+rke2r1`【推定】→ `v1.37.3+rke2r1` | `kubectl get nodes` 實測 |
| `platform/system-upgrade-controller/plan-server.yaml` | 版本鎖 2 處 → `v1.37.3+rke2r1`；selector 註解改「實測正確」 | 同上 |
| `platform/system-upgrade-controller/plan-agent.yaml` | 版本鎖 2 處 → `v1.37.3+rke2r1`；nodeSelector `matchLabels worker:"true"`（實測匹配 0 節點）→ `matchExpressions: control-plane DoesNotExist` | 同上＋`kubectl get nodes --show-labels` 實測 |

驗證（`yq`、`kubectl kustomize`，PATH=$HOME/.local/bin）：
```
yq：4/4 檔 OK（velero/values、versions-configmap、plan-server、plan-agent）
kubectl kustomize velero                     → 3 resources（與修正前一致）
kubectl kustomize system-upgrade-controller  → 4 resources（與修正前一致）
matchExpressions 渲染確認：control-plane / DoesNotExist 正確輸出
```
IRSA role ARN 仍為 placeholder 未填（Lab 不可建 IAM role；且全域規則不寫金鑰）。

## 四、STATUS 對齐說明（③）

- `hwyuan-gitops/STATUS-PHASE2.md`、`docs/STATUS-PHASE2-DOCS.md`、`docs/phase2-coverage.md`：與盤點一致，**無需改**（前两者不在本包可寫範圍；其內容已正確）。
- `hwyuan-gitops/STATUS-PHASE2.md` §2.2 所載「版本號 v1.30.5+rke2r1 為【推定】範例值」已由本次修正 supersede（manifests 已對齊 v1.37.3+rke2r1）；該檔本身未改，以本檔 §三為準。
- `STATUS-MATRIX.md` 過時列，建議 owner 更新為（本包未改該檔）：

| 任務 | 狀態 | 證據 |
|---|---|---|
| 2.1 Velero | 部分 | `platform/velero/` 骨架；values 已對齊實際 bucket／region；未 apply；IRSA blocked |
| 2.2 SUC | 部分 | `platform/system-upgrade-controller/` 骨架；版本鎖已對齊 v1.37.3+rke2r1；agent selector 已修；未安裝 |
| 2.22 方案與配額模板 | 部分（文件＋資料層） | `docs/ops/plans-and-quotas.md`＋backend `data/plans.yaml`、`plans_data.py`＋測試通過 |
| 2.23 日誌與稽核保留 | 部分（文件草稿） | `docs/ops/retention-policy.md`；法規年限待確認；loki placeholder |
| 2.24 帳號刪除與資料匯出 | 後端已實作 | `account.py` export＋deletion（不真刪）＋`test_account.py` 通過 |
| 2.25 SLA／狀態頁 | 部分（文件草稿） | `docs/ops/sla-and-status.md`；CloudFront blocked |
| 2.26 每租戶成本保護 | 後端已實作＋文件草稿 | `cost_guard.py`＋`suspension.py`＋測試通過；`docs/ops/cost-protection.md`；門檻待成本模型 |

## 五、未解決事項（移交）

1. **2.1 落地阻塞**：IRSA role 不可建（Lab）、不寫金鑰 → Velero 安裝需先決「憑證路徑」決策（節點 instance profile 是否具 S3 存取？pod-identity-webhook 自架 IRSA 可行性？）。S3 bucket 已存在（含後綴名）。還原演練（單租戶 namespace）隨 installation 一併做。
2. **2.1b** 標正式環境任務（單帳號 Lab 不可做）。
3. **2.4** blocked by B 包 DNS（Route 53 委派不確定）＋IRSA。
4. **2.2 SUC 收尾**：CI 逐 minor／不可降版 gate、AMI 同步、server→agent 順序控制（Argo CD Sync Wave 或 CI gate）未實作；SUC 本体未安裝。
5. **數值待定案**：方案價格與配額 benchmark（3.10）、法規保留年限（法務）、SLA 承諾與補償、成本保護門檻（CNI bandwidth 與 OpenCost 歸戶[待實測]、AWS Budgets tag 權限）。
6. **2.1a／2.3／2.6** 未開始（設計文件已備：`evaluations/phase2-remaining.md` §一、§二）。
7. **文件回填**：`WORK-BREAKDOWN-REMAIN.md` Q 節 bucket 名稱應更正為 `hwyuan-lab-artifacts-175827184138`；`STATUS-MATRIX.md` 過時列見 §四（两者皆不在本包可寫範圍）。
8. 本包未執行 git commit／push（repo 無 .git；如需版控請 owner 處理）。
