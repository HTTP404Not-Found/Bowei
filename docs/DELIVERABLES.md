# DELIVERABLES — hwyuan 交付總覽（一頁入口）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 產生：2026-12-16（工作包【WORKPKG-EX】）；統計基準由【WORKPKG-GP】更新（2026-12-16，本頁同步第八版矩陣）。統計基準：`STATUS-MATRIX.md` 第八版（2026-12-16 15:52，【WORKPKG-ET】整合）；端點健康基準：`docs/FINAL-URLS.md`（2026-12-16 15:20–15:28 重測）。
> 規則：繁體中文臺灣用字；本頁不含金鑰；未刪除或搬移任何檔案。

## 一句話結論

**166 項任務：完成 21／部分 135／未開始 7／本機無法 3（合計 166）。** 第八版變化：0.23 由「未開始」改列「部分」（FF 實測 systemd enabled）。公網入口（console ALB＋WAF、admin Cognito 302、apps NLB＋萬用 DNS）與 NodePort 端點群全數健康 200（下表為 15:20–15:28 快照）；備份／DR、網路隔離 enforcement、Portal 全測試重跑均有真證據；最大未解為 Terraform state bucket（IAM explicit deny）與定價／法遵待拍板。

## 統計（第八版矩陣，166 項）

| 狀態 | 數量 | 代表項目 |
|---|---|---|
| 完成 | 21 | 0.26 控制節點資源保護、1.5 Traefik＋公網 NLB、1.7 萬用 DNS＋測試應用、1.9 監控堆疊、1.20 AppProject、1.43a/b/d 前端收尾、1.44 OpenCost、1.45 計費對帳、1.63 compose 部署頁、2.1 Velero、2.10 EFS |
| 部分 | 135 | 絕大多數任務有程式碼／文件／局部實測證據，剩集群端或拍板項 |
| 未開始 | 7 | 0.5 映像上游、0.6a PSL、1.13／1.13a／1.13b／1.14／1.15（Kata 系列，無 KVM 硬體，見 `docs/KATA-KVM-DECISION.md`）；0.23 已改列「部分」（FF 實測 systemd enabled） |
| 本機無法 | 3 | 0.9 GitHub OIDC、0.19 IAM 節點角色、1.2a 自架 IRSA（Lab 禁 iam:CreateRole） |

> 證據：`STATUS-MATRIX.md` §統計、§第八輪彙整；本頁同步紀錄：`docs/WORKPKG-GP.md`。

## 最重要完成項（對外可 demo）

| 端點 | 狀態 | 說明 |
|---|---|---|
| `https://console.hwyuan.uk/` | 🟢 200 | console ALB＋WAF＋ACM（TLS 有效至 2027-07-02），3 targets healthy |
| `https://admin.hwyuan.uk/` | 🟢 302 | 導向 Cognito 營運者池 OAuth（MFA TOTP），符合設計 |
| `https://whoami.apps.hwyuan.uk/` | 🟢 200 | 公網主鏈路：Traefik→NLB→Route 53 `*.apps` 萬用 ALIAS |
| `http://16.147.49.51:30090/`（任一節點 IP） | 🟢 200 | portal frontend（Next.js zh-Hant）；:30080 demo nginx、:30081 whoami、:30082 介紹網站 |
| 4 節點×4 NodePort＝16 組 | 🟢 全 200 | control 16.147.49.51／worker-1 54.184.57.55／worker-2 34.212.27.127／worker-3 44.243.159.68 |

> 註（GP）：15:59 起集群新增第 5 節點 `hwyuan-worker-kvm`（ip-172-31-6-23，GA／GG 觀測）；admin TG 已由 EO 修復（2/3 healthy）。本表維持 15:20–15:28 快照；公網 IP 隨 Lab session 浮動（BL-010）。

其他可展示成果：Velero backup 67/67＋跨 ns restore 實測（BS）、etcd S3 快照＋restore dry-run（BA／BQ）、GNP enforcement 實測推翻舊結論（BX／BZ）、全測試重跑 12 步驟 0 失敗（backend 291／operators 332／go 47／helm 97，DC）、API 文件 openapi 56 路徑 71 操作（FW；`api-reference.md` 待重生）、定價建議表（CV）。

> 證據：`docs/FINAL-URLS.md`、`docs/結案報告-v5-2026-12-16.md` §三。

## 最重要未解決（移交主 agent／使用者）

1. **Terraform state bucket（0.8）**：Learner Lab S3 全面 IAM explicit deny，3 次嘗試後依規則停手；需永久帳號環境（DG）。
2. **定價與方案未拍板**：`docs/pricing.md` 六方案全【推定】；plans.yaml price_cents 全 null（CV）。
3. **公網暴露追溯確認**：console ALB／apps NLB／DNS 切換是否構成 checklist §6 護欄項之「使用者確認」無正式記錄【不確定】，請追溯確認或指示回收（CL／結案報告 v5 §五.2）。
4. **高風險安全發現**：S7-1 image-importer SSRF 守衛已修（DO）；A9 XFF 第一值信任繞過限流仍待修（DO 僅產出建議、移交 CO；`backend/app/middleware.py:36-37`；BP，`docs/pentest/RESULTS.md`）。
5. **Lab 環境时效**：session 到期後公網 IP 會再變；CA 之 ALB authenticate-cognito rule 切換、集群端收尾需待環境恢復或迁移。
6. **法遵 4 份文件** v0.1-draft 待律師審閱、PSL（0.6a）待確認；SNS email 訂閱 PendingConfirmation 需手動確認。
7. **小缺口**：repo 根與 lab/ .gitignore 已補（DX）；RKE2-FINAL-DECISION §7 參數名已修（EL）；DR 腳本 3 處預設值錯誤仍未修（CC 已產出建議，超出其範圍）；`import.sh` 參數順序缺陷待修（GD，BL-068）。

> 證據：`docs/結案報告-v5-2026-12-16.md` §四／§五。

## 檔案在哪

| 內容 | 路徑 |
|---|---|
| 任務矩陣（166 項、七輪統計） | `STATUS-MATRIX.md` |
| 結案報告（最新 v5） | `docs/結案報告-v5-2026-12-16.md`（v1–v4 留作歷史） |
| 端點健康總表（demo 用） | `docs/FINAL-URLS.md` |
| 文件索引（全 repo 入口） | `docs/INDEX.md` |
| 工作包報告（全 repo 202 份，16:23 掃描快照） | `docs/WORKPKG-*.md`＋`hwyuan-gitops/docs/WORKPKG-*.md` |
| 集群／AWS 實測證據 | `lab/`（RECOVERY、ALB-TEST、CNI-TEST、GNP-TEST、EFS-TEST、DR-TEST、CHART-CLUSTER-TEST2 等） |
| 上線檢查表（31 項重盤） | `docs/phase3/launch-checklist.md`（CL） |
| 定價建議 | `docs/pricing.md`（CV） |
| API 文件 | `docs/api-reference.md`（DI） |
| 全測試重跑 | `docs/TEST-RUN-final.md`（DC） |
| 本頁更新紀錄（v8 同步） | `docs/WORKPKG-GP.md` |
