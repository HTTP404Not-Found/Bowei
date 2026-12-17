# TIMELINE：hwyuan-cloud-plan 建置時間線（2026-12-15 夜 ～ 12-16 早）

**日期**：2026-12-16（臺北）
**範圍**：本次建置（v0.11 計畫，166 項任務）從解壓、並行子代理分工、真實 AWS／RKE2 部署到多輪結案的完整過程。
**時間來源**：各交付檔的檔案時間戳（mtime）、`lab/IMAGES.md`（ECR push UTC 19:34＝臺北 12-16 03:34）、`lab/CLUSTER-STATUS.md`（06:35–06:38 觀測）及兩份結案報告記載；標「約」者為推定时间。
**事實來源**：`docs/結案報告-v2-2026-12-16.md`、`docs/結案報告-2026-12-16.md`、`lab/*.md`、`docs/kyverno-lab-notes.md`、`STATUS-MATRIX.md`。

---

## 時間線表

| 時間（12-16 臺北，標「約」為推定） | 事件 | 結果 |
|---|---|---|
| 12-15 夜（約 23:00 前後） | 主代理解壓 v0.11 計畫 zip，閱讀 166 項任務並分配工作 | 確立六個 repo＋docs＋lab 的分工結構 |
| 12-15 夜（約 23:00～01:00） | **第一波：10 個並行子代理**分頭建 hwyuan-infra／gitops／charts／operators／portal／site 的程式碼與 STATUS 文件 | 各 repo 骨架＋測試（backend 56、image-inspector 45 等）就緒 |
| 12-15 夜（約 01:00～03:00） | Terraform 撰寫＋AWS Learner Lab 前置盤點（0.20：機型 DryRun、權限探測） | _aws-preflight.md（外部暫存檔、無 repo 副本）：xlarge／GPU 被 `Pvoclabs2` policy explicit deny → 改用 t3.large；IRSA、CloudFront、自建 IAM role 記錄為 Lab 限制 |
| 03:17（約） | 第一批 lab 腳本落地：`worker-userdata.sh`、`teardown.sh` | 節點開機腳本與拆除腳本備妥（拆除腳本其後始终未執行） |
| 03:21–03:22（約） | `lab/k8s`（demo manifests）、`post-bootstrap.sh`、`lab-DEMO.md` 完成 | demo 工作負載（nginx×3、whoami×2）部署檔就緒；NODE_IPS 陣列硬編碼留為已知風險 |
| 03:22–03:26（約） | **EC2 ×4 開機（t3.large、Ubuntu 24.04、8 GiB gp3）**；userdata 執行 RKE2 安裝 | 坑①：IMDS 在 userdata 階段回空 → RKE2 `invalid node-external-ip` 卡死。修法：SSM Run Command 改節點 /etc/rke2/config.yaml（坑⑪：文件名稱誤用 `AWS-RunShellCommand`，正解 `AWS-RunShellScript`） |
| 03:26 | `docs/decisions.md`（26 項決策）與 `docs/STATUS.md`（runbooks 8 份）完成 | 決策草稿待使用者拍板；runbook 含 `[待實測]` 標記 |
| 03:30–03:31（約） | 共享資源建立並驗證：S3 `hwyuan-lab-artifacts-…`（03:30:28 實測列出）、ECR ×2、SNS、Cognito pool＋client、SG | `lab/AWS_RESOURCES.md`、`teardown-shared.sh` 落地；Cognito client 未開 `ALLOW_USER_PASSWORD_AUTH`（其後坑⑮） |
| 03:34 | ECR 鏡像推送完成（`imagePushedAt` 19:34:04／19:34:14 UTC） | `lab/IMAGES.md`：backend／frontend `latest` 為 **arm64**（本機建置）——其後成為坑③根源 |
| 03:44（約） | `lab/DEPLOY_STATE.md`、`control-userdata.sh` 落地；RKE2 控制節點初始化 | 坑②：kube-proxy hairpin——ClusterIP endpoint 指向公網 6443，canal init timeout、**全節點 NotReady**。修法：移除 `node-external-ip`（公網 IP 只留 `tls-san`）＋ restart rke2-server → 4 台轉 Ready |
| 03:44–04:30（約） | demo 工作負載部署＋外部 curl 驗收；ECR 平台不符處理 | 坑③：`latest` 為 arm64、節點全 amd64 → 交叉建置推 `lab-amd64`／`lab-slim`（Dockerfile 零 RUN）；坑④：qemu binfmt 損壞無法本機跑 amd64 → 改純交叉建置 |
| 04:37 | `lab/APPLY_STATE.md` 落地：4 公網 IP × 30080／30081 全 OK | 第一波部署驗收完成（12/12 NodePort 端點 200 之一部） |
| 04:52 | **結案報告 v1**（`docs/結案報告-2026-12-16.md`）：任務統計 完成 3／部分 64／未開始 97／本機無法 2（合計 166） | 第一波結案；判讀原則：未 push／未 apply 的骨架不算完成 |
| 05:45–05:49 | **第二波子代理（文件群）**：`CI.md`、legal ×5、evaluations ×6、ops ×5、phase3 初版、`abuse-baseline.md`（含 GuardDuty detector ENABLED＋EventBridge→SNS 規則） | 文件體系大幅擴張；`docs/STATUS-PHASE2-DOCS.md` 記錄 |
| 05:49 | `lab/COGNITO-TEST.md`：SRP 完整登入流程實測 | 坑⑮：一般密碼登入失败 → 改走 SRP（`srp_auth.py`）取得 AccessToken／IdToken／RefreshToken，JWKS 验章通過 |
| 05:51 | `lab/VAP-TEST.md`：4 組 VAP apply＋真实 RKE2 驗證 | 坑⑫：CEL 編譯錯誤 ×3（`flatMap` 不存在、字元語法、三元 overload）＋`securityContext.ports` 非 v1 欄位 → 修正版 CEL 以暫時性 VAP（tfix-*）實机驗証可拒絕違規 Pod，驗完刪除 |
| 05:59 | `lab/RDS-STATE.md`：RDS PostgreSQL `hwyuan-portal-db` **available**（postgres 18.3、db.t3.micro、Private） | SSM 實測 DNS 解析＋TCP 5432 連通；規格受 Lab 限制採小規格 |
| 06:04–06:05 | `lab/SITE-STATE.md`：site 部署上線（site-demo ns、ConfigMap 25 檔、NodePort 30082） | 坑⑤（DiskPressure 事故）：根碟僅 6.8–7.2G、大鏡像反覆 pull → eviction 惡性循環，site pod 被連續 evict → **replicas 2 降為 1**＋toleration 才稳定；外部 `/`、`/architecture.html`、assets 全 200、404 正確。坑⑭：ConfigMap 758KB 超過 last-applied 256KB 上限 → 全面改 `kubectl apply --server-side` |
| 06:22 | `lab/CHART-TEST.md`：generic-app chart 集群實測（cert-demo） | Deployment 2/2 Available、跨 2 worker、Service 200、HPA／PDB／IngressRoute／probe 全驗；**發現 2 個 chart bug**（hostname 含點被 APIServer 拒绝；example healthcheck 用 wget 而 nginx:latest 無 wget）——記錄未回寫 |
| 06:23 | `docs/ISOLATION-TEST.md`：租戶隔離探測（3.1）執行 | 坑⑥：Kyverno webhook 不穩（`no endpoints available`／502，並行安裝暫時狀態）＋全節點 DiskPressure → T1／T2／T3 **BLOCKED**（6 輪重試失敗）；誠實揭露屬環境阻塞非腳本缺陷 |
| 06:24–06:30 | `cost-model.md`、`EXPOSURE-SCAN.md`、`lab/IMG-COMPAT.md` | 映像相容性 4/5 實測（redis／postgres／busybox／memcached 曾 Running）；坑⑯：mongo:7 需 >1GB 額外磁盘 → `no space left on device`，判定為磁盘容量問題非不相容，如实記錄 |
| 06:32–06:33 | `README.md`、`docs/INDEX.md`、`phase0-baseline.md`、`IAC-STATE.md`、`demo-guide.md` 更新 | 入口文件與展示指南（URL 清單＋架構圖）就位 |
| 06:36–06:37 | `TEST-SUMMARY.md`、`REVIEW-2026-12-16.md`、`ARGOCD-BOOTSTRAP.md`、**結案報告 v2** | v2 取代 v1 之統計與事實（v1 保留）；記載第三輪增量與 16 項坑與修法 |
| 06:38 | `lab/CLUSTER-STATUS.md` 快照（06:35–06:38 多次觀測） | 集群抖動實錄：Evicted 887→1270、Running 26→17，img-compat 控制器持續重試；控制節點 DiskPressure 一度 True |
| 06:39–06:40 | `TEST-RUN-2026-12-16.md`、`QA-FIXES.md` | 測試重跑記錄與 QA 修正；坑⑦：`backend.yaml` env 語法錯誤（APP_ENV 缺 value、DATABASE_URL 重複鍵）→ 修正 |
| 06:41–06:43 | `smoke.sh`、`api-guide.md`、`kyverno-lab-notes.md`、`known-issues.md` | Kyverno 实验笔记沉澱；坑⑧：CLI v1.20 移除 legacy `kyverno.io/v1` → 改用 **v1.19.2** |
| 06:43–06:44 | `STATUS-MATRIX.md` 第二輪回填；`evaluations/payment-provider.md`、`phase3/image-compat-plan.md` | 任務矩陣與第二波文件同步 |
| 06:46–06:50 | **第三波子代理（收尾群）**：`link-check.py`＋`LINK-CHECK.md`、`phase1-coverage.md`、`DATA-MODEL.md`、`NEXT-ACTIONS.md`、`faq.md`、`glossary.md`、`risks-status.md`、`SECURITY-BASELINE.md`、`FRONTEND-ROUTES.md`、`WORK-BREAKDOWN-REMAIN.md`、`ADDING-AN-OPERATOR.md`、`COST-ESTIMATE-CURRENT.md`、`architecture-summary.md` | 全部文件收口；成本估算 ≈$0.36/hr ≈ $260/月（4×t3.large＋RDS） |
| （第二波同期，時間交錯） | 第三輪增量交付：Kyverno CLI 五目錄 **20/20**（坑⑨ mutate 斷言欄位改複數 `results[].patchedResources`；坑⑩ 政策 bug A／B／C 修正、tenant-images 改 CEL ValidatingPolicy）、backend 129 測試（SSE／preview／stacks API）、dispatch-engine 30、docker-run-parser 30、app-reconciler 14、abuse-worker 28、Phase 2 GitOps manifests（yq 17/17） | 政策與元件驗証從靜態升級；坑⑩修正前 dedicated-mutate 0/2、dedicated-validate 1/3 的失敗輸出留存於 `KYVERNO-CLI-TESTS.md` 對照 |
| 06:50 前後 | 建置收口：六 repo＋docs＋lab 全數就位；拆除腳本備妥**未執行**（待使用者確認） | 交付完成；殘留事項（chart bug 回寫、隔離探測重跑、根碟扩容、teardown）記錄於結案報告 v2 第 8／9 節 |

