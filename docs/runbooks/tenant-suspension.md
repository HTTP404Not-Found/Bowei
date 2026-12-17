# Runbook：租戶停權（tenant-suspension）

> 版本：v1.2（2026-12-16，工作包 JJ 驗證修正——GNP CRD／物件現況、abuse／billing Deployment 不存在複驗；前版 v1.1 工作包 AG 補完）
> 摘要：租戶欠費／違反條款／人工停權的兩級處置流程（停用應用 vs 停用租戶）：確認原因與範圍、經營運 API 或 SQL 標記 DB、停用應用、專屬節點回收、網路封堵、通知，含恢復（回滾）與失敗處理。
> 適用：任務 3.11（租戶停權）｜依據：architecture.md 元件清單（billing-worker：欠費停機）、資料流 E（計量與計費）、信任分級、tasks.md 1.28（退租回收）
> 標記約定：【未在 Lab 實測】＝該步驟未在 Lab 叢集驗證過，合理推測以【推定】標示；【待確認】＝需營運者或設計文件定案。
> **Lab 可實測性：部分可實測。** Lab 無租戶 DB／billing-worker／portal-api（WORKPKG-JJ 複驗 2026-12-16：集群無 abuse／billing／broker／attest／reconciler 相關 Deployment），完整停權流程不可測；但 `kubectl drain`、`aws ec2 terminate-instances`、GlobalNetworkPolicy 查驗等指令可在 Lab 用測試資源實測語法——Calico GNP CRD 已安裝且存在實際 GNP 物件（`t-fb-test-deny`、`t-hn-test-deny`，WORKPKG-JJ 實測 2026-12-16），GNP 語法可測。

## 情境

租戶欠費（billing-worker 每 5 分鐘預估扣款、每小時以 OpenCost 對帳，欠費即停機）、違反條款，或營運者手動停權。
停權範圍分兩級：**停用應用**（abuse-worker 或 billing-worker 標記應用）與**停用租戶**（嚴重時）。

## 影響

- 被停權租戶的應用停止服務（子網域解析可保留，但後端不再服務）；租戶資料保留，付款／申訴後可恢復。
- 專屬節點租戶：停權觸發回收流程（drain → 終止 → 刪 IAM／SG／登錄，tasks.md 1.28）。
- 欠費停機是**自動**的；人工停權需留下稽核紀錄（RDS 稽核）。

## 前置條件

