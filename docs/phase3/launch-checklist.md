# 上線前檢查清單（任務 3.12：上線檢查與公開）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 依據：tasks.md 3.12 DoD——條款上線、PSL 已收錄或已提交、監控告警齊全、備份驗證、濫用防護基線運作、金流正式環境、`console.hwyuan.uk` 對外開放。
>
> 使用方式：每項勾選前附證據（指令輸出、截圖路徑、文件連結）；任一項未達標**不得**對外開放。標記 `[待確認]` 者需營運者決定；需要對外發送／修改正式設定的操作，一律先取得使用者確認。
>
> **狀態標註（工作包 AH，2026-12-16 一致性檢查時盤點）**：每項附「狀態：✅完成／🟡部分／❌未完成」與依據。狀態為文件面盤點結果，非對外承諾；回填依據見各項括號。
>
> **更新（工作包 CL，2026-12-16）**：依 AH 之後推进之 WORKPKG（BB、BH、BN、BL、BF、AZ、BA、BS、BQ、AX、BR、BU、BV、BY、BT 等）逐項重盤 31 項狀態並加日期；見 `docs/WORKPKG-CL.md`。
> **更新（工作包 JK，2026-12-16）**：CL 之後逐項對現況複核（含 AWS CLI／kubectl／openssl／curl 實查，並納入口照 CL 之後交付之 WORKPKG-EE／HN／ID／IH 等新證據）；狀態變更 4 項：2.2 🟡→✅、4.4 ❌→🟡、5.2 ❌→🟡、5.4 ❌→🟡；另修正 CL 對 chaos-tests.md 之過期判斷。合計 **7✅／12🟡／12❌**；逐項依據見 `docs/WORKPKG-JK.md`。

## 狀態總表

> JK 重盤（2026-12-16）：CL 總表為 6✅／10🟡／15❌；本輪 2.2 🟡→✅、4.4 ❌→🟡、5.2 ❌→🟡、5.4 ❌→🟡，其餘項複核無狀態變化。

| 類别 | 項數 | ✅ | 🟡 | ❌ |
|---|---|---|---|---|
| 1. 法律與條款 | 4 | 0 | 0 | 4 |
| 2. 監控與告警 | 4 | 1 | 1 | 2 |
| 3. 備份與災難復原 | 6 | 3 | 1 | 2 |
| 4. 安全與濫用防護 | 6 | 2 | 2 | 2 |
| 5. 金流與計費 | 4 | 0 | 3 | 1 |
| 6. 對外公開 | 4 | 1 | 2 | 1 |
| 7. 文件與交接 | 3 | 0 | 3 | 0 |
| **合計** | **31** | **7** | **12** | **12** |

---

## 1. 法律與條款

- [ ] 服務條款／隱私政策已上線（`docs/legal/` 內容已部署至公開網址）`[待確認：公開路徑]`
  - 狀態：❌未完成（2026-12-16 CL 複核，無變化）——`docs/legal/` 有 4 份文件（terms-of-service、privacy-policy、acceptable-use-policy、abuse-report-process）但皆為 **v0.1-draft、尚未生效、需律師審閱**（各檔首行標記）；未部署至公開網址。
  - 狀態（JK 複核 2026-12-16）：❌無變化——`docs/legal/` 4 檔 mtime 2026-12-16 12:41 後未再更新，仍為草稿；無公開網址部署證據。
- [ ] 條款版本與生效日期已標註；舊版本留存
  - 狀態：❌未完成（2026-12-16 CL 複核，無變化）——草稿有版本號（v0.1-draft）與日期（2026-12-16），但**尚未生效**、無舊版本可留存；生效日期待定。
  - 狀態（JK 複核 2026-12-16）：❌無變化——同項 1.1；生效日期仍待定。
- [ ] PSL（Personal Service Level／服務水準協議相關文件，以 plan 實際定義為準 `[待確認]`）已收錄或已提交
  - 狀態：❌未完成（2026-12-16 CL 複核，無變化）——`docs/DECISIONS-LOG.md` #6：提交 `apps.hwyuan.uk`、`tcp.hwyuan.uk` 私有區段為定案方向，但**提交動作屬對外操作、待使用者確認**（任務 0.6a，尚未執行）。注意：WORKPKG-BB 已完成 apps／tcp／node 之 Route 53 委派（0.14），與本項 PSL 提交為不同動作。
  - 狀態（JK 複核 2026-12-16）：❌無變化——CL 之後無新工作包執行 PSL 提交（屬對外操作、仍待使用者確認）。
- [ ] 租戶註冊流程含條款同意紀錄（可稽核）
  - 狀態：❌未完成（2026-12-16 CL 複核，無變化）——入口網站公網入口雖已存在（§6），但註冊流程含條款同意紀錄（可稽核）之上線證據未見；同意紀錄機制未驗證。
  - 狀態（JK 複核 2026-12-16）：❌無變化——CL 之後無註冊同意紀錄機制之上線或驗證證據。

