# 工作包 OD：docs/ops 未完 20 項對照最新證據、補缺口（2026-12-16）

- **日期**：2026-12-16（Asia/Taipei）
- **範圍**：`STATUS-MATRIX.md`（第十一版，20:45）20 個非完成列（0.1、0.2、0.4、0.5、0.6a、0.7、0.10、1.47、2.14、2.15、2.16、2.17、2.18、2.20、2.21、2.22、2.23、2.24、2.25、2.26）↔ `plan/docs/tasks.md`（v0.11）DoD ↔ 最新 WORKPKG 證據比對；缺口修補限 `docs/ops/**`、`docs/*.md`、`docs/windows/**`。
- **規則遵守**：未改 `STATUS-MATRIX.md`；未刪除或搬移任何檔案；未寫入任何金鑰／憑據；⚠️ Lab 已於 19:26 中斷，本包判定**不依賴叢集**，僅引用既有 WORKPKG 之實測記錄；同一步驟失敗未達 3 次。
- **前包銜接**：MZ（ops 16 項）、NV（第十一版整合）、NA（2.16／2.17）、LK（0.1–0.4）、LN（准入）、KH（Windows 實測）、I（2.18）、CJ→FN→HO→KD（2.22）、IN／MN（2.23／2.24／2.26）、LA（2.25）、Z（1.47）、BO（2.14–2.21 交付檔）、CZ／DX／P／O／GW（0.7／0.10）。經逐包查證，NV §8 所稱「未逐列回收」之 KW／MK／LO／MD／IQ／LL／MY 等包均**不主張**本 20 項之升等（grep 命中皆為版本號巧合）。

## 一、逐項判定（20 項）

判定語意：**維持**＝矩陣現況正確、文件已對齊或缺口屬外部動作／owner 拍板，文件層無可修；**修補**＝文件落後於證據，已於本包修正（見§二）。

