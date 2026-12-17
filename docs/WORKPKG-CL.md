# WORKPKG-CL：3.12 launch-checklist 狀態重盤＋文件總對照更新（2026-12-16）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 範圍：只寫 `docs/phase3/launch-checklist.md`（更新）與本檔（新建）。未刪除或搬移任何檔案；未寫入任何金鑰；kubeconfig 仅留本機路徑（`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`），未写入 repo。
>
> 背景：工作包 AH 之 checklist 盤點（2✅／3🟡／26❌）已過期；其後 0.14／0.14a／1.5／1.6／1.6b／1.7／1.9／1.44／1.51／2.1／2.2／3.1／3.1a／3.3／3.4／3.8／3.9(dry-run) 等皆由後續 WORKPKG 推進或完成。本包逐項對照最新證據重盤 31 項。

## 結論

**重盤結果：6✅／10🟡／15❌**（AH 盤點為 2✅／3🟡／26❌）。checklist 已更新，每項附狀態、日期（2026-12-16）與證據路徑。

| 類别 | ✅ | 🟡 | ❌ | 主要變化 |
|---|---|---|---|---|
| 1. 法律與條款 | 0 | 0 | 4 | 無變化（4 份法律文件仍 v0.1-draft 待律師審閱） |
| 2. 監控與告警 | 0 | 2 | 2 | 監控齊全 ❌→🟡（BL 部署 kube-prometheus-stack＋Loki；AZ OpenCost）；告警觸達 ❌→🟡（Alertmanager 已部署但 SNS 無訂閱者） |
| 3. 備份與 DR | 3 | 1 | 2 | etcd S3 快照 ❌→🟡（BA 单次快照驗證、排程未建）；還原演練 ❌→✅（BQ dry-run 通過）；Velero ❌→✅（BS 部署＋backup/restore 實測） |
| 4. 安全與濫用 | 2 | 1 | 3 | 濫用基線 ❌→🟡（AX 實跑、BR 排程化、isolation NOTE）；TLS 憑證 ❌→✅（BB/BH ACM＋本輪 openssl 實查）；金鑰掃描 ✅ 維持（CL 複扫無命中） |
| 5. 金流與計費 | 0 | 1 | 3 | 無實質變化（定價未拍板、plans.yaml 全 null） |
| 6. 對外公開 | 1 | 2 | 1 | console DNS＋健康檢查 ❌→✅（BH ALB＋WAF，本輪 curl HTTP/2 200）；護欄項與 24h 監控 ❌→🟡（見未解決事項） |
| 7. 文件與交接 | 0 | 3 | 0 | Phase 3 回填 ❌→🟡（BQ 補 dr-drills 驗證段）；Runbooks／STATUS 維持 🟡（BQ 發現 4 處 runbook 錯誤未修） |

## 證據（逐項依據）

### 轉為 ✅ 或狀態推進者
- **§3 還原演練 ✅（dry-run 門檻）**：WORKPKG-BQ 實測 `etcdutl snapshot restore --dry-run` RC=0；DR 驗證 11 項（9 通過）；`docs/phase3/dr-drills.md` 已補驗證狀態段；細節 `lab/DR-TEST.md`。完整 cluster-reset 演練（破壞性）仍不可執行。
- **§3 Velero ✅**：WORKPKG-BS——velero ns deployment 1/1、node-agent 4/4、BSL/VSL Available；Schedule `daily-backup` Enabled（每日 03:00 UTC）；`bs-demo-backup` Completed 67/67；restore 實測（`bs-restore-demo` 50/50）；`lab/VELERO-TEST.md`。
- **§4 TLS 憑證 ✅**：WORKPKG-BB（0.14 Route 53 委派）、BH（0.14a ACM＋1.6 ALB）；本輪 openssl 實查憑證 CN=console.hwyuan.uk、notAfter 2027-07-02 06:38:47 GMT；`curl -I https://console.hwyuan.uk/` HTTP/2 200、`http://` 301。
- **§6 console DNS＋健康檢查 ✅**：同上；BH 記錄 WAF 攔截 XSS 測試 403、`admin.hwyuan.uk` 403 佔位；BN 另建 apps NLB（TG 30091／30879 各 3/3 healthy）＋萬用 DNS `*.apps.hwyuan.uk`。
- **§2 監控齊全 🟡**：WORKPKG-BL——kube-prometheus-stack（Prometheus 26/29 targets up、Grafana、Alertmanager）＋Loki 2/2 Running；WORKPKG-AZ——OpenCost helm 2.5.36、2/2 Running、`/allocation?window=1h` 89 筆／12 namespaces。缺口：cloudCost 停用（無 IRSA）、租戶 dashboard 無證據。
- **§2 告警觸達 🟡**：Alertmanager 已部署（BL）；但 `docs/abuse-baseline.md` line 21（本輪复查）確認 SNS `hwyuan-platform-alerts` 仍無訂閱者、無端到端送達驗證。
- **§3 etcd S3 快照 🟡**：WORKPKG-BA——单次快照 `s3://hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/etcd-verify-...-1797400995`（179,626,016 bytes）；BQ 驗證下載一致、`snapshot status` HASH 80294e66／REVISION 417,136／4,252 keys、restore dry-run RC=0；`lab/ETCD-SNAPSHOT-TEST.md`。缺口：每小時 cron、每日 EBS、CRR 未做；bucket 名與 runbook 設計值不同。
- **§4 濫用基線 🟡**：WORKPKG-AX——3.1a exposure-scan PASS（FAIL=0、WARN=0）；3.1 isolation-test 完成但 NOTE（跨 ns／IMDS／K8s API 可達、無 NetworkPolicy；VAP 拒絕全 PASS）；WORKPKG-BR——排程化（GitHub Actions：isolation-test cron `30 16 * * *`、exposure-scan cron `0 17 * * *`）＋本機試跑双 PASS。
- **§7 Phase 3 回填 🟡**：BQ 補 `dr-drills.md`；AX/BU 補 IMG-COMPAT（17 映像）；BR 補 EXPOSURE-SCAN／ISOLATION-TEST。缺口：chaos-tests（3.5／3.6）、stress-test（3.7）、pentest（3.2）記錄仍空白。