## 2. 監控與告警

- [ ] 監控齊全：節點、控制面、租戶服務、計費管線均有指標與dashboard
  - 狀態：🟡部分（2026-12-16 重盤，WORKPKG-CL）——kube-prometheus-stack **已部署**（WORKPKG-BL：Prometheus 26/29 targets up、Grafana、Alertmanager、Loki 2/2 Running，`hwyuan-gitops/platform/monitoring/`）；OpenCost **已部署**（WORKPKG-AZ：helm 2.5.36、2/2 Running、`/allocation?window=1h` 回 89 筆／12 namespaces）。缺口：計費管線 cloudCost 停用（無 IRSA）、AWS 帳單比對未做；租戶服務專用 dashboard 無設定證據。
  - 狀態（JK 複核 2026-12-16）：🟡無變化——kubectl 實查：monitoring ns 10 pods Running；缺口（cloudCost 停用無 IRSA、帳單比對、租戶專用 dashboard）未變。
- [ ] 告警規則已部署且測試觸達（通知渠道實際收到測試告警）
  - 狀態：🟡部分（2026-12-16 重盤，WORKPKG-CL）——Alertmanager 隨 kube-prometheus-stack 部署（WORKPKG-BL）；但 SNS topic `hwyuan-platform-alerts` 仍**無訂閱者**（`docs/abuse-baseline.md` §3.4，2026-12-16 复查）、無端到端測試告警送達驗證。
  - 狀態（JK 複核 2026-12-16）：✅完成——WORKPKG-ID 已補告警送達链路：`hwyuan-platform-alerts`／`hwyuan-abuse-alerts` 各一筆**已確認 SQS 訂閱**（本包 `aws sns list-subscriptions-by-topic` 複查：SubscriptionArn 非 PendingConfirmation，另含 queue policy 僅允許對應 topic 投递）；publish→topic→SQS **端到端實收完整 payload ×3**（ID probe 4／5＋platform probe）；GuardDuty→EventBridge 分流規則 ENABLED、`test-event-pattern` 複核符合設計；abuse-worker 以真實投递 envelope 跑通 NOTIFY／DISABLE_APP／DISABLE_TENANT（50 tests passed）。殘留缺口：email 訂閱（`112021004@live.asia.edu.tw`）仍 PendingConfirmation（需人工點連結）；Alertmanager→SNS 串接與值守分級未定義（見 2.3）；既有 3 筆真實 findings 早於訂閱建立、SNS 不回放，其後新 finding 才会走完整链路。
- [ ] 告警分級與值守窗口定義（`docs/ops/sla-and-status.md`）
  - 狀態：❌未完成——文件存在但為 **v0.1-draft**，SLA 數字、賠償比例、值守窗口皆【推定】未经使用者拍板；且 Phase 1 单一控制節點前提不承諾 SLA（同檔 §1）。
  - 狀態（JK 複核 2026-12-16）：❌無變化——`docs/ops/sla-and-status.md` 首行仍標【草稿】v0.1-draft、SLA 數字皆【推定】（本包 head 實查，mtime 12:37 後未更新）。
- [ ] 入口網站狀態頁上線（可用／Degraded／維護）
  - 狀態：❌未完成（2026-12-16 CL 複核，無變化）——console.hwyuan.uk 公網入口雖已存在（§6），但入口網站內之狀態頁（可用／Degraded／維護）上線證據未見；`hwyuan-site` 之 status 頁屬靜態範例、非正式上線。
  - 狀態（JK 複核 2026-12-16）：❌無變化——CL 之後無正式狀態頁上線證據。

## 3. 備份與災難復原

- [ ] etcd 備份驗證：S3 快照存在且可列出（`aws s3 ls s3://hwyuan-rke2-etcd-snapshots/ --recursive | tail`）
  - 狀態：🟡部分（2026-12-16 重盤，WORKPKG-CL）——**单次快照已上 S3 並驗證**（WORKPKG-BA：`s3://hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/etcd-verify-ip-172-31-8-178-1797400995`，179,626,016 bytes；WORKPKG-BQ 實測下載一致、`etcdutl snapshot status` HASH 80294e66／REVISION 417,136／4,252 keys、restore dry-run RC=0，`lab/ETCD-SNAPSHOT-TEST.md`、`lab/DR-TEST.md`）。缺口：每小時排程 cron **未安裝**、每日 EBS 快照與 CRR 未做；實際 bucket 名與 runbook 設計值 `hwyuan-rke2-etcd-snapshots` 不同。
  - 狀態（JK 複核 2026-12-16）：🟡無變化——實查 `s3://hwyuan-rke2-etcd-snapshots/` 仍**不存在**（ListObjectsV2 回 NoSuchBucket）；快照仍在 `s3://hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/etcd-verify-…-1797400995`（179,626,016 bytes，`aws s3 ls --recursive` 實列）；每小時排程 cron 與每日 EBS 快照仍未安装。
  - 狀態（BG6 重盤 2026-12-17）：**🟡→✅（建議升等，有條件）**——每小時自動快照已安裝且持續驗證：rke2 `etcd-s3`（cron `0 * * * *`、retention 24；WORKPKG-IO 落地、MH 首觸發實測）本包實查 S3 `etcd/ip-172-31-8-178/` 共 17 物件、今日 10:00／11:00／12:00／13:00／**14:00:26**（130,506,784 B，節點重啟後仍成功）連續五小時；DoD「S3 快照存在且可列出」達成。殘留（不阻擋本項）：每日 EBS 快照、CRR（3.3 另案）、新桶 `hwyuan-etcd-snapshot` 仍空（JH 殘留）。詳見 `docs/WORKPKG-BG6.md` §1.1。
