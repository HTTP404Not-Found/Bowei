# Runbook：濫用處理（abuse-handling）

> 版本：v1.2（2026-12-16，工作包 JJ 驗證修正——GuardDuty／EventBridge／SNS／GNP 部署宣稱與 `archive-findings` 指令對照 Lab 現況；前版 v1.1 工作包 AG 補完）
> 摘要：租戶濫用（垃圾郵件、UDP 放大、掃描、挖礦、惡意程式）的處理流程：確認 GuardDuty 告警、定位租戶、網路層封堵、停用、取證、通知與申訴、事後信任下調，含誤報回滾與失敗處理。
> 適用：任務 3.11（濫用處理）｜依據：architecture.md 資料流 I（濫用偵測與處理）、元件清單（abuse-worker）、風險 R3（NAT IP 被列黑名單或 AWS 帳號遭處置）、tasks.md 1.48–1.49
> 標記約定：【未在 Lab 實測】＝該步驟未在 Lab 叢集驗證過，合理推測以【推定】標示；【待確認】＝需營運者或設計文件定案。
> **Lab 可實測性：部分可實測（WORKPKG-JJ 複驗 2026-12-16）。** Lab 偵測鏈路已部分存在：GuardDuty detector `88d13dd62ff72675ee4a503777faf6d6`（Status=ENABLED，含 5 筆 findings，如 `Recon:EC2/PortProbeUnprotectedPort`）；EventBridge rule `hwyuan-guardduty-abuse-to-sns`（ENABLED，GuardDuty→SNS）；SNS `hwyuan-abuse-alerts`（訂閱：email＋SQS `hwyuan-abuse-alerts-queue`）；Calico GlobalNetworkPolicy CRD 已安裝且有 2 個實際 GNP 物件（`t-fb-test-deny`、`t-hn-test-deny`，WORKPKG-BZ 實測）。仍缺：abuse-worker 未部署為集群 Deployment（集群 grep 無對應物件）——惟 WORKPKG-JN（2026-12-16）已在應用層完成全線實測（檢舉 API→信任狀態機→worker 處置階梯→SNS/SQS 真鏈路，test 資料通過），集群內「偵測→停權→封堵」閉環仍不可測；CNI data plane 仍為 rke2-canal。

## 情境

偵測到租戶濫用：發送垃圾郵件、UDP 放大攻擊、對外掃描、挖掘貨幣、執行惡意程式，或收到外部檢舉。
偵測來源：GuardDuty（VPC Flow Logs、DNS 紀錄、EC2 Runtime Monitoring）→ EventBridge → SNS（`abuse-alerts`）＋abuse-worker；共享池的主要依據是**網路層訊號**（Kata 客體內能見度有限【未在 Lab 實測】【推定：Kata 客體為獨立核心，宿主機看不到客體內行程；EC2 Runtime Monitoring 裝在宿主層級，對 Kata guest 內的濫用行為主要靠網路流（Flow Logs／DNS）側寫。此為共享池偵測的主要限制，1.48 上線後實測回填】）。

## 影響

- **平臺自身風險最高**（R3）：NAT IP 被列黑名單、AWS 帳號遭處置，會波及所有租戶。
- 涉事租戶的應用被停用（嚴重等級高時停用整個租戶）；其他租戶不受影響。
- 處理速度取決於嚴重等級：放大攻擊／垃圾郵件需**立即**封堵，避免 IP 被上遊封鎖。

## 前置條件

- GuardDuty 已啟用（VPC Flow Logs、DNS  logs、EC2 Runtime Monitoring）且 finding 可經 EventBridge→SNS（`abuse-alerts`）通知。
- 營運者（on-call）可即時聯絡：封堵與停用屬高影響動作，**需營運者確認**（自動流程除外）。
- 知道信任分級規則對應的 Calico GlobalNetworkPolicy 名稱（未付款／低信任帳號封鎖 TCP 25／465／587 與 UDP 放大埠）。
- 稽核資料表（RDS）可寫入事件紀錄。
- DNS Firewall 已部署（阻斷已知惡意網域）且查詢紀錄可查。

## 處理步驟

1. **確認告警**：收到 `abuse-alerts` SNS 通知後，查 GuardDuty finding 詳情：
   ```bash
   aws guardduty list-findings --detector-id <detector-id> \
     --query 'FindingIds' --output text
   aws guardduty get-findings --detector-id <detector-id> --finding-ids <id>
   ```
   判斷：類型（Trojan、Backdoor、Recon、PenTesting 等）、資源（哪個 EC2／namespace／租戶）、嚴重等級。
   預期輸出：finding JSON 含 `Type`、`Resource`、`Severity`；Severity ≥ 6 屬緊急處置【推定：6 為 GuardDuty 高嚴重分界，依實際 finding 為準】。
