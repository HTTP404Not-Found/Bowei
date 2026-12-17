# docs/ 文件索引

> 範圍：`/home/ubuntu/hwyuan/docs/`。更新：2026-12-17（工作包 Z3 結案報告 v7 最終版：WORKPKG 區補收 UA13 註記之後全部平行產出 148 份（V／W／X／Y／Z 系列）＋gitops 新檔 NE＋結案報告區補收 v6／v7 兩列；WORKPKG 計數更正為 docs/ 411＋gitops 9＝全 repo 420；根目錄區補收 DEMO-WALKTHROUGH／DECISIONS-DEMO／PENDING-DECISIONS-AND-LAB-LIMITS）。前次更新：2026-12-16 17:36（工作包 KM 文件治理大包：WORKPKG 區補收 16:24 後全部新檔 FR／GL／GO／GQ／GS／GU–KN／KU 共 76 份＋gitops 新檔 IW／JP／JR＋KM 本檔；WORKPKG 計數更正為 docs/ 261＋gitops 8＝全 repo 269；pentest/ 區補收 test_auth_bypass.py／run_all.sh／exposure_probe.sh）。前次更新：2026-12-16 16:23（工作包 GP 文件治理：WORKPKG 區補收 CO／DY／EQ／ER／ET／GA／GB／GC／GD／GE／GF／GG／GH／GI／GK／GM／GN／GR＋GP 共 19 份；補收非 WORKPKG 新檔 8 份（含新增 owner-actions/ 區）；更正 WORKPKG 與根目錄計數；DELIVERABLES／BACKLOG／RKE2-FINAL-DECISION 狀態列同步）。前次更新：2026-12-16 16:10（工作包 GT 文件小修 bundle：WORKPKG 區補收 FB／FF／FJ–FZ／GT 共 19 份新檔；同步更正 `../lab/VELERO-TEST.md` CRD 計數 14→13 並為 `WORKPKG-EF.md` §三.5、`WORKPKG-DV.md` 未解事項加註，詳見 `WORKPKG-GT.md`）。前次更新：2026-12-16 15:45（工作包 FE 文件索引再更新：WORKPKG 區補收 CM 之後至 FD 及之後平行產出（BJ／BK／BP／BZ／CA–FD／GAPS 等），docs/ WORKPKG 共 144 份＋`../hwyuan-gitops/docs/` 5 份（新增 DL）＝全 repo 149 份；補收新檔 `DELIVERABLES.md`、`OWNER-ACTIONS.md`、`BACKLOG.md`、`FINAL-URLS.md`、`api-reference.md`、`pricing.md`、`cognito-google-federation.md`、`TEST-RUN-final.md`、`TEST-RUN-final2.md`、`結案報告-v5-2026-12-16.md`。再前次更新：工作包 CM，詳見 `WORKPKG-CM.md`、`WORKPKG-FE.md`）。
> 狀態以各檔案開頭標記與 `STATUS-MATRIX.md` 為準；本索引只做導航。

## 根目錄檔案（82 份，不含 WORKPKG 區；WORKPKG 另列於下）

### 入口、狀態與決策

| 檔案 | 內容 | 狀態 |
|---|---|---|
| `INDEX.md` | 本索引（docs/ 全部 `.md` 導航） | 導航文件 |
| `STATUS.md` | docs 範圍交付狀態（0.1、0.6、2.22–2.26、3.11） | 已更新；0.1 待使用者確認、runbook 待實測回填 |
| `STATUS-PHASE2-DOCS.md` | Phase 2 法遵與營運文件狀態（0.6、2.22–2.26） | 草稿完成，待律師／法務審閱 |
| `DEMO-WALKTHROUGH.md` | DEMO 操作手冊（X3，2026-12-17 實況版：URL 總表、後端真接線、Lab 維護、路徑 A／C、已知限制） | 最新（338 行） |
| `DECISIONS-DEMO.md` | Demo 決策紀錄（PD-1–PD-8＋A14，12-17 第二輪拍板） | 已拍板 |
| `PENDING-DECISIONS-AND-LAB-LIMITS.md` | 暫緩決策與 Lab 硬限制（v1.1，含 §C 待修安全問題） | 最新 |
| `decisions.md` | 開工參數決策表（26 項，任務 0.1） | 草稿；多項「待使用者確認」或【推定】，未拍板不算完成 |
| `DECISIONS-LOG.md` | 決策紀錄時間線（v1.0） | 由 decisions.md 整理 |
| `OPEN-QUESTIONS.md` | 待確認／待實測總表 | 彙整文件 |
| `NEXT-ACTIONS.md` | 後續行動計畫（依 known-issues、REVIEW 等） | 彙整文件 |
| `WORK-BREAKDOWN-REMAIN.md` | 剩餘任務工作分解（162 項、521 小時） | 彙整文件 |
| `TIMELINE.md` | hwyuan-cloud-plan 建置時間線 | 紀錄文件 |
| `PLAN-CHANGELOG.md` | 計畫文件變更史（v0.4 → v0.11） | 紀錄文件 |
| `PROJECT-STATS.md` | 全專案量化統計 | 統計文件 |
| `RKE2-FINAL-DECISION.md` | RKE2 定案文件（任務 0.3，工作包 C 產出） | 定案（文件層）；§7 參數名已修（EL）、§6 taint 現況已同步（FV）；`[待實測]` 項待回填 |
| `WORK-PACKAGE-PLAN.md` | 工作包總規劃（Wave 1–4 派工，166 項對照） | 規劃文件 |
| `WORK-PACKAGE-PLAN-APPENDIX.md` | 附錄：158 項工作包對照表 | 規劃文件 |
| `DELIVERABLES.md` | 交付總覽一頁（166 項統計＋端點健康，工作包 EX 產出） | 依第八版矩陣（GP 同步，21／135／7／3）；待拍板項見 OWNER-ACTIONS |
| `OWNER-ACTIONS.md` | 使用者待拍板清單（D1–D6 決策＋B1–B6 blockers，工作包 FD 產出） | v1.0；未拍板前相關文件維持【草稿】 |
| `BACKLOG.md` | 近 20 份 WORKPKG 未解決事項集中清單（工作包 EY 產出） | 彙整文件；GP 加 §五 結案標記（34 條 ✅／11 條 ◐） |
| `KATA-KVM-DECISION.md` | KATA-KVM-DECISION：任務 1.13–1.15 阻塞的最終決策文件 | 見該檔 |
| `RESOURCE-INVENTORY.md` | RESOURCE-INVENTORY — AWS 資源盤點與每小時成本估算（EZ 工作包） | 見該檔 |
| `git-strategy.md` | Git 初始化策略（BL-075） | 見該檔 |

### 架構、開發與上手

| 檔案 | 內容 | 狀態 |
|---|---|---|
| `architecture-summary.md` | 架構導讀（摘要版） | 摘要文件 |
| `api-guide.md` | hwyuan-portal API 使用指南（56 路徑、71 操作；含新增路由 curl 範例 28 條，工作包 FW 更新） | 由 openapi.json 整理 |
| `DATA-MODEL.md` | 資料模型（SQLAlchemy 2.0） | 對應 backend models.py |
| `FRONTEND-ROUTES.md` | 前端路由、畫面與 API 對照 | 實機目錄掃描 |
| `SCREENSHOT-GUIDE.md` | 前端截圖操作指南 | 操作指南 |
| `ADDING-AN-OPERATOR.md` | 新增 hwyuan-operators 元件步驟指南 | 開發指南 |
| `CONTRIBUTING.md` | 貢獻規範（工作區所有 repo 與文件） | 規範文件 |
| `INSTALL.md` | 新環境從零到可跑（快速上手） | 上手文件 |
| `ONBOARDING.md` | 新人上手路線圖 | 上手文件 |
| `demo-guide.md` | 平台展示指南（RKE2 4 節點 @ Learner Lab） | 展示文件 |
| `faq.md` | 常見問答 | 問答文件 |
| `glossary.md` | 術語對照表 | 術語文件 |
| `api-reference.md` | hwyuan-portal API 參考手冊（OpenAPI 3.1 dump，工作包 DI 產出；目前為 51 路徑／64 操作快照，待依最新 56 路徑重生，見 `WORKPKG-FW.md` 未解 1） | 由 openapi.json 整理 |
| `cognito-google-federation.md` | Cognito Google 聯合登入設計（0.18，工作包 CW 產出） | 僅設計＋步驟；未執行任何 AWS／Google 寫入 |
| `pricing.md` | 3.10 定價推算（成本→方案定價建議，工作包 CV 產出） | 價格皆【推定】；待使用者拍板 |

### 營運、安全與排障

| 檔案 | 內容 | 狀態 |
|---|---|---|
| `OPERATIONS-GUIDE.md` | 營運工作總覽入口（路由至 runbooks） | 總覽文件 |
| `ONCALL-CHEATSHEET.md` | 值班常用指令速查 | 速查文件 |
| `TROUBLESHOOTING.md` | Lab 常見問題排障 | 排障文件 |
| `KUBECONFIG-AND-ACCESS.md` | kubeconfig 取得／更新、SSM 用法、SG 規則變更 | 操作文件（不含金鑰） |
| `SECRETS-MANAGEMENT.md` | 金鑰／密鑰管理現況與規範 | 現況文件 |
| `SECURITY-BASELINE.md` | 安全控制基線（已落地事實） | 基線文件 |
| `abuse-baseline.md` | 濫用防護基線（任務 1.48/1.49） | 設計＋基線文件 |
| `kyverno-lab-notes.md` | Kyverno Lab 事故記錄（DiskPressure → webhook fail-closed） | 事故紀錄 |
| `known-issues.md` | 未解決事項總表（P0／P1／P2） | 彙整文件 |
| `lessons-learned.md` | 多子代理建置回顧（Lab／工具／流程坑） | 回顧文件 |
| `risks-status.md` | 風險緩解現況對照（R1–R25） | 對照文件 |
| `success-metrics-status.md` | 成功指標現況對照 | 對照文件 |
| `CI.md` | 各 repo GitHub Actions workflow 總覽（任務 0.10） | 純寫檔；未 commit/push、未在 GitHub 執行 |
| `IAC-STATE.md` | 實際 AWS 資源 vs Terraform 程式碼比對 | 比對報告 |
| `COST-ESTIMATE-CURRENT.md` | 目前 Learner Lab 帳號資源成本估算 | 估算文件 |
| `cost-model.md` | 成本模型（任務 3.10） | 除「實查」外皆【推定】 |
| `EXPOSURE-SCAN.md` | 3.1a 外部暴露掃描報告 | 已實測（本機 nc + SG 實查） |
| `ISOLATION-TEST.md` | 3.1 租戶隔離測試報告 | 已執行；結果 BLOCKED（環境阻塞） |
| `FINAL-URLS.md` | 對外端點健康總表（Lab 恢復後重測，工作包 EC 更新） | 已實測（16 組端點） |

### 測試、審查與覆蓋率