- [x] 還原演練已執行或已排程（3.8／3.9 至少完成 dry-run；實測記錄見 `docs/phase3/dr-drills.md`）
  - 狀態：✅完成（dry-run 門檻，2026-12-16，WORKPKG-CL）——etcd 快照 restore **dry-run 已實測通過**（WORKPKG-BQ：`etcdutl snapshot restore --dry-run` RC=0；DR 腳本 DRY_RUN 驗證，11 項實測 9 通過，`lab/DR-TEST.md`）；`docs/phase3/dr-drills.md` 已由 BQ 補驗證狀態段。注意：完整 cluster-reset 演練（破壞性）仍不可執行，見该项下方缺口說明與 `docs/WORKPKG-BQ.md`。
  - 狀態（JK 複核 2026-12-16）：✅無變化——dry-run 門檻證據仍在（BQ）；另 3.5 服務級重啟實測（chaos-tests 回填）提供额外连续性证据，見項 5.2。
- [ ] server token 跨 Region 複寫副本已驗證存在
  - 狀態：❌未完成——WORKPKG-BQ 查證：無 server-token Secret、CRR（跨 Region 複寫）未做；此項屬 3.9 完整演練前提，未達成（`docs/WORKPKG-BQ.md`、`lab/DR-TEST.md`）。
  - 狀態（JK 複核 2026-12-16）：❌無變化——kubectl 實查：kube-system 無任何 token 类 Secret；CRR 仍未做。
- [x] Velero 備份排程已建立、最近一次備份成功
  - 狀態：✅完成（2026-12-16，WORKPKG-CL）——Velero **已部署並實測**（WORKPKG-BS：velero ns deployment 1/1、node-agent 4/4、BSL/VSL Available；Schedule `daily-backup` Enabled（每日 03:00 UTC）；`bs-demo-backup` Completed 67/67 items；restore 實測完成（`bs-restore-src-clean`、`bs-restore-demo` 50/50），`lab/VELERO-TEST.md`）。注意：备份使用之 AWS 憑證屬 Lab 臨時性質，到期後排程會失敗【不確定：續期機制】。
  - 狀態（JK 複核 2026-12-16）：✅確認——kubectl 實查：schedule `daily-backup` Enabled（`0 3 * * *`）；backup `bs-demo-backup`、`bs-src-backup` 均 **Completed**（另有 `fy-cred-verify`）。注意：LASTBACKUP=0，排程尚無自動觸發記錄（既有備份皆手動建立），首次自動觸發為次日 03:00 UTC；Lab 憑證到期風險同 CL 註記。
- [ ] RDS 自動備份開啟、保留期符合 retention-policy
  - 狀態：❌未完成（部分條件已達）——RDS 自動備份**已開啟**（retention 1 天、window 12:02–12:32 UTC，`lab/RDS-STATE.md` 實查）；但 retention-policy（`docs/ops/retention-policy.md`）建議 RDS 備份 **7 天【推定】**且該政策本身為草稿、`[待確認 法規需求]`——1 天 ≠ 7 天，且政策未定案，無法判定「符合」。
  - 狀態（JK 複核 2026-12-16）：❌無變化——`aws rds describe-db-instances` 實查：BackupRetentionPeriod 仍 **1**（window 12:02–12:32）；另 Multi-AZ 已開啟（WORKPKG-IH：Primary us-west-2d／Secondary us-west-2c），屬可用性進展、不改變 retention 未符政策之結論。
- [x] 還原前保留現場的程序已寫入 runbook（`docs/runbooks/etcd-restore.md`）
  - 狀態：✅完成——`docs/runbooks/etcd-restore.md` 回滾節明文：「還原前**一律先對現有資料卷做 EBS 快照**，保留現場供事後分析」；`docs/phase3/dr-drills.md` 共同原則 4 亦同。
  - 狀態（JK 複核 2026-12-16）：✅無變化——runbook 條文仍在；且 etcd-restore.md 已納入 BQ 錯誤修正（見項 7.1），文件品質 Improvement。

## 4. 安全與濫用防護