- 本機 kubeconfig（Lab：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`）。
- 營運 API（`/v1/admin/*`，經 admin.hwyuan.uk）可用【待確認：具體端點以 API 文件為準】；無對應 API 時才用 SQL 且需營運者確認。
- DB 連線權限（RDS）與稽核資料表寫入權限。
- 若涉專屬節點回收：EC2／IAM 操作權限，終止實例**需營運者確認**。
- 停權理由與依據條款（人工停權時必填，寫入稽核）。

## 處理步驟

1. **確認停權原因與範圍**（欠費自動 vs 人工）：
   - 查 DB：租戶餘額、欠費金額、信任等級（新帳號＝最小方案、未付款封鎖郵件埠與 UDP 放大埠）；
   - 人工停權：確認營運者指示與理由，寫入稽核紀錄。
   預期輸出：明確「停用應用」或「停用租戶」等級，以及原因字串。
2. **執行停權**（正常途徑是標記 DB 狀態，由 app-reconciler／billing-worker 生效）：
   ```sql
   -- 示意：實際欄位以 DB schema 為準【待確認：docs/DATA-MODEL.md 定案後回填】
   UPDATE tenants SET status='suspended', suspended_at=now(), reason='<理由>' WHERE id=<租戶 ID>;
   ```
   ⚠️ 直接改 DB 屬入侵性操作；**優先用營運 API（`/v1/admin/*`，經 admin.hwyuan.uk）**，沒有對應 API 時才用 SQL，且需營運者確認。
   預期輸出：affected rows = 1；再用 SELECT 回讀確認 status 已變。
3. **停用應用**：app-reconciler 將對應 Argo CD Application 停用（或 scale 到 0），租戶 namespace 內 Pod 停止。
   ```bash
   kubectl get pods -n <租戶 namespace>    # 觀察 Pod 逐步消失
   ```
   【推定：生效延遲取決於 app-reconciler 的 sync 週期，通常數分鐘內；逾時未生效則人工介入】
4. **專屬節點回收**（若該租戶有專屬節點，node-broker 執行）：
   ```bash
   kubectl drain <專屬節點> --ignore-daemonsets --delete-emptydir-data
   aws ec2 terminate-instances --instance-ids <instance-id>
   # node-broker 同步刪除 IAM 角色、安全群組、bootstrap token、EIP（如有核準例外）
   ```
   預期輸出：drain 完成（無殘留 Pod）；terminate 回傳 `CurrentState.Code=32`。
5. **網路層封堵**（欠費／濫用帳號）：確認 Calico GlobalNetworkPolicy 已封鎖 TCP 25／465／587 與 UDP 放大埠（信任分級規則自動生效）。
   ```bash
   kubectl get globalnetworkpolicy -o wide | grep -i <租戶或信任分級名稱>
   ```
   【WORKPKG-JJ 複驗 2026-12-16】Calico GNP CRD 已安裝、集群存在實際 GNP 物件（`t-fb-test-deny`、`t-hn-test-deny`），指令語法可測；惟 CNI data plane 為 rke2-canal（非 Calico），策略強制效果以 WORKPKG-BZ GNP 實測為準；policy 名稱與 selector 以 trust-tier 實作為準。
6. **通知租戶**：發送停權通知（Email；內容包含原因、恢復條件、申訴管道）。**對外發送需營運者確認**。

## 驗證

- `kubectl get pods -n <租戶 namespace>`：應用 Pod 已停止或縮到 0。
- 租戶子網域請求不再回應用內容（或顯示停權頁面）。
- 專屬節點：EC2 已終止、IAM 角色已刪、`kubectl get nodes` 無該租戶節點。
- DB 狀態為 suspended；稽核紀錄完整（誰、何時、為何）。
- 計費停止：OpenCost 不再產生該租戶新用量（下一個對帳週期確認）。

## 回滾（恢復服務）

1. 付款／申訴通過後，將 DB 狀態改回 active（同樣優先用營運 API）。
2. app-reconciler 重新 sync Argo CD Application，Pod 恢復；確認租戶網站可存取。
3. 專屬節點需**重新訂閱**：node-broker 重走建立流程（新 EC2、新 IAM、新 bootstrap token、attestor 驗證）。
4. 子網域：應用刪除後子網域保留 30 天才可被他人使用【待確認：天數出自 project-brief／條款，尚未定案】；停權期間保留租戶的子網域綁定，避免被回收後無法恢復。
5. 若停權期間租戶資料被清理（不應發生）：從 RDS 自動備份／時間點還原評估資料損失（**還原屬高風險操作，需營運者確認**）。

## 失敗處理

- **標記 DB 後應用未停**：確認 app-reconciler 是否正常（`kubectl -n <reconciler namespace> get pods`）；reconciler 掛掉時人工 scale 到 0 過渡（`kubectl scale deploy <app> -n <ns> --replicas=0`），並修復 reconciler。【推定：人工 scale 為過渡手段，reconciler 恢復後可能再次拉回，需先確認 DB 狀態已正確】
- **drain 卡住（PDB 阻擋）**：查 `kubectl get pdb -n <ns>`；停權情境下 PDB 不構成可用性承諾，經營運者確認後可 `kubectl drain --force` 或 temporarily 調整 PDB。
- **專屬節點終止後 IAM／SG 殘留**：node-broker 回收失敗時人工清理（列出該租戶資源清單逐項刪除），記錄稽核。
- **誤停權（欠費誤判）**：立即走回滾步驟 1–2 恢復，並回報 billing-worker 對帳邏輯問題（OpenCost 數據源或預估公式）。