2. **定位涉事租戶與應用**：由資源的 tags（租戶 namespace 帶 `platform.hwyuan.uk/tenant` 標籤）反查 DB。
   ```bash
   kubectl get ns <namespace> -o jsonpath='{.metadata.labels}'
   ```
   預期輸出：labels 含 tenant 識別；再查 DB 得租戶 ID 與信任等級。
3. **立即封堵網路層**（依信任分級規則）：
   - 確認該租戶已被套用「未付款／低信任帳號」的 Calico GlobalNetworkPolicy：封鎖 TCP 25／465／587 與常見 UDP 放大埠；
   - 若攻擊正在進行且政策未覆蓋：臨時以 NetworkPolicy 或安全群組限制該租戶節點的出站（**需營運者確認**）；
   - DNS Firewall 已阻斷已知惡意網域：確認該租戶的查詢紀錄，判斷是否有資安事件（主機被植入）。
   ```bash
   kubectl get globalnetworkpolicy -o wide    # 確認政策已套用（production）
   ```
4. **停用**：abuse-worker 自動停用該應用；嚴重等級高時停用整個租戶（流程見 tenant-suspension.md）。人工介入時經營運 API 標記：
   ```bash
   # /v1/admin/* 經 admin.hwyuan.uk；具體端點以 API 文件為準【待確認：API 定案後回填】
   ```
   ⚠️ 停用對外生效前，**通知營運者確認**（除非是自動流程已執行的持續攻擊）。
5. **取證與記錄**：保留 Flow Logs、GuardDuty finding、DNS 查詢紀錄、相關 Pod 日誌（Loki）；寫入稽核紀錄（DB），作為條款處置與申訴依據。
   ```bash
   # Loki 查詢該 namespace 的 Pod 日誌（示例）：
   kubectl logs -n <租戶 namespace> --tail=200 --all-containers --prefix
   ```
6. **若是主機被植入**（Trojan／Backdoor finding）：除停用外，檢查是否橫向移動（同節點其他租戶 Pod、共享池 Kata 隔離是否正常）；必要時無差別驅逐該節點並重建（shared 池由 CA 自動補位）。
   ```bash
   kubectl get pods -A --field-selector spec.nodeName=<節點> -o wide   # 看同節點其他租戶
   kubectl drain <節點> --ignore-daemonsets --delete-emptydir-data       # 驅逐；CA 補位
   ```
7. **通知與申訴**：通知營運者；租戶申訴流程【待確認：architecture.md 第 598 行的流程尚未定案】——在流程定案前，人工 Email 回復租戶（**對外發送需營運者確認**）。
8. **事後**：視情況將該租戶信任等級永久下調（只能用最小方案）；累計違規次數寫入條款處置紀錄。

## 驗證

- 該租戶的異常流量停止：Flow Logs 中不再出現攻擊目的地；GuardDuty finding 標記為已處理（`aws guardduty archive-findings --detector-id <detector-id> --finding-ids <id>` 或平臺標記）。**WORKPKG-JJ 修正（2026-12-16）**：AWS CLI 無 `update-findings` 子指令（實測 Invalid choice）；正確指令為 `archive-findings`／`unarchive-findings`／`update-findings-feedback`。
- `kubectl get pods -n <租戶 namespace>`：應用已停用；節點無該租戶工作負載。
- NAT IP 未進入主要黑名單服務（事後抽查）；AWS 帳號無 Service Health / Trust & Safety 通知。
- 稽核紀錄完整：事件、時間、處置、依據條款。

## 回滾

- **誤報**（合法業務被停用，如租戶正常使用郵件埠）：
  1. 確認屬誤報後，恢復租戶狀態（tenant-suspension.md 的回滾流程）；
  2. 調整偵測規則（GlobalNetworkPolicy 的埠封鎖範圍、DNS Firewall 網域名單、GuardDuty 例外），避免下次誤報；
  3. 記錄誤報案例供規則調優。
- **處置過重**：可分級恢復——先恢復應用、保留租戶限制（如仍封鎖郵件埠），觀察後再完全恢復。
- 所有回滾動作同樣寫入稽核紀錄。

## 失敗處理

- **告警延遲或漏報**（攻擊已停止才收到通知）：仍走完定位與取證流程；檢查 GuardDuty 啟用範圍與 EventBridge rule 是否覆蓋。
- **停用後攻擊未停**（自動流程失效）：立即人工封堵（安全群組層，**需營運者確認**），不等待 reconciler。
- **同節點多租戶受疑**（橫移風險）：先無差別驅逐該節點（CA 補位），再逐一查其他租戶；共享池隔離正常時其他租戶僅需觀察。
- **NAT IP 已被列黑**（R3 發生）：提高優先級，評估更換 NAT／EIP（需營運者決策），並通知受影響租戶（**對外通知需營運者確認**）。