- [ ] 濫用防護基線運作：exposure-scan 與 isolation-test 最近一次結果通過（`hwyuan-operators/tests/exposure-scan.sh`、`isolation-test.sh`）
  - 狀態：🟡部分（2026-12-16 重盤，WORKPKG-CL）——叢集恢復後兩脚本已實跑：3.1a exposure-scan **PASS**（FAIL=0、WARN=0，WORKPKG-AX）；3.1 isolation-test 完成但判定 **NOTE**（跨 ns／IMDS／K8s API 可達、無 NetworkPolicy；VAP 拒絕全 PASS，WORKPKG-AX）；WORKPKG-BR 已排程化（GitHub Actions 每日）並本機試跑双 PASS（isolation-test exit=0、PASS=*** FAIL=0 NOTE=11）。缺口：NOTE 項（NetworkPolicy 未部署）使「全部被擋」未達成。
  - 狀態（JK 複核 2026-12-16）：🟡無變化（有進展）——WORKPKG-EE 於節點重建後第二輪重跑（15:30／15:35，`docs/ISOLATION-TEST.md`、`docs/EXPOSURE-SCAN.md`）：exposure-scan **PASS**、isolation-test 判定仍 **NOTE**（跨 ns／IMDS／K8s API 可達；VAP 准入層 PASS）。WORKPKG-HN 以正式版 tenant GNP chart（`tenant-0.1.0` REVISION 3）於 `t-hn-test` ns 實測 **5/5 DoD PASS**（跨 ns egress／ingress DROP、IMDS DROP、合法流量保留），證明連線層隔離机制可行；但**正式租戶 ns（cert-demo／demo／hwyuan-portal）仍無任何 NetworkPolicy／GNP**（kubectl 實查：NP 僅存於 argocd／default／t-fb-test／t-hn-test），「全部被擋」DoD 仍未達成。
- [ ] SSRF／IAM 高風險項目已修復（3.2 DoD：`docs/EXPOSURE-SCAN.md`、`docs/ISOLATION-TEST.md` 結論）
  - 狀態：❌未完成——S1 SSRF、S2 IAM **未測**（`docs/phase3/pentest-scope.md` §8 回填表空白；WORKPKG-BR 排程僅含 3.1／3.1a，未含pentest）。
  - 狀態（JK 複核 2026-12-16）：❌無變化——`pentest-scope.md`（mtime 06:37）S1 SSRF／S2 IAM 仍 `[待實測]`；BR 排程未含 pentest。
  - 狀態（OC 對照 2026-12-16 晚）：🟡→Lab 範圍內可記 ✅（有條件）——S1／S2 已測（BP S 系列 6P／4F／0F、DO 修 S7-1；BP N 系列 10P／0F）；JG live 8 發現，其中高風險 JG-01 已由 MD 修復＋live 15／15 PASS（19:26，其後 Lab 中斷）；JG-02／04／08 已由 MD 修復。殘存：外部第三人滲透測試未做、JG-03 設計意圖待確認。詳見 `pentest-scope.md` §9。
- [ ] node-attestor 對新節點的驗證與拒絕路徑已驗證（`docs/runbooks/attestor-reject-node.md`）
  - 狀態：❌未完成——runbook 存在（8 份 runbook 齊全之一），但驗證／拒絕路徑**無實測記錄**；3.7 壓測（含 attestor 標記驗證）未執行（WORKPKG-AX 僅實跑 3.1／3.1a／3.3／3.4）。
  - 狀態（JK 複核 2026-12-16）：❌無變化——CL 之後無 attestor 驗證／拒絕路徑實測記錄；`stress-test-plan.md`（3.7）HPA scale-up 與 attestor 驗證段仍未回填。
- [ ] 租戶停權與濫用處理流程可用（`docs/runbooks/tenant-suspension.md`、`abuse-handling.md`）
  - 狀態：❌未完成（文件面部分就緒）——兩份 runbook 存在但為草稿；`docs/abuse-baseline.md`：abuse-worker 下游 consumer **尚未實作**、SNS 無訂閱者（2026-12-16 复查 line 21 確認），流程無法端到端運作。
  - 狀態（JK 複核 2026-12-16）：🟡部分（❌→🟡，升級）——WORKPKG-ID：abuse-worker **已實作**（`hwyuan-operators/abuse-worker/`，50 tests passed）；SNS 訂閱者已補（兩 topic 各一筆已確認 SQS 訂閱＋queue policy，本包複查仍在）；端到端投递實測（publish→SQS 收完整 payload）；以**真實投递 envelope** 跑通「解析→定位租戶→分類→處置 hook→信任下調」（NOTIFY／DISABLE_APP／DISABLE_TENANT，與 `docs/runbooks/abuse-handling.md` 處置階梯一致）。殘留缺口：worker **尚未部署為叢集內常駐 consumer**（`SnsConsumer` poll 逻辑已就緒、佇列可作入口）；兩份 runbook 仍草稿；`docs/abuse-baseline.md` §1.2「abuse-worker 尚未實作／目前無訂閱者」敘述已過期、待修正（本包不改該檔，留主 agent）。