| 檔案 | 內容 | 狀態 |
|---|---|---|
| `REVIEW-2026-12-16.md` | 獨立 QA 審查報告（F1–F12） | 已完成 |
| `QA-FIXES.md` | P1 清潔修正紀錄 | 已完成 |
| `TEST-SUMMARY.md` | 各 repo 測試／驗證總表 | 當日實際執行結果 |
| `TEST-RUN-2026-12-16.md` | 全 Repo 測試重跑紀錄 | 當日實際執行結果 |
| `TEST-RUN-final.md` | 全測試重跑（下午場，工作包 DC） | 當日實際執行結果 |
| `TEST-RUN-final2.md` | 全測試回歸重跑（傍晚場，工作包 ES） | 當日實際執行結果 |
| `VERIFY-ALL.md` | 全 Repo 驗證指令集中清單 | 可複跑清單 |
| `LINK-CHECK.md` | 文件連結檢查報告 | 已產生（WORKPKG-AR 重跑修復後版本） |
| `LINK-CHECK-AFTER.md` | plan 文件復參後檢查報告 | 歷史快照；已由现行 `LINK-CHECK.md` 取代（保留供追溯） |
| `GITIGNORE-NOTE.md` | 6 個 repo `.gitignore` 補強紀錄 | 已完成 |
| `phase0-baseline.md` | Phase 0 基線紀錄（任務 0.2–0.5） | 部分已實測／部分未實測 |
| `phase0-coverage.md` | Phase 0（0.1–0.28）覆蓋率表 | 覆蓋率文件 |
| `phase1-coverage.md` | Phase 1（1.1–1.68）覆蓋率與證據表 | 覆蓋率文件 |
| `phase2-coverage.md` | Phase 2（2.1–2.29）覆蓋率與證據表 | 覆蓋率文件 |
| `phase3-coverage.md` | Phase 3 逐項覆蓋率（13 項） | 覆蓋率文件 |
| `結案報告-2026-12-16.md` | hwyuan-cloud-plan 166 項任務結案報告 | 初版結案報告 |
| `結案報告-v2-2026-12-16.md` | 結案報告（v2，更新版） | 已被 v3 取代 |
| `結案報告-v3-2026-12-16.md` | 結案報告（v3，含 2026-12-16 第五版補充：C／D／G 回收＋矛盾裁決） | 已被 v4 取代 |
| `結案報告-v4-2026-12-16.md` | 結案報告 v4（STATUS-MATRIX 第六版整合，工作包 AS 產出） | 已被 v5 取代（保留供追溯） |
| `結案報告-v5-2026-12-16.md` | 結案報告 v5（Wave 3 工作包整合，工作包 DF 產出） | 已被 v7 取代（保留供追溯） |
| `結案報告-v6-2026-12-16.md` | 結案報告 v6（Wave 4／5 大突破＋剩餘阻塞，工作包 KK 產出） | 已被 v7 取代（保留供追溯） |
| `結案報告-v7-2026-12-17.md` | 結案報告 v7 最終版（v13.1 矩陣基準、12-17 真打通波次、DEMO 交付入口、54 部分四類分流，工作包 Z3 產出） | **最新結案報告（v13.1 基準）** |

## legal/ — 法遵與條款（4 份，皆【草稿】待律師審閱）

| 檔案 | 內容 |
|---|---|
| `legal/terms-of-service.md` | 服務條款（信任分級、Windows process 隔離風險、責任限制） |
| `legal/privacy-policy.md` | 隱私權政策（蒐集類別、跨境 us-west-2、當事人權利） |
| `legal/acceptable-use-policy.md` | 可接受使用政策（AUP，禁止行為與處置分級） |
| `legal/abuse-report-process.md` | 濫用檢舉與申訴流程（abuse@hwyuan.uk、P1–P3） |

## ops/ — 營運文件（6 份；前五份【草稿】，pending-decisions 為彙整表）

| 檔案 | 內容 |
|---|---|
| `ops/plans-and-quotas.md` | 方案與配額模板（2.22；6 方案、ResourceQuota／LimitRange） |
| `ops/retention-policy.md` | 日誌與稽核保留政策（2.23；Loki／Flow Logs／CloudTrail／audit_logs） |
| `ops/account-deletion.md` | 帳號刪除與資料匯出流程（2.24） |
| `ops/sla-and-status.md` | SLA、支援與狀態頁（2.25） |
| `ops/cost-protection.md` | 每租戶成本保護（2.26） |
| `ops/pending-decisions.md` | 集中決策表（工作包 AJ：A 類 21＋B 類 22＝43 項待拍板） |

## runbooks/ — 維運手冊（10 份；工作包 AG 已補完，工作包 JJ 已逐份驗證修正對照 2026-12-16 Lab 現況，見 WORKPKG-JJ.md）

| 檔案 | 情境 |
|---|---|
| `runbooks/control-node-replacement.md` | 控制節點替換 |
| `runbooks/etcd-restore.md` | etcd 還原 |
| `runbooks/rke2-upgrade.md` | RKE2 升級 |
| `runbooks/attestor-reject-node.md` | attestor 拒絕節點 |
| `runbooks/image-import-failure.md` | 映像匯入失敗 |
| `runbooks/tenant-suspension.md` | 租戶停權 |
| `runbooks/abuse-handling.md` | 濫用處理 |
| `runbooks/windows-node-failure.md` | Windows 節點故障（Phase 2 預演用） |
| `runbooks/staging-env.md` | Staging 環境（任務 2.12） |
| `runbooks/ecr-pull-rebuild.md` | ECR pull secret 重建與 frontend 映像重新部署（BL-073） |

## evaluations/ — 技術評估（19 份）

| 檔案 | 主題 |
|---|---|
| `evaluations/sysbox.md` | Sysbox runtime 評估（2.8） |
| `evaluations/inplace-pod-resize.md` | Pod 原地垂直擴縮（2.27） |
| `evaluations/load-aware-scheduling.md` | 負載感知排程（2.28） |
| `evaluations/staging-env.md` | staging 環境規劃（2.12） |
| `evaluations/efs.md` | EFS 適用性（2.10） |
| `evaluations/three-control-nodes.md` | 三控制節點方案（2.29，選做） |
| `evaluations/payment-provider.md` | 金流服務商比較（decisions.md 第 10 項） |
| `evaluations/phase2-remaining.md` | Phase 2 剩餘設計（2.3、2.6、2.7、2.11） |
| `evaluations/tenant-self-backup.md` | 租戶自助備份（2.1a，工作包 W） |
| `evaluations/aws-backup-cross-account.md` | AWS Backup 跨帳號跨 Region（2.1b，工作包 W） |
| `evaluations/spot-shared-pool.md` | Spot 共享池（2.9，工作包 W；先前完全無文件，已補） |
| `evaluations/argocd-performance.md` | Argo CD 效能調校（2.11，工作包 W） |
| `evaluations/windows-image-import.md` | Windows 映像匯入（2.13，工作包 W） |
| `evaluations/windows-launch-template.md` | Windows Launch Template 與 AMI（2.14，工作包 W） |
| `evaluations/windows-calico.md` | Calico on Windows（2.15，工作包 W） |
| `evaluations/windows-ecr-pull.md` | Windows ECR 拉取（2.16，工作包 W） |
| `evaluations/windows-monitoring-logs.md` | Windows 監控與日誌（2.20，工作包 W） |
| `evaluations/windows-image-compat.md` | Windows 映像相容性（2.21，工作包 W） |
| `evaluations/control-plane-metrics-security.md` | 評估：控制面 metrics 暴露（RKE2 controller-manager／scheduler 與 etcd 2381） |

## phase2/ — Phase 2 後端設計文件（5 份，工作包 V 產出）

| 檔案 | 主題 |
|---|---|
| `phase2/2.4-custom-domain.md` | 自訂網域綁定（TXT／CNAME／憑證鏈） |
| `phase2/2.5-usage-dashboard.md` | 租戶用量儀表板（API 合同；前端未做） |
| `phase2/2.6-compose-advanced.md` | docker-compose 進階（validate／convert-advanced） |
| `phase2/2.7-git-build.md` | 從 Git repo 建置（builds API） |
| `phase2/2.1a-tenant-self-backup.md` | 2.1a 租戶自助備份 — 設計與骨架（工作包 CY） |

## phase3/ — Phase 3 規劃與測試計畫（7 份）

| 檔案 | 主題 |
|---|---|
| `phase3/chaos-tests.md` | Chaos 測試設計（3.5–3.7） |
| `phase3/dr-drills.md` | 災難復原演練設計（3.8–3.9） |
| `phase3/launch-checklist.md` | 上線前檢查清單（3.12） |
| `phase3/compose-compat-plan.md` | compose 相容性測試計畫（1.64） |
| `phase3/image-compat-plan.md` | 映像相容性與特殊映像測試計畫（3.3／3.4） |
| `phase3/pentest-scope.md` | 滲透測試範圍文件（3.2） |
| `phase3/stress-test-plan.md` | 壓力測試計畫（3.7） |

## WORKPKG-*.md — 工作包文件（docs/ 411 份＋`../hwyuan-gitops/docs/` 9 份；全 repo 共 420 份）