### 維持原狀態者（複核確認）
- §1 法律 4 項：`docs/legal/` 4 檔全 v0.1-draft 待律師審閱（placeholder `abuse@hwyuan.uk`）——無變化。
- §5 金流 4 項：1.47 供應商待確認；`hwyuan-portal/backend/data/plans.yaml` 全部 `price_cents: null`；3.5 未執行——無變化。
- §2 告警分級（sla-and-status.md v0.1-draft）、狀態頁（無上線證據）——無變化。
- §4 金鑰掃描：CL 以相同 regex 複扫 `docs/`、`lab/`、`scripts/`、`STATUS-MATRIX.md`、`README.md`——無命中。
- §3 RDS 備份（retention 1 天 vs 政策草稿 7 天【推定】）、server token CRR（BQ 查證未做）、還原前保留現場 runbook（✅ 維持）。
- §4 SSRF/IAM（3.2 未測）、node-attestor（無實測記錄）、租戶停權流程（abuse-worker consumer 未實作）——無變化。
- §6 全數檢查項（15❌／10🟡，未達「全數勾選」）——❌ 維持。

## 未解決事項（留待主 agent／使用者）

1. **公網暴露已先行存在，護欄項待追溯確認**：BB／BH／BN 已執行 DNS 切換與公網暴露（console ALB＋WAF、apps NLB、萬用 DNS），係於「完成 plan」指示下為工作包執行；但是否構成 checklist §6 護欄項所谓「使用者確認」無正式記錄【不確定】。checklist 已標 🟡 並維持未勾選（保守立場）——**請使用者追溯確認或指示回收**。
2. **SNS 無訂閱者**：告警端到端送達未驗證（§2、§4 租戶停權流程均受此阻塞）。
3. **BQ 發現 4 處 runbook 文件錯誤未修正**（etcd-restore bucket 名、token 路徑 `/var/lib/rancher/rke2/server/token`、S3 restore 語法【不確定】、`phase3-dr-cluster-rebuild.sh` TF_DIR 預設路徑）——僅記錄於 `docs/WORKPKG-BQ.md`，修正屬 runbook 維護範圍（不在本包寫入範圍）。
4. **STATUS-MATRIX.md 未含 BF～BY 系列證據**：矩陣第六版（AS 整合）落後於最新交付；本包范围仅 checklist＋WORKPKG-CL，矩陣更新留待主 agent。
5. **Velero 排程憑證為 Lab 臨時性質**：到期後 `daily-backup` 排程會失敗【不確定：續期機制】。
6. **交付缺口**：`docs/WORKPKG-BJ.md`、`docs/WORKPKG-BK.md` 不存在（BE／BO 檔头引用其為「在跑」代理）；BI／BM／BV／BW／BX／BY／BU 未逐檔全文核對（本包僅取與 checklist 31 項直接相關證據）。
7. **定價與法律文件**：plans.yaml 全 null、4 份法律文件待律師審閱——需使用者／律師行動，非工程包可解。

> 判定原則：逐項附證據路徑，不憑推測回填；對外開放相關項即使技術可達（HTTP 200），程序性護欄維持未勾選直到使用者確認。