- [x] 無任何金鑰、密碼、權杖寫入文件、日誌或版本庫（比對 `docs/` 與 repo）
  - 狀態：✅完成（CL 複扫 2026-12-16）——工作包 CL 以相同 regex（AKIA／PRIVATE KEY／aws_secret_access_key）重扫 `docs/`、`lab/`、`scripts/`、`STATUS-MATRIX.md`、`README.md`：无命中；AH 同日盤點亦无命中。各 phase3 文件明文宣示不寫入金鑰；kubeconfig 仅留本機路徑。
  - 狀態（JK 複扫 2026-12-16）：✅無變化——以相同 regex 重扫 `docs/`、`lab/`、`scripts/`、`hwyuan-portal/backend/data/`：無真實金鑰命中（僅 WORKPKG 文件中之欄位名稱描述，及 `lab/cognito-test/.venv/` 第三方套件原始碼之佔位字串，非Credential 材料）。
- [x] TLS 憑證有效（`console.hwyuan.uk` 憑證到期日檢查）
  - 狀態：✅完成（2026-12-16 實測，WORKPKG-CL）——WORKPKG-BB／BH 完成 0.14（Route 53 委派）與 0.14a（ACM）；本輪 openssl 實查：憑證 CN=console.hwyuan.uk，notAfter **2027-07-02 06:38:47 GMT**（ACM  manages auto-renewal）；`curl -I https://console.hwyuan.uk/` 回 HTTP/2 200、`http://` 回 301（WORKPKG-BH 記錄 WAF 攔截 XSS 測試 403）。
  - 狀態（JK 複核 2026-12-16）：✅確認——openssl 實查：CN=console.hwyuan.uk、notAfter **Jul 2 06:38:47 2027 GMT**（與 CL 一致）；`curl -I https://console.hwyuan.uk/` 回 **200**。

## 5. 金流與計費

- [ ] 金流正式環境（非 sandbox）已完成一筆真實測試交易並退款／作帳正確 `[待確認：金流供应商]`
  - 狀態：❌未完成（2026-12-16 CL 複核，無變化）——金流服務商**待確認**（任務 1.47）；無正式環境交易記錄。
  - 狀態（JK 複核 2026-12-16）：❌無變化——金流供应商仍待使用者確認；無交易記錄。
- [ ] 計費管線連續：停機事件後計費補齊能力已驗證（3.5 DoD）
  - 狀態：❌未完成（2026-12-16 CL 複核，無變化）——3.5 混沌測試**僅規劃＋腳本、未執行**（`docs/phase3/chaos-tests.md` 實測記錄空白）；補齊能力未驗證。WORKPKG-BL 之 Loki／Prometheus 已提供停機可观测性，但「計費補齊」验证仍缺。
  - 狀態（JK 複核 2026-12-16）：🟡部分（❌→🟡，升級）——`docs/phase3/chaos-tests.md` §3.5 **已有實測記錄回填**（2026-12-16 演練；CL「實測記錄空白」之判斷已過期）：經 SSM 兩輪 `systemctl restart rke2-server`（06:02／06:06 UTC），皆 ~24–26 秒恢復 active，3 個租戶 NodePort（30080／30081／30090）全程零失敗——**服務級停機＋租戶服務連續性已驗證**。但 3.5 DoD 核心「停機事件後**計費補齊**能力」仍未驗證：判準 #3（計費 DB 比對無缺口）未做【不確定】；真正控制面中斷（停 EC2）依任務限制未執行，「API 不可用時間＝0 秒」為重啟方式產物、非真實中斷數據。§3.6 AZ 故障演練記「不做」並载明 5 項理由（單點控制面、無 zone label、無 NLB 等）。
- [ ] 成本模型與定價已決定且覆蓋成本（3.10：`docs/phase3/` 或既有 cost-model 文件）`[待確認：最終檔位置]`
  - 狀態：🟡部分（2026-12-16 CL 複核，無變化）——**成本模型已重算完成**（`docs/cost-model.md`，工作包 AH）；WORKPKG-AZ 之 OpenCost 已部署可提供即時用量成本（`/allocation` 89 筆），但 **定價未拍板**（`hwyuan-portal/backend/data/plans.yaml` price_cents 全 null，待使用者確認）。
  - 狀態（JK 複核 2026-12-16）：🟡無變化——`plans.yaml` 實查 5 處 `price_cents` 全為 null；定價仍待使用者確認。