---

## 坑與修法速查（對應結案報告 v2 第 4 節）

| # | 坑 | 修法 |
|---|---|---|
| 1 | IMDS userdata 階段回空 → `invalid node-external-ip` | SSM 改節點 /etc/rke2/config.yaml 移除該欄位＋restart rke2-server |
| 2 | kube-proxy hairpin → 全節點 NotReady | 公網 IP 只放 `tls-san` |
| 3 | ECR `latest` 為 arm64、節點 amd64 | 交叉建置推 `lab-amd64`／`lab-slim` |
| 4 | qemu binfmt 損壞 | 改純交叉建置 |
| 5 | DiskPressure 事故（根碟 8GiB 過小） | `crictl rmi --prune`×4＋frontend 改 standalone＋site replicas 降 1 |
| 6 | Kyverno webhook no endpoints／502 | 並行部署暫時狀態；apply 失敗不中斷、下輪重試 |
| 7 | backend.yaml env 語法錯誤 | 修正 value 與重複鍵 |
| 8 | Kyverno CLI v1.20 不相容 legacy API | 改用 v1.19.2 |
| 9 | mutate 斷言欄位錯誤 | 改複數 `results[].patchedResources` |
| 10 | Kyverno 政策 bug A／B／C | 修正 A／B／C；tenant-images 改 CEL ValidatingPolicy → 20/20 |
| 11 | SSM 文件名稱錯誤 | `AWS-RunShellScript`（非 `AWS-RunShellCommand`） |
| 12 | VAP CEL 編譯錯誤 ×3 | 修正版 CEL 以暫時性 VAP 實机验証後刪除 |
| 13 | generic-app chart bug ×2 | hostname 臨時規避（render 後刪行）、wget 改 `curl -fsS`；待回寫 |
| 14 | ConfigMap 758KB 超 256KB 上限 | 改 `kubectl apply --server-side` |
| 15 | Cognito 密碼 flow 未啟用 | 改走 SRP 成功取 token |
| 16 | mongo:7 磁盘不足 | 判定非映像不相容，如实記錄 |

> 本檔未寫入任何金鑰、密碼或權杖；RDS master 密碼由 AWS 管理、RKE2 join token 以 [REDACTED] 表示。