| 檔案 | 內容 | 狀態 |
|---|---|---|
| `WORKPKG-U.md` | 工作包 U：回收 C／D／G 缺漏（STATUS-MATRIX 第五版→結案報告增補→矛盾裁決→INDEX） | 本工作包交付 |
| `WORKPKG-T.md` | 工作包 T：最終整合（WORKPKG 回收→STATUS-MATRIX v4→結案報告 v3→INDEX） | 第四輪整合交付 |
| `WORKPKG-A.md` | Terraform 對齊 Lab 現況（0.8、0.11–0.19a） | validate 通過；未 apply、無 tfstate |
| `WORKPKG-B.md` | DNS／憑證可行性（Route 53、ACM 實測；0.14、0.14a、1.7） | 可行性通過；Cloudflare token 阻塞 |
| `WORKPKG-C.md` | RKE2 正式化＋端到端驗收（0.3、0.20–0.27、1.11、1.55） | 定案文件＋Terraform validate 通過；未 apply；0.23／0.24 BLOCKED |
| `WORKPKG-D.md` | Kata Containers 全套（1.12–1.15、1.13a–1.13d） | kata-deploy 4.4.0 repo 端完成；集群 apply 受阻；handler 衝突发现 |
| `WORKPKG-E.md` | platform GitOps manifests（1.1–1.16、1.51） | repo 層完備；未 apply |
| `WORKPKG-F.md`（在 `../hwyuan-gitops/docs/`） | VAP／chart 政策接口盤點（1.17a、1.18、1.20、1.19） | 4 VAP 已實測；3 項残留缺口 |
| `WORKPKG-G.md` | hwyuan-charts tenant-stack（1.19、1.19a、1.58–1.61） | chart 層完成（unittest 32／32）；集群端全 BLOCKED |
| `WORKPKG-H.md` | generic-app chart 集群實測（1.21–1.24、1.52、2.19） | 集群安裝實測；重 push 遭 voc-cancel-cred 阻擋 |
| `WORKPKG-I.md` | node-broker／attestor（0.28、1.26–1.28、1.27b、0.19、2.18） | 邏輯完備；實測阻塞 |
| `WORKPKG-J.md` | operators 測試與 compose 相容性（1.30、1.36–1.37a、1.57、1.64） | 測試全通過；J-1 缺陷未解 |
| `WORKPKG-K.md` | billing／guard worker 持久化（1.44–1.46、1.48） | 狀態機還原有測試 |
| `WORKPKG-L.md` | portal backend 补完（1.31–1.40、1.49、1.53、1.54、1.62） | 骨架完備；集群端未實測 |
| `WORKPKG-M.md` | portal frontend（1.41–1.43d） | tsc／build 通過；已部署 Lab |
| `WORKPKG-N.md` | hwyuan-site（1.65–1.68） | 頁面完備；deploy.yml 未 push |
| `WORKPKG-O.md` | docs 決策、法遵與文件回填 | 本工作包交付 |
| `WORKPKG-P.md` | repo 與 CI 基線（0.7、0.10、1.47、0.20a、1.11a、1.29、1.34、1.35、1.50 等） | workflow 純寫檔；未 commit/push |
| `WORKPKG-Q.md` | Phase 2 ops 文件與後端（2.22–2.26） | 文件＋資料層完成；數值待拍板 |
| `WORKPKG-R.md` | Windows 評估（2.7–2.18、2.20、2.21、2.27–2.29） | 設計文件完備；集群實測 0 項 |
| `WORKPKG-V.md` | Phase 2 未開始項（2.4／2.5／2.6／2.7）設計＋後端骨架 | 後端 API 完成（240 passed）；前端未做、未 apply |
| `WORKPKG-W.md` | Phase 2／Windows 未開始項設計評估（2.1a、2.1b、2.9、2.11、2.13–2.16、2.20、2.21） | 10 份評估檔交付；無實作 |
| `WORKPKG-X.md` | platform manifests（1.50／1.6／1.6a／1.6b） | kustomize 驗證通過；未 apply |
| `WORKPKG-Y.md`（在 `../hwyuan-gitops/docs/`） | Velero 與 system-upgrade-controller manifests（2.1／2.1a／2.1b／2.2） | manifests 落地、kustomize 渲染通過；未 apply、ARN 佔位 |
| `WORKPKG-Z.md` | 濫用防護進階（2.3）後端＋設計 | OTP skeleton、高風險映像清單、告警門檻（267 passed）；SMS 未真送 |
| `WORKPKG-AA.md` | 1.25 專屬節點 Launch Templates／1.7 萬用 DNS／0.24 etcd 快照上 S3 | 詳見該檔 |
| `WORKPKG-AB.md` | 啟動 EC2 與叢集恢復 | 詳見該檔 |
| `WORKPKG-AD.md` | tenant chart tier 標籤＋generic-app Windows 排程（toleration／nodeSelector） | chart 層完成；集群未實測 |
| `WORKPKG-AE.md` | node-broker／node-attestor 真實 AWS／SSM client 介面實作 | 介面＋fake 測試；未呼叫真實 AWS |
| `WORKPKG-AF.md` | frontend 剩餘佔位功能接 API | 詳見該檔 |
| `WORKPKG-AG.md` | docs/runbooks 8 份 runbook 補完 | 已完成；實測項標記於檔內 |
| `WORKPKG-AH.md` | Phase 3 設計一致性檢查＋3.10 cost-model 重算＋3.12 launch-checklist 更新 | 文件層完成 |
| `WORKPKG-AI.md` | 0.15 ECR pull-through／0.16 S3 buckets／0.13 SG-NACL 對照表 | Terraform 層；未 apply |
| `WORKPKG-AJ.md` | docs/ops 5＋legal 4 整理：集中決策表、2.23 保留 API 設計、實作現況對照 | `ops/pending-decisions.md` 交付 |
| `WORKPKG-AK.md` | 後端三遺留（1.34 catalog PG 快取／1.40 日誌・終端・attach／1.38 app-reconciler 接線） | backend 層；詳見該檔 |
| `WORKPKG-AO.md` | hwyuan-site 收尾（1.65–1.68） | 頁面完備；未 push |
| `WORKPKG-AU.md` | 叢集平台安裝（EBS CSI→metrics-server→Kyverno→Argo CD） | 詳見該檔 |
| `WORKPKG-AX.md` | Phase 3 叢集測試實跑（3.1／3.1a／3.3／3.4） | RKE2 4 節點實跑；結果詳見該檔 |
| `WORKPKG-AR.md` | docs 總整理：link-check 重跑修復、phase2-coverage 更新、INDEX 補收、矛盾清理 | 本工作包交付 |
| `WORKPKG-S.md` | Phase 3 驗收、測試與上線盤點 | 工作包 S 交付；3.1 BLOCKED |
| `WORKPKG-AM.md` | generic-app chart 1.24 unittest 補齊、1.52 rebalance label 核對、1.23 dind 例外文件 | chart 層完成 |
| `WORKPKG-AN.md` | stack chart 1.59／1.60／1.61 收尾 | 詳見該檔 |
| `WORKPKG-AP.md` | infra 收尾 B（dns 三 zone 對齊、0.20a Image Builder、0.18／0.17／0.19a 設計、0.11／0.12 對照） | 完成；terraform validate 通過、未 apply |
| `WORKPKG-AQ.md` | hwyuan-operators Wave 2 收尾（1.30／1.36／1.36a／1.37／1.57） | 本機離線測試；未用 cluster、未真呼 AWS |
| `WORKPKG-AS.md` | STATUS-MATRIX 第六版整合＋結案報告 v4 | 回收整合包交付 |
| `WORKPKG-AV.md` | kata-deploy 叢集安裝＋實測 1.12–1.15 | 詳見該檔 |
| `WORKPKG-AW.md` | stack chart 叢集驗收（1.58–1.61、1.19a、1.50 HPA） | 承接 G 包；集群端驗收完成 |
| `WORKPKG-AY.md` | Phase 3.5 控制節點混沌／3.6 評估／3.7 輕量壓測 | RKE2 4 節點實跑 |
| `WORKPKG-AZ.md` | Wave 3 平台第二批（OpenCost／HPA 實測／dind privileged／descheduler） | 詳見該檔 |
| `WORKPKG-BA.md` | 0.24 etcd 快照上 S3／2.2 SUC 安裝／1.55 端到端重跑 | 詳見該檔 |
| `WORKPKG-BB.md` | 0.14 Cloudflare→Route 53 委派（3 子網域）＋0.14a ACM 憑證與 DNS 驗證 | 已執行 |
| `WORKPKG-BC.md` | VAP tenant-image-source 佔位字修正＋system:nodes 防偽造＋測試重跑 | 詳見該檔 |
| `WORKPKG-BD.md` | stack chart LimitRange 巢狀結構 bug 修復＋helm unittest 回規 | 詳見該檔 |
| `WORKPKG-BE.md` | 修補遺留缺陷（J-1 x-hwyuan、descheduler labelSelector、kata RC 重複、dind example、charts CI unittest） | 詳見該檔 |
| `WORKPKG-BF.md` | 修復 Kyverno 不穩定（Pending／OutOfcpu 副本） | 詳見該檔 |
| `WORKPKG-BH.md` | 1.6／1.6a／1.6b：console ALB＋WAF 權限 preflight 與建置 | 詳見該檔 |
| `WORKPKG-BI.md` | frontend 收尾（1.41／1.43a／1.43b／1.43d／1.63） | 詳見該檔 |
| `WORKPKG-BM.md` | ESO（1.8）＋AppProject `tenants`（1.20）＋ApplicationSet（1.2）叢集驗證 | 詳見該檔 |
| `WORKPKG-BN.md` | 1.5 Traefik＋公網 NLB、1.7 萬用 DNS＋test-app ingress | 詳見該檔 |
| `WORKPKG-BO.md` | Windows 系列（2.13–2.16、2.20、2.21）実作交付 | `docs/windows/` 6 份交付；無集群實作 |
| `WORKPKG-BQ.md` | 3.8／3.9 DR 演練驗證：dr-drills 逐條檢查、etcd snapshot／restore 盤點 | 詳見該檔；未在生产 cluster 還原 |
| `WORKPKG-BR.md` | 3.1／3.1a 排程化 — CI workflow（cron）＋可重跑腳本＋試跑 | 詳見該檔 |
| `WORKPKG-BS.md` | 任務 2.1 Velero 實測：實裝＋backup／restore 驗證 | 詳見該檔 |
| `WORKPKG-BU.md` | 3.3 映像相容性擴測（第二輪，累計 ≥15） | 詳見該檔 |
| `WORKPKG-BV.md` | 0.18 Cognito 營運者帳號池＋Google 聯合登入設計 | 詳見該檔 |
| `WORKPKG-BW.md` | 1.29 NVIDIA device plugin 實 apply＋1.19a GNP 語法驗證 | 詳見該檔 |
| `WORKPKG-BX.md` | 0.25 Calico 驗證（canal 現況）— NetworkPolicy 実測與決策文件 | CNI＝rke2-canal（非 Calico） |
| `WORKPKG-BY.md` | 1.6b Traefik-security apply＋1.6a ALB Cognito 驗證 preflight | 詳見該檔 |
| `WORKPKG-BL.md`（在 `../hwyuan-gitops/docs/`） | 監控堆疊上叢集（1.9 kube-prometheus-stack＋1.10 Loki） | 詳見該檔 |
| `WORKPKG-BT.md`（在 `../hwyuan-gitops/docs/`） | platform/ 全目錄 kustomize 全量 QA | 詳見該檔 |
| `WORKPKG-DL.md`（在 `../hwyuan-gitops/docs/`） | platform/ Namespace 物件補齊 | 詳見該檔 |
| `WORKPKG-BG.md` | repo 對齊叢集現況（kyverno／descheduler／opencost） | 詳見該檔 |
| `WORKPKG-CI.md` | 0.19a SNS 訂閱＋測試訊息送達驗證 | 訂閱 PendingConfirmation；送達待人工確認 |
| `WORKPKG-CG.md` | 2.4–2.7 後端 API 叢集端煙霧測試（唯讀） | 詳見該檔 |
| `WORKPKG-CH.md` | 1.44 OpenCost /allocation × cost-model 成本比對表 | 詳見該檔 |
| `WORKPKG-CM.md` | 文件索引更新：INDEX／README 收錄 WORKPKG 至 CH／CM＋新目錄（phase2／windows／pentest／ops） | 本工作包交付 |
| `WORKPKG-BJ.md` | operators 收尾 2（2026-12-16） | 詳見該檔 |
| `WORKPKG-BK.md` | charts 叢集實測 2（1.21a／1.22a／1.24／1.52／1.58） | 詳見該檔 |
| `WORKPKG-BP.md` | WORKPKG-BP — 3.2 內部滲透自查（SSRF／auth bypass／暴露面） | 詳見該檔 |
| `WORKPKG-BZ.md` | 1.19a GNP 実測（canal Felix enforcement）＋WORKPKG-AW 問題 D 修訂回填 | 詳見該檔 |
| `WORKPKG-CA.md` | WORKPKG-CA — 1.6a 收尾：部署 traefik-admin＋ALB admin rule → authenticate-cognito | 詳見該檔 |
| `WORKPKG-CB.md` | 任務 2.10 EFS CSI 実測 | 詳見該檔 |
| `WORKPKG-CC.md` | 修正 WORKPKG-BQ 發現之 4 處 dr-drills／runbook 文件不一致＋回填修正狀態 | 詳見該檔 |
| `WORKPKG-CD.md` | 1.19 tenant chart 叢集實測（任務 1.19／1.19a 集群端驗證） | 詳見該檔 |
| `WORKPKG-CE.md` | 任務 2.29 三控制節點方案 — Terraform 骨架＋驗證計劃 | 詳見該檔 |
| `WORKPKG-CF.md` | 0.26 控制節點資源保護 — kubelet reserved/eviction 參數実套（SSM） | 詳見該檔 |
| `WORKPKG-CJ.md` | WORKPKG-CJ — 2.22 plan-controller：plans.yaml → ResourceQuota 自動套用機制 | 詳見該檔 |
| `WORKPKG-CK.md` | 任務 2.12 staging 環境 | 詳見該檔 |
| `WORKPKG-CL.md` | 3.12 launch-checklist 狀態重盤＋文件總對照更新（2026-12-16） | 詳見該檔 |
| `WORKPKG-CN.md` | 後端映像重建／推送 ECR／部署更新／新路由煙霧測試（2026-12-16） | 詳見該檔 |
| `WORKPKG-CP.md` | frontend 新映像重建／推送 ECR／部署更新／console.hwyuan.uk 驗證（2026-12-16） | 詳見該檔 |
| `WORKPKG-CQ.md` | billing-worker 接 OpenCost 真資料＋SuspensionExecutor 真实 k8s 介面（2026-12-16） | 詳見該檔 |
| `WORKPKG-CS.md` | 1.44 OpenCost cloudCost／資料源接線評估 | 詳見該檔 |
| `WORKPKG-CT.md` | WORKPKG-CT — 文件 QA：WORKPKG 三段完整性檢查＋link-check 重跑（2026-12-16） | 文件 QA＋link-check 重跑 |
| `WORKPKG-CU.md` | AppProject `tenants`（任務 1.20）＋ ApplicationSet（任務 1.2）實測收尾 | 詳見該檔 |
| `WORKPKG-CV.md` | 3.10 定價推算（成本→方案定價建議表） | `pricing.md` 交付；價格皆【推定】待拍板 |
| `WORKPKG-CW.md` | WORKPKG-CW — 0.18 Google 聯合登入設計（步驟檔案＋需求清單） | `cognito-google-federation.md` 交付；僅設計未執行 |
| `WORKPKG-CX.md` | 1.13–1.15 Kata KVM 阻塞研究與最終決策 | 詳見該檔 |
| `WORKPKG-CY.md` | 任務 2.1a 租戶自助備份 — 設計＋骨架（tenant-backup-api） | 詳見該檔 |
| `WORKPKG-CZ.md` | 全 repo 金鑰外洩掃描＋.gitignore 檢查 | 詳見該檔 |
| `WORKPKG-DA.md` | 1.55 副本分散 — demo ns pods 重排至多 worker | 詳見該檔 |
| `WORKPKG-DB.md` | WORKPKG-DB — STATUS-MATRIX 第七版整合＋結案報告 v5 補記（2026-12-16） | 第七版矩陣整合交付 |
| `WORKPKG-DC.md` | WORKPKG-DC — 全測試重跑工作包紀錄 | 詳見該檔 |
| `WORKPKG-DD.md` | WORKPKG-DD — 0.23 控制節點自動復原：systemd 層查證＋健康檢查腳本設計＋ASG 差距評估 | 詳見該檔 |
| `WORKPKG-DE.md` | 1.36/1.36a — image-inspector / image-importer Job 流程実跑 | 詳見該檔 |
| `WORKPKG-DF.md` | 結案報告 v5 ＋ 本工作包紀錄（2026-12-16） | 結案報告 v5 交付 |
| `WORKPKG-DG.md` | 0.8 Terraform State Bootstrap | 詳見該檔 |
| `WORKPKG-DH.md` | WORKPKG-DH — 最終 URL 健康總表 | `FINAL-URLS.md` 交付 |
| `WORKPKG-DI.md` | API 文件最終化（openapi → docs/api-reference.md） | `api-reference.md` 交付 |
| `WORKPKG-DJ.md` | WORKPKG-DJ — STATUS 一致性雜查（矩陣 vs repo STATUS 矛盾清單） | 詳見該檔 |
| `WORKPKG-DK.md` | 修復 metrics-server（APIService MissingEndpoints／UnexpectedAdmissionError） | 詳見該檔 |
| `WORKPKG-DM.md` | WORKPKG-DM — Velero values bucket 回填＋schedule 檢查＋volume backup 嘗試 | 詳見該檔 |
| `WORKPKG-DN.md` | WORKPKG-DN — 1.5 後續：Traefik HTTP→HTTPS redirect、externalTrafficPolicy Local 評估＋客戶端 IP 保留、ACM→NLB TLS | 詳見該檔 |
| `WORKPKG-DO.md` | WORKPKG-DO — 修 BP 高風險 FINDING：image-importer SSRF 守衛（S7-1）；XFF 限流問題移交（A9） | 詳見該檔 |
| `WORKPKG-DP.md` | WORKPKG-DP — 清理 Completed pods（demo／hwyuan-portal）＋節點磁碟盤點 | 詳見該檔 |
| `WORKPKG-DQ.md` | WORKPKG-DQ — Lab 新 session：kubeconfig＋tls-san 更新、rke2-server 重啟、4 節點 Ready 驗証 | 詳見該檔 |
| `WORKPKG-DV.md` | api-guide.md 更新（指向 api-reference、補列新增路由） | 詳見該檔 |
| `WORKPKG-DW.md` | WORKPKG-DW — STATUS／coverage 矛盾回填（依 WORKPKG-DJ 20 列清單） | 詳見該檔 |
| `WORKPKG-DX.md` | .gitignore 補強（lab/、根層、6 repo 一致性） | 詳見該檔 |
| `WORKPKG-DZ.md` | WORKPKG-DZ — ECR pull secret 重建＋CronJob 自動刷新＋frontend ImagePullBackOff 修復 | 詳見該檔 |
| `WORKPKG-EA.md` | WORKPKG-EA — 叢集恢復後全 ns Pod 盤點與異常處理 | 詳見該檔 |
| `WORKPKG-EB.md` | 清 BZ 殘留（gnp-bz-test ns）＋測試 ns 殘留盤點 | 詳見該檔 |
| `WORKPKG-EC.md` | WORKPKG-EC — 恢復後重跑最終 URL 健康表（更新 FINAL-URLS.md） | 詳見該檔 |
| `WORKPKG-ED.md` | 1.19a GNP apiGroup 可配置（canal=v1／calico=v3）＋helm unittest | 詳見該檔 |
| `WORKPKG-EE.md` | 恢復後重跑 3.1 隔離測試＋3.1a 暴露掃描（新 IP） | 詳見該檔 |
| `WORKPKG-EF.md` | 恢復後元件健康總檢查（全 12 元件 pod／CRD／endpoint） | 詳見該檔 |
| `WORKPKG-EG.md` | WORKPKG-EG — 1.6a 收尾：ALB admin rule → authenticate-cognito（完成） | 詳見該檔 |
| `WORKPKG-EH.md` | WORKPKG-EH — 恢復後抽樣驗證（metrics／监控／備份／webhook／GitOps／ingress） | 詳見該檔 |
| `WORKPKG-EI.md` | 任務 2.1a tenant-backup-api 實作驗證（接 CY）＋可測試狀態 | 詳見該檔 |
| `WORKPKG-EJ.md` | WORKPKG-EJ — 0.14／0.14a Terraform import 收編腳本（只寫不執行） | 詳見該檔 |
| `WORKPKG-EK.md` | 修 CD 缺陷 — tenant chart LimitRange＋Kyverno tenant-images 佔位字放行 | 詳見該檔 |
| `WORKPKG-EL.md` | 文件同步修正 — RKE2-FINAL-DECISION §7 參數名＋taint 註記 | 詳見該檔 |
| `WORKPKG-EM.md` | WORKPKG-EM — 0.19a 收尾：abuse-alerts topic 建立＋訂閱＋測試 publish | 詳見該檔 |
| `WORKPKG-EN.md` | WORKPKG-EN — 2.22 plan-controller：cluster 實地 dry-run 驗證＋缺陷回報 | 詳見該檔 |
| `WORKPKG-EO.md` | WORKPKG-EO — 修 ALB→admin TG unhealthy：node SG 放行 ALB SG（完成，2/3 healthy） | 詳見該檔 |
| `WORKPKG-EP.md` | 修 loki-gateway svc 無 endpoints | 詳見該檔 |
| `WORKPKG-ES.md` | WORKPKG-ES — 全測試回歸重跑工作包紀錄（第二場） | 詳見該檔 |
| `WORKPKG-EU.md` | WORKPKG-EU — console.hwyuan.uk/api 404 排查：API 正確入口與路由現況 | 詳見該檔 |
| `WORKPKG-EV.md` | WORKPKG-EV — Prometheus 3 個 down targets 排查：控制面 metrics 能否実修 | 詳見該檔 |
| `WORKPKG-EX.md` | WORKPKG-EX — 交付總覽一頁（docs/DELIVERABLES.md） | `DELIVERABLES.md` 交付 |
| `WORKPKG-EY.md` | WORKPKG-EY — 近 20 份 WORKPKG 未解決事項集中：docs/BACKLOG.md | `BACKLOG.md` 交付 |
| `WORKPKG-EZ.md` | AWS 資源盤點＋每小時成本估算 | 詳見該檔 |
| `WORKPKG-FA.md` | WORKPKG-FA — Completed pods 清除＋節點 disk 現況盤點 | 詳見該檔 |
| `WORKPKG-FB.md` | 1.19a GNP 實際部署（tenant chart＋apiGroup 修正）＋enforcement 驗證 | 詳見該檔 |
| `WORKPKG-FC.md` | WORKPKG-FC — WORKPKG 編號缺口清單與原因（WORKPKG-GAPS.md） | `WORKPKG-GAPS.md` 交付 |
| `WORKPKG-FD.md` | WORKPKG-FD — 使用者待拍板清單（OWNER-ACTIONS.md） | `OWNER-ACTIONS.md` 交付 |
| `WORKPKG-FE.md` | WORKPKG-FE | 本工作包交付（INDEX 再更新） |
| `WORKPKG-FF.md` | 0.23 恢復後 SSM 實測：systemctl is-enabled／Restart 設定確認（DD 設計假設驗證） | 詳見該檔 |
| `WORKPKG-FG.md` | WORKPKG-FG — 0.5 Docker Hub PAT ＋ 0.6a PSL 申請準備包 | 詳見該檔 |
| `WORKPKG-FH.md` | Kata 1.13–1.15 阻塞最終決策文件 | 詳見該檔 |
| `WORKPKG-FJ.md` | BACKLOG 文件同步類整批修（BL-001／002／011／041／057 等） | 詳見該檔 |
| `WORKPKG-FK.md` | BACKLOG 量測類實地量測（BL-005／006／007／012） | 詳見該檔 |
| `WORKPKG-FL.md` | BL-003：SUC versions-configmap 回填 v1.37.3 驗證與確認 | 詳見該檔 |
| `WORKPKG-FM.md` | BL-008／009 控制面 metrics 與 etcd 2381 暴露評估 | 詳見該檔 |
| `WORKPKG-FN.md` | 修復 plan-controller 缺陷 A／B（BL-025／026） | 詳見該檔 |
| `WORKPKG-FO.md` | BL-017：修 repo 不一致（traefik values／manifests、test-app runAsNonRoot、grpc-example） | 詳見該檔 |
| `WORKPKG-FP.md` | BL-074 — userdata 硬編碼 token 改環境變數／檔案注入 | 詳見該檔 |
| `WORKPKG-FQ.md` | BL-065 console.hwyuan.uk／api 404：frontend API 設定對齊與同源 proxy rewrite | 詳見該檔 |
| `WORKPKG-FS.md` | 修 loki-gateway CrashLoop（nginx resolver 錯誤） | 詳見該檔 |
| `WORKPKG-FT.md` | BL-013／014：Traefik ETP／NLB TG `preserve_client_ip` 持久化＋podAntiAffinity 硬化 | 詳見該檔 |
| `WORKPKG-FU.md` | BL-016：ACME HTTP-01 與 redirect catch-all 互動實測 | 詳見該檔 |
| `WORKPKG-FV.md` | BL-042／043 — control-plane taint 影響評估（結論：暫不施加） | 詳見該檔 |
| `WORKPKG-FW.md` | BL-044／045 — 重新 dump `openapi.json`（56 路徑／71 操作）＋api-guide 補新路由 curl 範例 | 詳見該檔 |
| `WORKPKG-FX.md` | BL-034／035：abuse-alerts producer 設計＋Terraform `enable_abuse_alerts` 對齊 | 詳見該檔 |
| `WORKPKG-FY.md` | BL-040：Velero 臨時憑證自動刷新方案（仿 ecr-secret-refresh） | 詳見該檔 |
| `WORKPKG-FZ.md` | BL-041 velero CRD 計數口徑核對與文件修正（實測 13 個，含 VSL） | 詳見該檔 |
| `WORKPKG-GAPS.md` | WORKPKG 編號缺口清單 | 詳見該檔 |
| `WORKPKG-GJ.md` | WORKPKG-GJ — BL-073：ecr-pull 重建 runbook 納入 docs/runbooks＋INDEX | 本工作包交付 |
| `WORKPKG-GT.md` | 文件小修 bundle：VELERO-TEST CRD 計數更正（14→13）＋EF／DV 加註＋INDEX 補收 | 本工作包交付 |
| `WORKPKG-CO.md` | 1.33 首次登入建立租戶端到端／1.39 Route 53 介面串接／1.53、1.54 rebalance 語意／1.62 stack API 文件＋全測試回歸 | 詳見該檔 |
| `WORKPKG-DY.md` | WORKPKG-DY — STATUS 測試數回填工作包紀錄 | 詳見該檔 |
| `WORKPKG-EQ.md` | 2.2 SUC — Test Plan CR 行為驗證（未實際升級） | 詳見該檔 |
| `WORKPKG-ER.md` | WORKPKG-ER — hwyuan-operators README／CI matrix 補新元件（plan-controller、tenant-backu | 詳見該檔 |
| `WORKPKG-ET.md` | STATUS-MATRIX 第八版整合（166 項統計重算：21／135／7／3） | 詳見該檔 |
| `WORKPKG-GA.md` | BL-054 — 1.19a deny-all tenant GNP 部署 t-* 測試 ns＋3.1 連接層隔離重測 | 詳見該檔 |
| `WORKPKG-GB.md` | BL-060 — tenant-images ECR 佔位填真實值＋Kyverno 測試＋變更影響 | 詳見該檔 |
| `WORKPKG-GC.md` | BL-061 — portal-api 側 GNP apiGroup 探測／注入（tenant_chart.py） | 詳見該檔 |
| `WORKPKG-GD.md` | BL-066／067 — terraform／dns 實際收編與首次 terraform plan 實測（5 資源；18 add／5 change／0 destroy） | 詳見該檔 |
| `WORKPKG-GE.md` | BL-071 — OpenCost 24h window 複核（資料史不足；1h 單列不復現） | 詳見該檔 |
| `WORKPKG-GF.md` | BL-062 — Kyverno legacy ClusterPolicy 全數 READY=False 排查（處置待 owner 拍板） | 詳見該檔 |
| `WORKPKG-GG.md` | BL-064 cert-demo 殘留清理建議＋BL-057 節點位址註記（24 份文件統一文字） | 詳見該檔 |
| `WORKPKG-GH.md` | BL-072 — 帶 token 的 E2E 測試（SSE／log WS／terminal WS；真 Cognito JWT） | 詳見該檔 |
| `WORKPKG-GI.md` | BL-070／008 — SSM 修 RKE2 控制面指标 bind＋Prometheus 3 個 down targets 轉 up | 詳見該檔 |
| `WORKPKG-GK.md` | BL-075 — git init 策略文件（git-strategy.md，未實際初始化） | 詳見該檔 |
| `WORKPKG-GM.md` | WORKPKG-GM — 收拾 WORKPKG-ER 未解：Makefile／run-all-tests.sh 補 2 元件、STATUS／VERIFY 補數、 | 詳見該檔 |
| `WORKPKG-GN.md` | WORKPKG-GN：收拾 FH 未解事項——phase0-baseline NV 敘述更正＋kata RuntimeClass handler 衝突收尾 | 詳見該檔 |
| `WORKPKG-GR.md` | BL-050 收尾 — operators CI 加 live_smoke --check＋STATUS-PHASE2.md 舊敘事修正 | 詳見該檔 |
| `WORKPKG-GP.md` | 文件治理 — DELIVERABLES 同步第八版＋BACKLOG §五 結案標記＋INDEX 補收（本工作包） | 詳見該檔 |
| `WORKPKG-HT.md` | 5 節點文件全衛更新 — 13 檔插入〔WORKPKG-HT 註記〕（第 5 台 `hwyuan-worker-kvm`：m8i.large＋NV、172.31.6.23、Lab 重設後可能消失）；只插入、不刪舊字 | 詳見該檔 |
| `WORKPKG-FR.md` | 依 CX 決策 A — m8i.large＋NestedVirtualization 解鎖 KVM，重跑 1.13–1.15 | 詳見該檔 |
| `WORKPKG-GL.md` | BL-029 — 配額數值合理性驗證（vs 3.10 成本模型與節點容量） | 詳見該檔 |
| `WORKPKG-GO.md` | BL-005：portal backend 接 RDS PostgreSQL 與 `alembic upgrade head` 可行性實測 | 詳見該檔 |
| `WORKPKG-GQ.md` | BL-068 — import.sh 擴充：Cloudflare NS 委派 ×12＋ACM 驗證 CNAME ×2 收編 | 詳見該檔 |
| `WORKPKG-GS.md` | 將 `docs/api-reference.md` 重生至 56 paths／71 ops | 詳見該檔 |
| `WORKPKG-GU.md` | 將 FT／FO repo 變更套用至 live cluster 並驗証 | 詳見該檔 |
| `WORKPKG-GV.md` | 新節點 ip-172-31-6-23 盤點（來源、狀態、影響） | 詳見該檔 |
| `WORKPKG-GW.md` | STATUS-MATRIX 第九版升級審核（部分→完成 候選） | 詳見該檔 |
| `WORKPKG-GX.md` | control-plane taint 落地（補 3 個 DS toleration → 施加 taint → 驗証通過） | 詳見該檔 |
| `WORKPKG-GY.md` | frontend 映像重建＋部署：讓 FQ rewrites 上線生效（BL-065） | 詳見該檔 |
| `WORKPKG-GZ.md` | Velero FSB（帶 volume）備份→還原端到端實測 | 詳見該檔 |
| `WORKPKG-HA.md` | 全 repo QA 大打掃工作包紀錄 | 詳見該檔 |
| `WORKPKG-HB.md` | 告警與監控清理 | 詳見該檔 |
| `WORKPKG-HC.md` | 0.19b 實作：EventBridge abuse-to-SNS rule＋Terraform `type_prefixes` | 詳見該檔 |
| `WORKPKG-HD.md` | 修 WS Bearer 認證＋補叢集 COGNITO_* env＋重跑帶 token E2E | 詳見該檔 |
| `WORKPKG-HE.md` | 任務 1.17／1.18 四個 legacy ClusterPolicy 遷移 CEL 政策（ValidatingPolicy／MutatingPolicy）＋tests | 詳見該檔 |
| `WORKPKG-HF.md` | BL-060 續 — 套用 GB 新版 tenant-images 至叢集＋建 ECR mirror repo＋實測 t-* Pod 可建 | 詳見該檔 |
| `WORKPKG-HG.md` | terraform dns 模組修正（WORKPKG-GD findings 處置） | 詳見該檔 |
| `WORKPKG-HH.md` | BL-057 大掃 — 舊節點 IP 引用逐檔加註「以 AWS describe-instances 為準」＋節點表補 hwyuan-worker-kvm | 詳見該檔 |
| `WORKPKG-HI.md` | 3.7 容量壓測 — Pod 排程上限實測、實際佔用與「10–20 租戶/節點」假設驗證 | 詳見該檔 |
| `WORKPKG-HJ.md` | 0.22 控制節點 ASG／Launch Template Terraform module 実作 | 詳見該檔 |
| `WORKPKG-HK.md` | 0.25／1.15 Calico vs canal 決策評估 | 詳見該檔 |
| `WORKPKG-HL.md` | 3.8／3.9 DR 最小可行恢復演練（Velero restore 實測） | 詳見該檔 |
| `WORKPKG-HM.md` | 文檔一致性最終 QA — 修殘留數字矛盾 | 詳見該檔 |
| `WORKPKG-HN.md` | 1.19／1.19a 叢集重測 — 正式版 tenant GNP 五項 DoD 実測 | 詳見該檔 |
| `WORKPKG-HO.md` | 2.22 配額修訂（大包，接 GL） | 詳見該檔 |
| `WORKPKG-HP.md` | 3.1 CI 每日排程 workflow＋補節點偽造／標籤竄改／VXLAN 測試＋本檔 | 詳見該檔 |
| `WORKPKG-HQ.md` | 1.10 收尾：Loki 按 namespace 查詢實測＋後端存儲確認 | 詳見該檔 |
| `WORKPKG-HR.md` | 1.16 收尾 — DoD 逐項對照與可修項處置 | 詳見該檔 |
| `WORKPKG-HS.md` | 任務 2.17 windows-validate 遷移 CEL ValidatingPolicy ＋ tests | 詳見該檔 |
| `WORKPKG-HU.md` | 1.19b — tenant chart GNP 改正式版（allow DNS／Traefik／同 ns，deny IMDS／郵件埠／跨 ns）＋helm unittest | 詳見該檔 |
| `WORKPKG-HV.md` | 1.33 叢集端真 JWT E2E 收尾（補 COGNITO_* env 後重跑） | 詳見該檔 |
| `WORKPKG-HW.md` | 修 A9：XFF 偽造繞過 per-IP 限流（middleware 改可信來源）＋429 回歸測試 | 詳見該檔 |
| `WORKPKG-HX.md` | 1.37 派送引擎接叢集：dispatch-engine → Kubernetes 真派送實測＋Argo 差距分析 | 詳見該檔 |
| `WORKPKG-HY.md` | 1.14／1.15 補測 — 網路吞吐 runc vs Kata、IMDSv2 token、mem emptyDir sizeLimit 復驗 | 詳見該檔 |
| `WORKPKG-HZ.md` | 1.13b FUSE/TUN 功能實測＋1.13d RSS 重測 3 次 | 詳見該檔 |
| `WORKPKG-IA.md` | 1.40 日誌／終端／attach 收尾（WS 修正後集群驗證＋DoD 盤點） | 詳見該檔 |
| `WORKPKG-IB.md` | 3.3／3.4 映像相容性再驗（5 節點含 KVM，大包重跑＋擴充） | 詳見該檔 |
| `WORKPKG-IC.md` | 1.46 欠費停機與恢復——真实集群實測（2026-12-16） | 詳見該檔 |
| `WORKPKG-ID.md` | 1.48 偵測與自動處理：缺口逐項補＋端到端實測 | 詳見該檔 |
| `WORKPKG-IE.md` | 1.21／1.21b／1.22／1.23 generic-app chart 集群實測再驗 | 詳見該檔 |
| `WORKPKG-IF.md` | 2.4–2.7 後段 E2E（集群端、真 Cognito JWT；接 AF／CO） | 詳見該檔 |
| `WORKPKG-IG.md` | 2.12 staging 驗收＋2.11 Argo CD 效能評估 | 詳見該檔 |
| `WORKPKG-IH.md` | BL-057 延伸（matrix 0.17）：RDS Multi-AZ 實測（modify-db-instance） | 詳見該檔 |
| `WORKPKG-II.md` | 1.27b 專屬節點憑證盤點＋VXLAN 偽造來源攻擊面実測 | 詳見該檔 |
| `WORKPKG-IJ.md` | 1.33 operator 路徑實測 — 建 Cognito 測試 operator 使用者驗 /v1/admin/* | 詳見該檔 |
| `WORKPKG-IK.md` | 3.5 混沌測試：控制節點安全演練（cordon 10 分鐘 → 觀察 → uncordon） | 詳見該檔 |
| `WORKPKG-IL.md` | 前端剩餘佔位功能接真 API（1.43 收尾＋1.42 步驟 4） | 詳見該檔 |
| `WORKPKG-IM.md` | 1.49 信任分級與檢舉收尾（2026-12-16） | 詳見該檔 |
| `WORKPKG-IN.md` | 2.23／2.24／2.26 收尾 | 詳見該檔 |
| `WORKPKG-IO.md` | 0.24 etcd 快照自動上傳 S3：RKE2 原生 etcd-s3 設定落地（SSM 改 config.yaml＋重啟） | 詳見該檔 |
| `WORKPKG-IP.md` | 1.17a system:nodes 防偽造 VAP 実作（身分綁定＋标签防伪造）＋tests | 詳見該檔 |
| `WORKPKG-IR.md` | 1.43c＋1.41 前端接真 API（營運節點數字、重新平衡、商店頁） | 詳見該檔 |
| `WORKPKG-IS.md` | 1.30 tcp-gateway 真實環境實測 | 詳見該檔 |
| `WORKPKG-IU.md` | 1.38 app-reconciler 真實 Argo CD 接線＋1.45 billing-worker cron 實跑 | 詳見該檔 |
| `WORKPKG-IV.md` | 1.11a 叢集端 eviction 門檻與寫爆實測（emptyDir ephemeral-storage limit） | 詳見該檔 |
| `WORKPKG-IY.md` | 任務 1.3 EBS CSI 実測＋1.8 ESO 実測（SecretStore／ExternalSecret） | 詳見該檔 |
| `WORKPKG-JB.md` | 0.8 Terraform State Bootstrap（重試成功） | 詳見該檔 |
| `WORKPKG-JC.md` | 0.15 ECR pull-through 8 rules 実建（CLI） | 詳見該檔 |
| `WORKPKG-JD.md` | node-broker 1.28 回收與 EIP 例外——補強＋Lab 實測 | 詳見該檔 |
| `WORKPKG-JF.md` | 1.52 generic-app 分佈與搬移預設 — 真集群實測 | 詳見該檔 |
| `WORKPKG-JH.md` | 0.16 S3 buckets 補建（etcd-snapshot／loki／irsa-oidc） | 詳見該檔 |
| `WORKPKG-JI.md` | 3.6 AZ 故障混沌演練（監測模式）— cordon 一台 node 觀察後恢復 | 詳見該檔 |
| `WORKPKG-JJ.md` | 3.11 docs/runbooks 10 份逐份驗證（對 2026-12-16 Lab 現況）＋修正 26 處 | 詳見該檔 |
| `WORKPKG-JK.md` | 3.12 launch-checklist 逐項 verify 對現況（2026-12-16） | 詳見該檔 |
| `WORKPKG-JL.md` | 1.39 Route 53 実書き込み（boto3 client 接上＋真建測試 record 後刪） | 詳見該檔 |
| `WORKPKG-JM.md` | 1.54 rebalance plan／execute／pause／resume 叢集實測 | 詳見該檔 |
| `WORKPKG-JN.md` | 1.48／1.49 abuse 全線実測（檢舉 API→狀態機→worker→SNS）＋本檔 | 詳見該檔 |
| `WORKPKG-JO.md` | 2.9 Spot 共享池評估＋実作嘗試 | 詳見該檔 |
| `WORKPKG-JS.md` | etcd 快照上 S3 完整性驗證＋還原演練指令（0.24） | 詳見該檔 |
| `WORKPKG-JT.md` | 任務 2.12 staging 再驗（E2E＋runbook 更新）＋matrix 更新 | 詳見該檔 |
| `WORKPKG-JU.md` | 1.13–1.15 Kata 系列 DoD 逐條對照（證據包 FR／HY／HZ／IW） | 詳見該檔 |
| `WORKPKG-JW.md` | 5 節點 TG／健康／容量收尾＋WORKPKG-JW.md | 詳見該檔 |
| `WORKPKG-JX.md` | 0.1 decisions 26 項 status 對齊 OWNER-ACTIONS | 詳見該檔 |
| `WORKPKG-KB.md` | 1.18 tenant-images live enforcement 実測（合法放／非法拒） | 詳見該檔 |
| `WORKPKG-KN.md` | 1.29 NVIDIA GPU 機型再試（dry-run） | 詳見該檔 |
| `WORKPKG-KU.md` | 1.26／1.27／1.27a node-broker 実測（替代 IT，增量寫檔） | 詳見該檔 |
| `WORKPKG-KM.md` | 文件治理大包 — INDEX 收錄 16:24 後全部新 WORKPKG（FR 之後至 KU，含 gitops IW／JP／JR）＋統計更新＋本檔 | 本工作包交付 |
| `WORKPKG-IW.md`（在 `../hwyuan-gitops/docs/`） | 1.13c Kata annotation 鎖定 VAP apply＋實測拒 | 詳見該檔 |
| `WORKPKG-JP.md`（在 `../hwyuan-gitops/docs/`） | 1.17 VAP 全套測試再跑＋叢集實測生效（大包） | 詳見該檔 |
| `WORKPKG-JR.md`（在 `../hwyuan-gitops/docs/`） | 2.2 SUC Plan `drain` 型別修正（boolean → object）＋ validate | 詳見該檔 |
| `WORKPKG-UA13.md` | Phase 0 文件收尾七項：0.1 決策回填（decisions v0.4＋§七.7 PD 映射）／0.2 Windows AMI＋逐 AZ DryRun 閉環／0.4 盤點複核（Roles 31、attributes 20/5/5）／0.5 Docker 待 owner／0.7 GitHub repos 不能 push（書面化）／0.10 Terraform CI 本機驗證／0.6a PSL 不送——含 `decisions.md` §七＋`STATUS.md`／`CI.md`／`phase0-baseline.md` 標註 | 詳見該檔 |
| `WORKPKG-IQ.md` | WORKPKG-IQ — stack chart 收尾（1.59 單檔 ConfigMap＋seed／1.60 network_mode: service／1.64 相容性実測） | 詳見該檔 |
| `WORKPKG-IX.md` | WORKPKG-IX 報告：2.27 In-Place Pod Resize 實測＋2.28 負載感知排程評估 | 詳見該檔 |
| `WORKPKG-IZ.md` | 工作包 IZ：1.6b 反向代理安全實測＋2.3 濫用防護進階（SNS 串接＋前端） | 詳見該檔 |
| `WORKPKG-JA.md` | WORKPKG-JA — 1.36／1.36a image-inspector／image-importer Kata Job 実跑（完成） | 詳見該檔 |
| `WORKPKG-JE.md` | 工作包 JE：1.37a docker-run-parser 前端精靈整合＋host 參數自動改派專屬節點（2026-12-16） | 詳見該檔 |
| `WORKPKG-JG.md` | WORKPKG-JG — 3.2 滲透測試執行（live lab 環境實測） | 詳見該檔 |
| `WORKPKG-JQ.md` | WORKPKG-JQ：任務 2.1a tenant-backup-api 真 E2E（接真 K8s）＋缺陷修正 | 詳見該檔 |
| `WORKPKG-JV.md` | WORKPKG-JV：Kyverno 現況定稿 — 政策 READY 狀態、legacy 殘餘、矩陣建議 | 詳見該檔 |
| `WORKPKG-JY.md` | WORKPKG-JY：3.10 成本模型更新（EZ 實測基準＋5 節點＋m8i 成本） | 詳見該檔 |
| `WORKPKG-JZ.md` | WORKPKG-JZ — 文件數字最終掃（接 WORKPKG-HM 未解 1–4） | 詳見該檔 |
| `WORKPKG-KA.md` | WORKPKG-KA — 任務 1.10：Loki 日誌收集代理 DaemonSet（promtail）部署＋實測 | 詳見該檔 |
| `WORKPKG-KC.md` | 工作包 KC：1.33 新租戶建立流程 E2E（建 tenant → ns/配額 → 首登） | 詳見該檔 |
| `WORKPKG-KD.md` | WORKPKG-KD：2.22 — plan-controller 新配額實 apply 到 t-* 測試 ns（大包） | 詳見該檔 |
| `WORKPKG-KE.md` | 工作包 KE：1.51 descheduler 実測（5 節點、RemoveDuplicates 驱逐驗證） | 詳見該檔 |
| `WORKPKG-KF.md` | 工作包 KF：3.4 特殊映像再測（privileged／docker.sock／GPU／arm64-only／hostNetwork，5 節點含 KVM 大包） | 詳見該檔 |
| `WORKPKG-KG.md` | WORKPKG-KG — 1.25 專屬節點 Launch Template 模組 validate／plan 實測 | 詳見該檔 |
| `WORKPKG-KH.md` | 工作包 KH：2.13–2.16 Windows 系列可行性再評估（ECR 可 push 後）＋WORKPKG-KH.md | 詳見該檔 |
| `WORKPKG-KI.md` | WORKPKG-KI：1.2 ApplicationSet 実建 — local git repo（file://）讓 Argo 讀 platform（實測完成） | 詳見該檔 |
| `WORKPKG-KJ.md` | WORKPKG-KJ：STATUS-MATRIX 第十版整合（16:24 後 WORKPKG 併入） | 詳見該檔 |
| `WORKPKG-KK.md` | 工作包 KK：結案報告 v6 ＋本工作包紀錄（2026-12-16） | 詳見該檔 |
| `WORKPKG-KL.md` | WORKPKG-KL — BACKLOG 更新（本輪 54 份新工作包複核）＋交付報告 | 詳見該檔 |
| `WORKPKG-KV.md` | 工作包 KV：2.4 自訂網域真 DNS 驗證 E2E（API 建域名→Cloudflare TXT/CNAME→verify）＋清理 | 詳見該檔 |
| `WORKPKG-KW.md` | 工作包 KW：3.3 前 100 映像全量 crane 靜態檢查（1.2-A／B／C） | 詳見該檔 |
| `WORKPKG-KX.md` | WORKPKG-KX — 2.11 Argo CD 500 App 壓測（dummy ApplicationSet list generator） | 詳見該檔 |
| `WORKPKG-KY.md` | WORKPKG-KY：1.65 — S3 site bucket 建置＋CloudFront 再試（dry-run） | 詳見該檔 |
| `WORKPKG-KZ.md` | 工作包 KZ：1.66／1.68 網站內容更新到現況＋架構圖頁更新 | 詳見該檔 |
| `WORKPKG-LA.md` | WORKPKG-LA — 任務 2.25 実作：狀態頁健康檢查工具（讀 FINAL-URLS 23 端點） | 詳見該檔 |
| `WORKPKG-LB.md` | WORKPKG-LB：VAP tenant-image-source 佔位字填真實 ECR host＋實測生效 | 詳見該檔 |
| `WORKPKG-LC.md` | WORKPKG-LC — 任務 2.1b AWS Backup 跨帳號跨 Region：可行性評估＋Lab 実作 | 詳見該檔 |
| `WORKPKG-LD.md` | 工作包 LD：2.8 Sysbox 節點池評估實測（WORKPKG-LD） | 詳見該檔 |
| `WORKPKG-LE.md` | WORKPKG-LE — 0.20a EC2 Image Builder module validate＋Learner Lab 可行性評估 | 詳見該檔 |
| `WORKPKG-LF.md` | WORKPKG-LF：0.21 內部 NLB terraform validate／plan／apply 實測 | 詳見該檔 |
| `WORKPKG-LG.md` | WORKPKG-LG.md — 0.27 CCM 正式環境 enable 配置準備＋validate（2026-12-16） | 詳見該檔 |
| `WORKPKG-LH.md` | WORKPKG-LH — 1.4 Cluster Autoscaler 準備（ASG tag＋IAM policy＋manifest 修正） | 詳見該檔 |
| `WORKPKG-LI.md` | WORKPKG-LI：3.8 叢集重建演練腳本對現況更新＋dry-run | 詳見該檔 |
| `WORKPKG-LJ.md` | WORKPKG-LJ：1.11 節點 join 自動化 — RKE2_TOKEN 注入機制工業化 | 詳見該檔 |
| `WORKPKG-LK.md` | 工作包 LK：0.1–0.4 決策項實測回填（2026-12-16） | 詳見該檔 |
| `WORKPKG-LL.md` | WORKPKG-LL：1.19a／1.15 NP 補測 ＋ GNP egress 封 IMDS（Kata Pod）實測 | 詳見該檔 |
| `WORKPKG-LM.md` | 工作包 LM：1.13b② 相容性矩陣回填＋1.13c `enable_annotations` 白名單註記 | 詳見該檔 |
| `WORKPKG-LN.md` | WORKPKG-LN：Kyverno CEL 政策部署落地＋實測驗證 | 詳見該檔 |
| `WORKPKG-LO.md` | WORKPKG-LO：CI 升級 Kyverno CLI v1.20＋legacy 目錄排除（validate.yml 雙版本）＋文件同步 | 詳見該檔 |
| `WORKPKG-LP.md` | WORKPKG-LP：1.14③ — Kata overhead 定價係數推算（接 JU，基準 $440.87／3.10 成本模型） | 詳見該檔 |
| `WORKPKG-LQ.md` | WORKPKG-LQ：3.9 etcd 還原演練 dry-run 驗証 | 詳見該檔 |
| `WORKPKG-LR.md` | WORKPKG-LR：3.10 定價 v2 重算（依 cost-model $440.87 基準） | 詳見該檔 |
| `WORKPKG-LS.md` | WORKPKG-LS：1.18 DoD「專屬池親和性注入」— MutatingPolicy 部署＋真集群實測 | 詳見該檔 |
| `WORKPKG-LT.md` | WORKPKG-LT：IE 集群實測 6 個 generic-app chart bug 修正（模板層＋回規 unittest） | 詳見該檔 |
| `WORKPKG-LU.md` | WORKPKG-LU：1.16 DoD 決策 memo＋fail-closed 主動測試程序（Quiet Window） | 詳見該檔 |
| `WORKPKG-LV.md` | WORKPKG-LV：Kyverno 文件對齊 v1.20（KYVERNO-CLI-TESTS、README、STATUS） | 詳見該檔 |
| `WORKPKG-LW.md` | WORKPKG-LW.md — 任務 1.57 compose-converter 補〈介面定義 17〉剩餘欄位（2026-12-16） | 詳見該檔 |
| `WORKPKG-LX.md` | WORKPKG-LX — 1.62 stack `:update` 叢集端實測：更新只同步變動服務 | 詳見該檔 |
| `WORKPKG-LY.md` | WORKPKG-LY：1.21a stopSignal 重驗＋1.21b HPA 拡縮重驗 | 詳見該檔 |
| `WORKPKG-LZ.md` | 工作包 LZ：修 BotoSSMClient boto3 Session bug＋離線迴歸測試 | 詳見該檔 |
| `WORKPKG-MA.md` | 工作包 MA：1.27 TTL 雙層守（client-side 上限驗証） | 詳見該檔 |
| `WORKPKG-MB.md` | WORKPKG-MB：Kyverno 政策 apiVersion 統一大包（v1alpha1→v1）＋kyverno test 全綠 | 詳見該檔 |
| `WORKPKG-MC.md` | WORKPKG-MC：已完成項目抽檢（獨立審核） | 詳見該檔 |
| `WORKPKG-MD.md` | WORKPKG-MD — 修 JG 滲透發現（JG-01／02／04／08）：程式修正＋映像重建部署＋live 重測 | 詳見該檔 |
| `WORKPKG-ME.md` | 工作包 ME：test_retention.py 6 失敗修復驗證 → backend 全庫零失敗＋本檔 | 詳見該檔 |
| `WORKPKG-MF.md` | 工作包 MF：1.54 executor 実作（execute 真的搬 pod）＋ cordon/drain 接集群（2026-12-16） | 詳見該檔 |
| `WORKPKG-MG.md` | WORKPKG-MG：descheduler labelSelector 修正（rebalance label）＋集群套用 | 詳見該檔 |
| `WORKPKG-MH.md` | 工作包 MH：雜項文件修正——TF_DIR 複驗＋KUBECONFIG profile 修正＋etcd 自動快照複驗回填 | 詳見該檔 |
| `WORKPKG-MI.md` | WORKPKG-MI：2.12 Terraform env 變數化（staging 前綴）＋validate | 詳見該檔 |
| `WORKPKG-MJ.md` | 工作包 MJ：1.43 後端端點 — `:restart`／`:run-job`／metrics | 詳見該檔 |
| `WORKPKG-MK.md` | WORKPKG-MK：attach 真實 k8s exec client 實作＋tests（task 1.40／IL-2 接線） | 詳見該檔 |
| `WORKPKG-ML.md` | 工作包 ML：HPA `target_utilization` 後端 schema＋migration＋tests | 詳見該檔 |
| `WORKPKG-MM.md` | 工作包 MM：TRUST_SYNC 真 k8s client 接線（2026-12-16） | 詳見該檔 |
| `WORKPKG-MN.md` | WORKPKG-MN — 2.23 purge 排程器実作 | 詳見該檔 |
| `WORKPKG-MO.md` | WORKPKG-MO：0.24 剩餘 — EBS 每日快照落地（DLM 替代方案）＋CRR 跨 Region 複寫評估＋本檔 | 詳見該檔 |
| `WORKPKG-MP.md` | WORKPKG-MP：最終健康表再量測（23 URLs → 27 項端點檢查＋5 節點）→ 更新 FINAL-URLS.md | 詳見該檔 |
| `WORKPKG-MR.md` | WORKPKG-MR：hwyuan-infra 未完 20 項對照最新證據＋補缺口 | 詳見該檔 |
| `WORKPKG-MV.md` | 工作包 MV：STATUS-MATRIX 1.41／1.42／1.43／1.43c 缺口對照與補齊（前端） | 詳見該檔 |
| `WORKPKG-MW.md` | WORKPKG-MW：hwyuan-site 未完 4 項（1.65／1.66／1.67／1.68）對照最新證據＋補缺口 | 詳見該檔 |
| `WORKPKG-MX.md` | WORKPKG-MX — lab/** 13 項收斂（對照最新證據＋補缺口） | 詳見該檔 |
| `WORKPKG-MY.md` | WORKPKG-MY：docs/phase3 未完 19 項對照最新證據＋缺口修補 | 詳見該檔 |
| `WORKPKG-MZ.md` | 工作包 MZ：docs/ops 未完 16 項對照最新證據、補缺口（2026-12-16） | 詳見該檔 |
| `WORKPKG-NA.md` | WORKPKG-NA：Windows 2.13–2.21 未完 8 項對照最新證據＋缺口修訂 | 詳見該檔 |
| `WORKPKG-NB.md` | WORKPKG-NB — 1.6／1.6a／1.6b 現況對照（跨目錄／AWS 唯讀稽核） | 詳見該檔 |
| `WORKPKG-NC.md` | WORKPKG-NC：charts generic-app＋tenant 未完 10 項（1.19–2.19）對照、補缺口 | 詳見該檔 |
| `WORKPKG-ND.md` | WORKPKG-ND — hwyuan-operators（不含 compose-converter）10 項對照＋缺口補齊 | 詳見該檔 |
| `WORKPKG-NF.md` | WORKPKG-NF — hwyuan-portal/backend 15 項唯讀稽核 | 詳見該檔 |
| `WORKPKG-NG.md` | WORKPKG-NG：1.58／1.61 stack chart 唯讀稽核（2026-12-16） | 詳見該檔 |
| `WORKPKG-NV.md` | WORKPKG-NV：STATUS-MATRIX 第十一版整合（2026-12-16 20:45） | 詳見該檔 |
| `WORKPKG-NW.md` | WORKPKG-NW — hwyuan-infra 17 項未完對照＋補缺口（2026-12-16） | 詳見該檔 |
| `WORKPKG-NX.md` | WORKPKG-NX — hwyuan-gitops 未完 15 項對照＋補缺口 | 詳見該檔 |
| `WORKPKG-NY.md` | WORKPKG-NY：hwyuan-operators 未完 8 項對照＋補缺口（2026-12-16 21:0x） | 詳見該檔 |
| `WORKPKG-NZ.md` | WORKPKG-NZ：portal/backend 十一項對照與補缺口（2026-12-16） | 詳見該檔 |
| `WORKPKG-OA.md` | WORKPKG-OA — hwyuan-charts 任務 1.58–1.61 對照＋補缺口（2026-12-16） | 詳見該檔 |
| `WORKPKG-OB.md` | WORKPKG-OB — lab/** 六項未完成對照＋補缺口 | 詳見該檔 |
| `WORKPKG-OC.md` | WORKPKG-OC：docs/phase3 未完 19 項對照＋補缺口 | 詳見該檔 |
| `WORKPKG-OD.md` | 工作包 OD：docs/ops 未完 20 項對照最新證據、補缺口（2026-12-16） | 詳見該檔 |
| `WORKPKG-OE.md` | WORKPKG-OE：hwyuan-site 未完 2 項（1.65／1.67）對照＋補缺口 | 詳見該檔 |
| `WORKPKG-OF.md` | WORKPKG-OF｜1.43c 對照＋補缺口（前端） | 詳見該檔 |
| `WORKPKG-RB-RECOVERY.md` | WORKPKG-RB-RECOVERY — Lab 重啟後 NLB target unhealthy／whoami・grafana 000 根因探查 | 詳見該檔 |
| `WORKPKG-RB2.md` | WORKPKG-RB2｜console.hwyuan.uk 接真 API（修 401）＋前端重設計 | 詳見該檔 |
| `WORKPKG-RC1.md` | WORKPKG-RC1：安全底線 1 — worker IMDS hop limit 降 1 ＋ Calico GNP 封鎖租戶連 IMDS | 詳見該檔 |
| `WORKPKG-RC2.md` | WORKPKG-RC2：安全底線 2 — 關閉公網 6443、kube API 改經 SSM tunnel 存取 | 詳見該檔 |
| `WORKPKG-RC3.md` | WORKPKG-RC3 — RunInstances 重測（消 PD-6 矛盾）＋ 1.4／0.22／0.23 Lab 實測 | 詳見該檔 |
| `WORKPKG-RC4.md` | WORKPKG-RC4：GitOps 真正運作 — 集群內 git source + App-of-Apps + auto-sync 驗證 | 詳見該檔 |
| `WORKPKG-RC5.md` | WORKPKG-RC5｜根碟線上擴容＋分割區擴充＋kubelet 映像 GC 門檻 | 詳見該檔 |
| `WORKPKG-RC6.md` | WORKPKG-RC6 — 文件：決策落地＋待決清單更正（12-17 第二輪拍板） | 詳見該檔 |
| `WORKPKG-RD.md` | WORKPKG-RD｜Demo 四條動線現狀審計（唯讀） | 詳見該檔 |
| `WORKPKG-RF2.md` | 工作包 RF2：後端 API live 實測（2026-12-17） | 詳見該檔 |
| `WORKPKG-RG1.md` | WORKPKG-RG1｜修 RF1／RF2 發現的後端問題 | 詳見該檔 |
| `WORKPKG-RH1.md` | WORKPKG-RH1｜修 RB 探查出的叢集端問題 | 詳見該檔 |
| `WORKPKG-RH2.md` | WORKPKG-RH2：grafana.hwyuan.uk TLS 憑證修復 | 詳見該檔 |
| `WORKPKG-RI.md` | WORKPKG-RI — 把 Cloud 介紹網站公開上線（RD 審計 P0） | 詳見該檔 |
| `WORKPKG-RM.md` | 工作包 RM：管理員（operator）token 取得文件＋目前有效 token（2026-12-17） | 詳見該檔 |
| `WORKPKG-RP.md` | WORKPKG-RP：限定 email 註冊（域名白名單） | 詳見該檔 |
| `WORKPKG-RX.md` | WORKPKG-RX：修 RC1 副作用 — IMDS 依賴元件遷到控制節點 | 詳見該檔 |
| `WORKPKG-RY.md` | WORKPKG-RY｜Argo CD auto-sync 端到端補驗＋Grafana 密碼明文修正 | 詳見該檔 |
| `WORKPKG-RZ.md` | WORKPKG-RZ｜後端 DB 持久化（SQLite 搬 PVC） | 詳見該檔 |
| `WORKPKG-SC.md` | WORKPKG-SC｜介紹網站「服務狀態」動態化（cloud.hwyuan.uk/status） | 詳見該檔 |
| `WORKPKG-SD.md` | WORKPKG-SD — Hosted UI /signup 白名單域名可用性確認 | 詳見該檔 |
| `WORKPKG-SV.md` | WORKPKG-SV — STATUS-MATRIX 第十二版：依 12-16／12-17 決策重新分類＋併入 20:45 後新證據 | 詳見該檔 |
| `WORKPKG-SW.md` | 工作包 SW：Demo 端到端驗收（WORKPKG-SW） | 詳見該檔 |
| `WORKPKG-SX.md` | 工作包 SX：把 yuenhowai20050213@gmail.com 升級成 admin（加入租戶池 `operators` 群組）（2026-12-17） | 詳見該檔 |
| `WORKPKG-SZ.md` | WORKPKG-SZ — 恢復租戶池 AutoVerifiedAttributes=['email'] ＋白名單域名註冊全流程驗證 | 詳見該檔 |
| `WORKPKG-TA.md` | WORKPKG-TA｜讓使用者能登入 admin.hwyuan.uk（operators 池） | 詳見該檔 |
| `WORKPKG-TB.md` | WORKPKG-TB：admin.hwyuan.uk 認證後 404 修復＋真資料後台接線（2026-12-17） | 詳見該檔 |
| `WORKPKG-UA1.md` | WORKPKG-UA1 — hwyuan-infra terraform（A）：0.11／0.12／0.13／0.14／0.14a／0.15／0.16／0.18／0.20a | 詳見該檔 |
| `WORKPKG-UA10.md` | WORKPKG-UA10（2026-12-17）：1.43c 前端營運總覽收尾 | 詳見該檔 |
| `WORKPKG-UA11.md` | WORKPKG-UA11｜hwyuan-site 1.67 自動部署（2026-12-17） | 詳見該檔 |
| `WORKPKG-UA12.md` | WORKPKG-UA12 — docs/phase3 測試 7 項補做包（3.1／3.1a／3.2／3.3／3.4／3.7／3.12） | 詳見該檔 |
| `WORKPKG-UA14.md` | WORKPKG-UA14 — docs/evaluations 四項回填（任務 2.8／2.9／2.10／2.11） | 詳見該檔 |
| `WORKPKG-UA2.md` | WORKPKG-UA2｜hwyuan-infra B：0.21／0.25／0.27／2.12 殘項補完 | 詳見該檔 |
| `WORKPKG-UA3.md` | WORKPKG-UA3｜lab/**＋1.11a／1.12 實測（0.20、1.11、1.25、1.55、1.11a、1.12） | 詳見該檔 |
| `WORKPKG-UA4a.md` | WORKPKG-UA4a — hwyuan-gitops 前半（任務 1.1 / 1.2 / 1.8 / 1.9） | 詳見該檔 |
| `WORKPKG-UA4b.md` | WORKPKG-UA4b — hwyuan-gitops 後半（任務 1.10 / 1.13c / 1.51 / 2.2） | 詳見該檔 |
| `WORKPKG-UA5.md` | WORKPKG-UA5｜邊緣安全三項：1.6 console ALB+WAF／1.6a 營運後台 HTTPS／1.6b 反向代理安全 | 詳見該檔 |
| `WORKPKG-UA6.md` | WORKPKG-UA6：hwyuan-operators 8 項補缺口 | 詳見該檔 |
| `WORKPKG-UA7.md` | WORKPKG-UA7｜portal/backend A：1.31／1.36b／1.38／1.40／1.49／1.62／2.3／2.4 | 詳見該檔 |
| `WORKPKG-UA9.md` | WORKPKG-UA9 — hwyuan-charts 1.58／1.61 真集群實測 | 詳見該檔 |
| `WORKPKG-UB.md` | WORKPKG-UB — 全站「真實性」審計（Demo 不可用示意） | 詳見該檔 |
| `WORKPKG-UE.md` | WORKPKG-UE — Lab session 重啟復原（voc-cancel-cred 事故，2026-12-17 第二次） | 詳見該檔 |
| `WORKPKG-V1b.md` | WORKPKG-V1b：POST /v1/apps 真部署驗證（接續 V1） | 詳見該檔 |
| `WORKPKG-V2.md` | WORKPKG-V2：EBS CSI 資料面修復 — 驗證與記錄（hop=2 + GNP 當前組合） | 詳見該檔 |
| `WORKPKG-V5.md` | 工作包 V5：/v1/admin/invites 走真 Cognito（boto3 後端） | 詳見該檔 |
| `WORKPKG-W1.md` | WORKPKG-W1｜UA5 續：ALB 邊緣規則／WAF／TG targets／登入 E2E | 詳見該檔 |
| `WORKPKG-W2.md` | 工作包 W2 — UA6 残項目（0.28／1.27a／1.26／1.36a） | 詳見該檔 |
| `WORKPKG-W3.md` | WORKPKG-W3｜admin 後端殘缺：UA10-B1/B2/B4/B5（2026-12-17） | 詳見該檔 |
| `WORKPKG-W5.md` | WORKPKG-W5｜UA12 續：3.7 壓力測試（非 k6）＋ 3.1 隔離探針實測 | 詳見該檔 |
| `WORKPKG-W6.md` | WORKPKG-W6｜UA14 續：2.8 Sysbox 受控重測與衝突評估 | 詳見該檔 |
| `WORKPKG-X2.md` | WORKPKG-X2｜1.58 Argo 門控 workaround（seeder Job 計數 bug）→ Argo 全鏈路 Synced | 詳見該檔 |
| `WORKPKG-X3.md` | WORKPKG-X3 — docs/DEMO-WALKTHROUGH.md 更新至 2026-12-17 最新實況（真登入真部署真操作） | 詳見該檔 |
| `WORKPKG-X4.md` | WORKPKG-X4：修 VAP `tenant-runtimeclass-and-nodes` 阻擋 finalizer patch | 詳見該檔 |
| `WORKPKG-Y1.md` | WORKPKG-Y1 — STATUS-MATRIX 第十三版整合（併入 04:07 後 UA／V／W／X 各批升等證據） | 詳見該檔 |
| `WORKPKG-Y2.md` | WORKPKG-Y2｜STATUS-MATRIX 第十三版補併（v13.1） | 詳見該檔 |
| `WORKPKG-Z1.md` | WORKPKG-Z1 — Lab session 重啟復原（voc-cancel-cred 事故後，W7c 交接） | 詳見該檔 |
| `WORKPKG-Z2.md` | 工作包 Z2｜最終 DEMO 復測報告 | 詳見該檔 |
| `WORKPKG-NE.md`（在 `../hwyuan-gitops/docs/`） | WORKPKG-NE — hwyuan-gitops 未完 12 項對照與缺口補完 | 詳見該檔 |

> 注：T 包掃描時為 16 份（C／D／G 尚未產出）；U 包時 21 份；AR 包複核時 docs/ 37 份；CM 包複核時 docs/ 內 WORKPKG 共 71 份；FE 包複核（2026-12-16 15:45 掃描快照）：docs/ 內 WORKPKG 共 144 份（含 FE 本檔；BJ／BK／BP／BZ 等 CM 後平行產出已補收），另 `../hwyuan-gitops/docs/` 有 F／Y／BL／BT／DL 共 5 份，全 repo 共 149 份。此計數為掃描快照，其後新派工作包（掃描時已有 EG／EH／EO／ES／EU／EY／FG 等持續產出）請由下一整合包回收。編號缺口清單見 `WORKPKG-GAPS.md`（工作包 FC 產出）。
> GP 包複核（2026-12-16 16:23 掃描快照）：docs/ 內 WORKPKG 共 197 份（含 GP 本檔）；另 `../hwyuan-gitops/docs/` 5 份，全 repo 共 202 份。CO／DY／EQ／ER／ET／GA–GI／GK／GM／GN／GR 等平行產出已補收；其後新包請由下一整合包回收（沿用 WORKPKG-GAPS.md 機制）。
> KM 包複核（2026-12-16 17:36 掃描快照）：docs/ 內 WORKPKG 共 261 份（含 KM 本檔）；另 `../hwyuan-gitops/docs/` 8 份（新增 IW／JP／JR），全 repo 共 269 份。FR 之後至 KU（含 KB／KN／JW／KU 等）平行產出已全數補收；其後新包請由下一整合包回收（沿用 WORKPKG-GAPS.md 機制）。
> UA13 包複核（2026-12-17 掃描快照）：`docs/` 內 WORKPKG 共 382 份（含 `WORKPKG-UA13.md`）；上列 261／269 為舊快照口徑，其後平行產出之差異由下一整合包回收（沿用 WORKPKG-GAPS.md 機制）。
> Z3 包複核（2026-12-17 掃描快照）：`docs/` 內 WORKPKG 共 411 份；另 `../hwyuan-gitops/docs/` 9 份（新增 NE），全 repo 共 420 份。本輪補收 UA13 註記之後平行產出之 148 份（V／W／X／Y／Z 系列）；上列 382／261／269 為舊快照口徑，其後差異由下一整合包回收（沿用 WORKPKG-GAPS.md 機制）。
> UA13 包複核（2026-12-17 掃描快照）：`docs/` 內 WORKPKG 共 382 份（含 `WORKPKG-UA13.md`）；上列 261／269 為舊快照口徑，其後平行產出之差異由下一整合包回收（沿用 WORKPKG-GAPS.md 機制）。


## owner-actions/ — 使用者操作包（2 份，工作包 FG 產出）

| 檔案 | 內容 |
|---|---|
| `owner-actions/0.5-dockerhub.md` | 0.5 Docker Hub 上游帳號與 PAT — 使用者逐步操作包 |
| `owner-actions/0.6a-psl.md` | 0.6a Public Suffix List（PSL）申請 — 使用者逐步操作包 |

## windows/ — Windows Server 支援（7 份 md＋1 份 userdata 腳本）

| 檔案 | 內容 |
|---|---|
| `windows/README.md` | Windows Server 2022 支援設計總覽（2.13–2.21，Phase 2 預演範圍；v0.2，工作包 BO 更新） |
| `windows/2.13-image-import.md` | Windows 映像匯入交付（工作包 BO） |
| `windows/2.14-launch-template.md` | Windows Launch Template 與 AMI 交付（工作包 BO） |
| `windows/2.15-calico-windows.md` | Calico on Windows 驗證交付（工作包 BO） |
| `windows/2.16-ecr-pull.md` | Windows ECR 拉取交付（工作包 BO） |
| `windows/2.20-monitoring-logs.md` | Windows 監控與日誌交付（工作包 BO） |
| `windows/2.21-image-compat.md` | Windows 映像相容性測試交付（工作包 BO） |
| `windows/userdata/windows-rke2-agent.ps1` | Windows 節點 userdata 腳本 |

## pentest/ — 內部滲透自查（6 份：3 py＋2 sh＋1 md；工作包 BP／3.2）

| 檔案 | 內容 |
|---|---|
| `pentest/test_ssrf.py` | image-inspector 與 image-importer SSRF 防護測試 |
| `pentest/test_node_broker_iam.py` | node-broker IAM 模擬測試（純 mock，不連 AWS） |
| `pentest/RESULTS.md` | 3.2 內部滲透自查 — 結果表（工作包 BP） |
| `pentest/test_auth_bypass.py` | auth bypass 測試（純 mock，不連 AWS） |
| `pentest/run_all.sh` | 滲透自查腳本彙整執行 |
| `pentest/exposure_probe.sh` | 暴露面探測腳本 |

## 相關但不在 docs/ 的索引點

- 任務總狀態：`../STATUS-MATRIX.md`
- 各 repo：`../hwyuan-*/STATUS*.md`、`../hwyuan-*/VERIFY.md`
- 部署記錄：`../lab/DEPLOY_STATE.md`、`../lab/APPLY_STATE.md`、`../lab/AWS_RESOURCES.md`、`../lab/SITE-STATE.md`
- Kyverno 政策實測：`../hwyuan-gitops/KYVERNO-CLI-TESTS.md`