- [ ] 用量配額與超限處理已部署（`docs/ops/plans-and-quotas.md`）
  - 狀態：❌未完成（2026-12-16 CL 複核，無變化）——`docs/ops/plans-and-quotas.md` 為 v0.1-draft、價格欄位「待確認」；`plans.yaml` 已有資料層但 price_cents 全 null；ResourceQuota 實際部署與超限處理未驗證。
  - 狀態（JK 複核 2026-12-16）：🟡部分（❌→🟡，升級）——ResourceQuota **已隨正式版 tenant chart 部署於測試 ns**（kubectl 實查：`t-fb-test`、`t-hn-test` 各有 `tenant-quota`——pods 20／cpu 4-8／memory 8-16Gi／storage 50Gi／PVC 10，WORKPKG-HN chart REVISION 3、WORKPKG-IB）；但**正式租戶 ns 未部署**、**超限處理**（配額拒絕後之停用／告警流程）未驗證；`docs/ops/plans-and-quotas.md` 仍 v0.1-draft、`plans.yaml` price_cents 全 null（本包實查 5 處皆 null）。

## 6. 對外公開（最後一道門）

- [x] `console.hwyuan.uk` DNS 指向正式入口、健康檢查通過
  - 狀態：✅完成（2026-12-16 實測，WORKPKG-CL）——WORKPKG-BB 完成 Route 53 委派（0.14）、WORKPKG-BH 建 console ALB＋WAF（1.6／1.6b）；本輪 `curl -I https://console.hwyuan.uk/` 回 HTTP/2 200、TLS 憑證有效至 2027-07-02（見 §4）。注意：此為 Lab 帳號之 ALB 入口（NodePort 30090），非正式生產環境；正式對外開放仍受本節護欄項约束。
  - 狀態（JK 複核 2026-12-16）：✅確認——curl 實查回 **200**、TLS 有效至 2027-07-02（§4.6）；叢集 5 節點全 Ready（含 `hwyuan-worker-kvm`，kubectl 實查）。Lab 性質與護欄约束同 CL 註記。
- [ ] 對外開放前全數檢查項已勾選並附證據
  - 狀態：❌未完成——本表 31 項中 15 項 ❌、10 項 🟡（見狀態總表）；且公網入口已先行存在（見上項），與本項「全數勾選后才開放」之順序矛盾，需營運者裁決。
  - 狀態（JK 複核 2026-12-16）：❌無變化——JK 重盤後為 **12 項 ❌、12 項 🟡、7 項 ✅**（見狀態總表），仍未達「全數勾選」；順序矛盾與營運者裁決需求同 CL 註記。
- [ ] **對外開放属需要使用者確認的操作：執行前停下來，取得確認後才切換 DNS／開啟公網存取**
  - 狀態：🟡部分（2026-12-16 重盤，WORKPKG-CL）——DNS 切換與公網暴露**已執行**（WORKPKG-BB 委派、BH ALB＋WAF、BN apps NLB＋萬用 DNS），係於使用者「完成 plan」指示下由工作包執行；是否構成本項所謂「使用者確認」無正式記錄【不確定】。維持未勾選＝保守立場；請使用者追溯確認或要求回收 exposes。
  - 狀態（JK 複核 2026-12-16）：🟡無變化——CLAUDE.md 第 13 條仍在；公網入口既存事實未變；最終確認門仍待使用者追溯確認。
- [ ] 開放後 24 小時內加密監控（告警、錯誤率、租戶註冊數）
  - 狀態：🟡部分（2026-12-16 重盤，WORKPKG-CL）——監控堆疊已就緒（WORKPKG-BL：Prometheus／Grafana／Alertmanager／Loki；AZ：OpenCost），錯誤率與註冊數可观测；但告警送達链路未通（SNS 無訂閱者，§2）、無「開放後 24 小時加密監控」之視窗記錄【不確定：是否已有值班安排】。
  - 狀態（JK 複核 2026-12-16）：🟡無變化（链路面有進展）——告警送達链路已通（見項 2.2：SQS 訂閱×2 已確認、端到端投递實測，CL「SNS 無訂閱者」之敘述已過期）；但 24 小時加密監控之視窗記錄仍因 Lab 節點重建（當日 IP 全換）而無可查；GuardDuty Runtime Monitoring 未啟用（ID 實查：SSM agent 部分成立、aws-cli 1.46.1 無 `update-findings` 指令）。

## 7. 文件與交接