| # | 任務 | 矩陣（v11） | 判定 | 依據與殘餘缺口 |
|---|---|---|---|---|
| 1 | 0.1 決策矩陣 | 部分 | 維持 | `decisions.md` 26 項草稿齊全；LK 複測一致；全部待**使用者拍板**（A1–A3 等），非文件缺口 |
| 2 | 0.2 區域執行基准 | 部分 | 維持 | DryRun 已回填 `decisions.md` §六.1（LK）；殘餘：Windows Server 2022 AMI 未測、逐 AZ 未測（需叢集／Lab，已中斷） |
| 3 | 0.4 帳號安全基準 | 部分 | 維持 | 唯讀盤點已回填 §六.3（LK）；殘餘：root MFA／Identity Center／CloudTrail／Budgets／Service Quotas 需**正式帳號** |
| 4 | 0.5 Docker 訂閱 | 未開始 | 維持 | `decisions.md` #14（D2＋B6）Team／Business【推定】待拍板；PAT 未建——owner 動作，無文件缺口 |
| 5 | 0.6a PSL 提交 | 未開始 | 維持 | `decisions.md` #6（D3＋B5）；提交 `_psl.apps.hwyuan.uk`／`_psl.tcp.hwyuan.uk` TXT 屬**對外動作**，待使用者確認 |
| 6 | 0.7 repo 建立 | 部分 | 維持 | 6 repo 骨架＋workflows 就緒；CZ 掃描、DX `.gitignore` 補強完成；殘餘：建 repo／push 需 GitHub 憑據與 owner 決定（GW BL-075 git init 策略定案未執行） |
| 7 | 0.10 terraform CI | 部分 | 維持 | `terraform.yml` 已寫、lint 通過；殘餘：依賴 0.7（repo 建立）＋0.9（OIDC） |
| 8 | 1.47 金流骨架 | 部分 | 維持 | Z：支付後端骨架＋mock provider（240→267 passed，`data/abuse.yaml`、`abuse.py`、PhoneVerification、MockSmsSender）；殘餘：服務商待 A14、**未真接外部金流**（全域規則）；儲值回呼／退款／失敗流程僅 mock 層有紀錄 |
| 9 | 2.14 Launch Template | 部分 | 維持 | BO：LT＋userdata 交付範本；KH DryRun 通過；殘餘：Image Builder／IAM role 建立 AccessDenied、無 Windows 節點可實測 |
| 10 | 2.15 Calico Windows | 部分 | 維持 | BO：互通測試範本＋NetworkPolicy 4 案；殘餘：無 Windows 節點、集群為 rke2-canal 非 Calico，未實測 |
| 11 | 2.16 ECR pull | 部分 | 維持 | KH：ECR push／pull 實測通過、token 12h（E23）、LabRole ECR 唯讀、數據面已解凍（E22）；`2.16-ecr-pull.md` v1.1 已升方案 A 為首選候選（E24 官方 Windows 二進位存在）；殘餘：無 Windows 節點实測 pull-through |
| 12 | 2.17 RuntimeClass＋准入 | 部分 | 維持＋**修補** | NA：`windows-validate` CEL 化＋真 apply、READY=true、HostProcess DENY 集群實測（LN probe）；殘餘：VAP Windows 分支未實作、`windows-2022` RC 集群未部署、mutate 親和性注入未 Windows 專項實測。**文件缺口**：`windows/README.md` 檔頭仍稱「2.17–2.19 仍為設計」，與 §6 現況更新矛盾→已修 |
| 13 | 2.18 node-broker Windows | 部分 | 維持 | I：SUPPORTED_OS 含 windows（22 tests）；殘餘：真集群建立／回收未測、`iam:CreateRole` AccessDenied（KH E16） |
| 14 | 2.20 監控日誌 | 部分 | 維持 | BO：監控設計＋交付檔；殘餘：containerd-on-Windows 日誌路徑【不確定】、無 Windows 節點可測 |
| 15 | 2.21 映像驗收 | 部分 | 維持 | BO：驗收設計＋交付檔；殘餘：依賴鏈最長（2.13–2.19 未全收斂），5 映像健康檢查與非 2022 拒斥未實測 |
| 16 | 2.22 方案與配額 | 部分 | 維持＋**修補** | CJ→FN→HO→KD：plan-controller 已實作＋集群實測（ns `t-kd22-apply` 6 方案全 exit 0、38 tests）；`plans-and-quotas.md` v0.2 已含 HO 配額下修；殘餘：reconciler 自動觸發未實作（KD 未解 #1）、既有租戶 ns 舊 quota 未遷移、B3 大小檢查未入 CEL／VAP、方案代號不一致（文件 `ded-*` vs plans.yaml `dedicated-*`）、`tenants.plan` 欄位不存在（B5）、價格全 null。**文件缺口**：`pending-decisions.md` B3／B4 現況落後→已修 |
| 17 | 2.23 日誌稽核保留 | 部分 | 維持＋**修補** | IN：retention API 全套（policies／purge／legal-holds）；MN：purge 排程器落地（CLI `python -m app.retention_purge --once／--loop`、`RETENTION_PURGE_ENABLED` opt-in、CronJob manifest `hwyuan-gitops/platform/retention-purge/`、dry-run 預設、legal hold 409、26 tests、全量 550 passed、migration `f5e6d7c8b9a0`、`created_at` 索引已補）；殘餘：A5／A6 法規年限待法務、B8 infra placeholder、CronJob 映像暫用 `:latest`。**文件缺口**：`retention-policy.md` §3.4 仍標「schema／欄位名待確認」「建議以排程 job 執行」→已修；`pending-decisions.md` B9「purge 待實作」已過時→已修 |
| 18 | 2.24 帳號刪除匯出 | 部分 | 維持＋**修補** | IN：`GET /v1/export`（同步 JSON 含 audit_logs）＋`DELETE /v1/tenants/me`（dry-run 盤點、`deleted` 永遠 False）＋`GET /v1/tenants/me/audit-logs`；殘餘：30 天冷靜期／取消刪除／清除 worker 未實作（A8）、ECR prefix 實作用 `tenant.namespace` 與文件 `tenants/<租戶>/` 不一致、打包機制（B17）、備份匯出（B18）。**文件缺口**：`account-deletion.md` §3.3 仍以 job 制 `POST /v1/export` 為設計主體、與實作 `GET` 不符（B17 指稱「文件需對齊」）；且檔內有兩個「## 6」標題→已修（§3.3 對齊實作、標題重編為 §7／§8、`pending-decisions.md` A8／A9／B17／B18 出處連動更新） |
| 19 | 2.25 SLA 狀態頁 | 部分 | 維持 | LA：`status_check.py` 23 端點＋`status-report.html/json`，實測 23/23 🟢（2026-12-16 17:38 CST）；`sla-and-status.md` §6 已含盤點；殘餘：A10 SLA 數字、A11 網域／CloudFront、A12 支援窗口、A13 工單——皆 owner 拍板 |
| 20 | 2.26 成本保護 | 部分 | 維持 | `cost_guard.py`（`check_egress`，預設月 500 TWD／出網 100GB→PAUSE）＋IN 三端點（`GET/POST /v1/admin/cost-guard`、`/check`、`/{tenant_id}/resume`，audit `cost_guard.pause/resume`）；`cost-protection.md` §7 已含盤點；殘餘：用量資料源未接入、狀態 process-local、B11 CNI bandwidth、B12 OpenCost、B13 門檻拍板、B14 Budgets、B15 通知 |