- [ ] Runbooks 齊全（3.11：server 替換、etcd 還原、RKE2 升級、attestor 拒絕節點、映像匯入失敗、租戶停權、濫用處理、Windows 節點故障）
  - 狀態：🟡部分（2026-12-16 重盤，WORKPKG-CL）——`docs/runbooks/` **8/8 份存在**；但皆為草稿、含 `[待實測]` 標記未回填（`docs/known-issues.md` #29）；且 WORKPKG-BQ 實測發現 etcd-restore runbook 等 **4 處文件錯誤**（bucket 名不存在、token 路徑、S3 restore 語法、TF_DIR 預設路徑），尚未修正（僅記錄於 `docs/WORKPKG-BQ.md`）。
  - 狀態（JK 複核 2026-12-16）：🟡無變化（部分改善）——`docs/runbooks/` 現為 **10 份**（原 8 份＋`staging-env.md`、`ecr-pull-rebuild.md`）。BQ 4 處錯誤之修正狀態：`etcd-restore.md` 已納入 **3 處修正**（bucket 名正式／Lab 之分際與「正式 bucket 不存在」註記、token 路徑改 `/var/lib/rancher/rke2/server/token`、`--cluster-reset-restore-path` 語法與【不確定】標記）；**TF_DIR 修正未落**：`hwyuan-operators/tests/phase3-dr-cluster-rebuild.sh` line 25 預設仍為 `/home/ubuntu/hwyuan/infra`（本包實查該路径不存在，實際為 `hwyuan-infra/terraform/`）。其餘 runbook 仍含 `[待實測]` 標記。
  - 狀態（MH 複核 2026-12-16 18:11 CST）：🟡改善——**TF_DIR 修正已落**：WORKPKG-LI 已將 `phase3-dr-cluster-rebuild.sh` `TF_DIR` 預設改為 `/home/ubuntu/hwyuan/hwyuan-infra/terraform/lab-cluster`（JK 所稱「line 25 預設仍 /home/ubuntu/hwyuan/infra」已過時——LI 修正後該 export 位於 line 36）；本包重驗 `bash -n` 通過＋`DRY_RUN=1` 全程 RC=0、路徑實查存在。另：etcd 每小時自動快照首觸發 18:00:06 CST 已實測上傳成功（回填 `etcd-restore.md` v1.4／`rke2-upgrade.md` v1.3）；`docs/KUBECONFIG-AND-ACCESS.md` 之 `--profile learner-lab`（10 處）亦已改 `hwyuan`。詳見 `docs/WORKPKG-MH.md`。
- [ ] Phase 3 測試與演練記錄已回填（`docs/phase3/chaos-tests.md`、`dr-drills.md`）
  - 狀態：🟡部分（2026-12-16 重盤，WORKPKG-CL）——`dr-drills.md` 已由 WORKPKG-BQ 補驗證狀態段（3.8 dry-run 等 11 項實測）；`lab/IMG-COMPAT.md`／`IMG-COMPAT-2.md`（3.3）、`docs/EXPOSURE-SCAN.md`／`ISOLATION-TEST.md`（3.1／3.1a，WORKPKG-AX／BR）已回填；但 `chaos-tests.md`（3.5／3.6）、`stress-test-plan.md`（3.7）、`pentest-scope.md`（3.2）實測記錄**仍空白**。
  - 狀態（JK 複核 2026-12-16）：🟡無變化（修正 CL 一處判斷）——CL 稱 `chaos-tests.md`（3.5／3.6）實測記錄空白，複核見 **§3.5 已有實測記錄回填**（2026-12-16 演練，兩輪 rke2-server 重啟＋租戶 NodePort 監控，詳見項 5.2）、§3.6 記「不做」並载明理由；`EXPOSURE-SCAN.md`／`ISOLATION-TEST.md` 另含 WORKPKG-EE 第二輪重跑記錄（15:30／15:35）。仍缺：`pentest-scope.md` S1 SSRF／S2 IAM 仍 `[待實測]`、`stress-test-plan.md`（3.7）HPA scale-up 與 attestor 驗證未做。
- [ ] STATUS／結案文件更新
  - 狀態：🟡部分（2026-12-16 重盤，WORKPKG-CL）——`STATUS-MATRIX.md` 已更新至第六版（2026-12-16，WORKPKG-AS 整合：完成 8／部分 143／未開始 12／本機無法 3）；結案報告 exist（`docs/結案報告-v3-2026-12-16.md`）；但矩陣第六版**未含**其後交付之 BF～BY 系列證據（BH／BN／BL／BS／BQ／BR 等），且本 checklist 之 CL 重盤結果亦待矩陣收錄（留待主 agent）。
  - 狀態（JK 複核 2026-12-16）：🟡無變化——`STATUS-MATRIX.md`（16:49 版）已含 21 處 H／I 系列 WORKPKG 引用，惟 **3.12 列備註仍只到 CL**，本輪 JK 重盤（7✅／12🟡／12❌）與 EE／HN／ID／IH 證據待主 agent 收錄進矩陣（本包不改矩陣，沿用惯例）。

## 8. UA12 抽查複驗（2026-12-17，WORKPKG-UA12）：3.12 上線檢查抽查

> 抽查時間戳為 2026-12-16 20:51Z（Lab 終止前）；其後 21:0xZ 起 Lab AWS 憑據撤銷（`voc-cancel-cred`）且執行個體停止（`console.hwyuan.uk` → 502、NodePort 連線逾時）→ **本節結果一律以 20:51Z 為準**，環境恢復後之複驗移交後續工作包（`docs/WORKPKG-UA12.md` 待處理清單）。

| 檢查項 | UA12 抽查結果（2026-12-16 20:51Z） | 狀態 |
|---|---|---|
| 監控堆疊 | `monitoring` ns 10 pods 全 Running | ✅（無變化） |
| 備份 | Velero `daily-backup` Schedule Enabled `0 3 * * *`；已有 2 份 backup | ✅（無變化） |
| 告警訂閱 | SNS `hwyuan-platform-alerts` → SQS 訂閱已確認；email（112021004@live.asia.edu.tw）仍 PendingConfirmation | 🟡（email 未確認） |
| 資料庫 | RDS `hwyuan-portal-db` 存在 | ✅（無變化） |
| 公網入口 | `console.hwyuan.uk` HTTP/2 200（TLS 有效至 2027-07-02）；NodePort 30080／30090 公網 200 | 🟡（公開暴露本身需使用者確認，§6 未決；Lab 終止後 console → 502） |
| 法務 4 項 | terms-of-service／privacy-policy／acceptable-use-policy／abuse-report-process 全 ❌（v0.1-draft） | ❌（無變化） |
| E 系列回應標頭複採 | 30090 狀態碼 200（20:51Z）；標頭級複採因 Lab 終止無法執行 | 🟡（待處理） |

- **結論：3.12 維持「部分」**——抽查未見新增 ❌，但法務 4 項 ❌ 與「31 項全部 ✅」仍未達（JK 複核 7✅／12🟡／12❌ 基準未變）→ **仍不得簽署正式對外開放**（簽署前提不變）。
- 移交：Lab 重建後複驗本表＋email 告警訂閱確認＋E5／E6／E7 回應標頭複採（詳 `docs/WORKPKG-UA12.md`）。

## 9. BG6 重盤（2026-12-17，WORKPKG-BG6）：31 項現況補齊清查

> 環境：集群已恢復且 **~13:33 CST 節點 stop/start**（公網 IP 全數變更、掃描腳本已同步更新權威 5 IP）；AWS 憑證可用。本節為實測重盤；逐項證據與根因詳 `docs/WORKPKG-BG6.md`。

| 檢查項 | BG6 重盤結果（2026-12-17） | 狀態 |
|---|---|---|
| 3.1 etcd 備份 | 每小時自動快照連續五小時實測（10:00–14:00，14:00 於節點重啟後仍成功）；S3 17 物件可列出 | **🟡→✅（建議升等）** |
| 2.2 告警 | SQS 訂閱×2 已確認；email×2 仍 PendingConfirmation（owner 人工點連結） | ✅（無變化） |
| 3.4 Velero | 排程自動觸發 `lastBackup=03:00:52Z` 但 **backup 物件缺失**（異常，建議 owner 複查） | ✅（註記異常） |
| 4.1 濫用防護 | exposure-scan PASS（FAIL=0／WARN=0，5 節點新 IP）；S3 匿名 403×2＋PAB 全鎖；正式租戶 ns 仍無 NP／GNP | 🟡（進展） |
| 4.2 SSRF／IAM | `run_all.sh --with-exposure` 全套重跑皆 PASS（S 7P／N 10P／A 9P／E OK） | 證據達標（勾選留 owner） |
| 4.6／6.1 TLS／console | console HTTP/2 200、`/healthz` 200、notAfter 2027-07-02；admin 302→Cognito | ✅（確認） |
| 5.4 配額 | **quota 超限准入拒絕機制實測**（自建 ns `exceeded quota` Forbidden、測畢即清）；正式 ns 仍未部署 | 🟡（新證據） |
| 6.4 監控窗口 | GuardDuty detector ENABLED；24h 窗口記錄仍無 | 🟡（無變化） |
| 7.1 runbooks | `[待實測]` 標記僅剩 1 處（etcd-restore） | 🟡（改善） |
| 其他項 | 法務 4／SLA／金流／定價／PSL／同意紀錄／狀態頁（`/status` 404）／attestor／abuse-worker 部署／計費 DB 比對判準等——涉 owner 或對外，無變化 | 依原狀態 |

- **計數建議**：若採信 3.1 升等→**8✅／11🟡／12❌**（JK 基準 7✅／12🟡／12❌）；狀態總表與 STATUS-MATRIX 收錄留 owner／主 agent（本包不改矩陣）。
- **結論不變**：31 項未全 ✅→**不得簽署正式對外開放**。UA12 移交項本包完成：E5／E6／E7 回應標頭複採（**E7 已修復**；E5／E6 未解、續由 3.2／pentest 追蹤）、恢復後重掃（BG6 包 §2）。

---

## 簽署

| 角色 | 姓名 | 日期 | 備註 |
|---|---|---|---|
| 營運者 | | | |
| 使用者（最終核準） | | | |

> 簽署前提：上方 31 項全部 ✅ 並附證據後才可簽署；目前（WORKPKG-CL 重盤 2026-12-16）6✅／10🟡／15❌，**不得簽署正式對外開放**；公網入口雖已存在（§6），正式開放仍需營運者與使用者確認。
>
> JK 複核（2026-12-16）：7✅／12🟡／12❌——**仍不得簽署正式對外開放**；§1 法律條款 4 項全 ❌、§5 金流 3 項未達、§6 全數勾選項未達成，且多項需使用者確認（SLA／定價／金流供應商／公開路徑）。