**小結**：20 項全數**維持**矩陣 v11 判定（18 部分＋2 未開始），**無升等**——升等障礙屬（a）owner／法務拍板（A 類）、（b）對外動作（PSL、repo push、金流）、（c）Lab／集群實測需求（19:26 已中斷，且 Lab 本身無 Windows 節點／正式帳號權限）。文件層缺口已修 6 檔（見§二）。

## 二、文件缺口修補清單（本包實際修改）

| 檔案 | 修補內容 | 對應判定項 |
|---|---|---|
| `docs/ops/pending-decisions.md` | 升版 v1.1；B3 補 LN 准入框架已落地事實；B4 由「無 controller」更新為「controller 已集群實測、殘餘自動觸發＋未遷移」；B9 由「purge 待實作」更新為已實作（IN＋MN 細節）＋殘餘；B17 標記 §3.3 已對齊；A8／A9／B17／B18 出處欄 §7→§8 連動 | 2.22、2.23、2.24 |
| `docs/ops/account-deletion.md` | §3.3 對齊實作（`GET /v1/export` 為準、job 制改列 Phase 2 選項【推定】）；修复兩個「## 6」重複標題（實作現況→§7、待確認事項→§8）；§7 盤點表「文件需對齊」欄更新為已對齊 | 2.24（B17） |
| `docs/ops/retention-policy.md` | §3.4 移除「schema／欄位名待確認」「建議以排程 job」過時標記，補 WORKPKG-OD 更新註（schema 已確認、purge 已實作、migration／索引） | 2.23（B9） |
| `docs/windows/README.md` | 檔頭狀態行「2.17–2.19 仍為設計」修正為「2.17 已部分實作（CEL 化＋apply＋DENY 實測，見 §6）；2.18／2.19 仍為設計」 | 2.17 |
| `docs/STATUS.md` | 2.22–2.26 明細列與待辦行更新（補 plan-controller／retention purge／export API／status_check／cost_guard 已實作事實與殘餘，加〔WORKPKG-OD 註〕） | 2.22–2.26 |
| `docs/STATUS-PHASE2-DOCS.md` | 2.22–2.26 表列狀態與行數更新（plans 143→167、retention 178→180、account-deletion 102→104），狀態欄加〔WORKPKG-OD 註〕 | 2.22–2.26 |

**未修（判定為非文件缺口或超範圍）**：`decisions.md` 之 #6／#14（已含 D3＋B5／D2＋B6 映射，待 owner 拍板，非落後）；`INDEX.md` 未收錄 NV 後之 WORKPKG（屬整合包 KM 職責慣例，NV 自身亦未收錄，本包跟進惯例不動）；`plans-and-quotas.md` 方案代號不一致（`ded-*` vs `dedicated-*`）——已在 pending-decisions B4／矩陣證據中標記，改 plans.yaml 屬 backend 範圍、改文件側會與代码不符，留待工程收斂。

## 三、驗證

- 修改僅及 `docs/ops/**`、`docs/*.md`、`docs/windows/**`（6 檔），`git status` 確認 `STATUS-MATRIX.md` 未被觸碰。
- `pending-decisions.md` 內部參照（A8／A9／B17／B18→§8）與 `account-deletion.md` 新標題編一致；無殘留指向舊「## 6 實作現況」之參照。
- 所有升等引用之 WORKPKG 編號（LK／KH／NA／LN／CJ／FN／HO／KD／IN／MN／LA／Z／BO／CZ／DX／GW）均存在於 `docs/`；未引用任何叢集新實測（Lab 已中斷）。
- 未寫入金鑰／憑據／連線字串。

## 四、移交

1. **owner／法務**：A1–A3（價格）、A5／A6（法規年限）、A8（冷靜期）、A10–A14（SLA／狀態頁／支援／工單／金流商）、#6 PSL、#14 Docker 訂閱——20 項中 12 項之最終收斂按鍵。
2. **工程**：2.22 reconciler 自動觸發＋舊 ns quota 遷移＋B3 大小規則入 CEL／VAP；2.23 CronJob digest 錨定；2.24 冷靜期／清除 worker＋ECR prefix 統一；2.26 用量資料源接入。
3. **集群恢復後**：0.2 Windows AMI／逐 AZ、2.14–2.18／2.20／2.21 之 Windows 實測鏈（需 Windows 節點）。