# Runbook：RKE2 升級（rke2-upgrade）

> 版本：v1.3（2026-12-16，工作包 MH 回填——Lab 每小時自動快照首觸發已實測上傳成功；前版 v1.2 工作包 JJ 驗證修正——system-upgrade-controller 已部署但無 Plan、providerID `rke2://` 格式、Lab etcd bucket 路徑、DiskPressure 全 False，v1.1 工作包 AG 補完）
> 摘要：經 system-upgrade-controller Plan（GitOps）滾動升級 RKE2 的流程：升級前檢查（快照、token、元件健康）、工作節點先行／控制節點最後、升級後核對 CCM 與 IRSA，含驗證、降版回滾與失敗處理。
> 適用：任務 3.11（RKE2 升級）｜依據：architecture.md 元件清單（system-upgrade-controller）、資料流 F（平臺元件更新）、tasks.md 0.3
> 標記約定：【未在 Lab 實測】＝該步驟未在 Lab 叢集驗證過，合理推測以【推定】標示；【待確認】＝需營運者或設計文件定案。
> **Lab 可實測性：部分可實測。** Lab **已部署** system-upgrade-controller（WORKPKG-JJ 複驗 2026-12-16：Deployment 1/1 Running，3h38m），但 **集群尚無 Plan 物件**（`kubectl -n system-upgrade get plans` → No resources found；Plan manifest 已存在於 `hwyuan-gitops/platform/system-upgrade-controller/`——plan-server.yaml／plan-agent.yaml，WORKPKG-JR 2.2 修正過 drain 型別，惟未 apply 到 Lab 集群），Plan 驅動滾動升級仍不可測；「升級前檢查指令」（kubectl get nodes／pods、s3 ls）與「版本核對指令」可在 Lab 直接實測回填（Lab 版本 v1.37.3+rke2r1；stable channel 最新亦為 v1.37.3+rke2r1，WORKPKG-JJ 2026-12-16 實測 curl，無待升級版本）。

## 情境

RKE2 版本升級（stable channel 選定 patch 版，≥ v1.37.2+rke2r1 才能用 `cloud-provider-name: external` 自動停用內建 CCM）。
來源：安全更新、新功能需求、channel 升級。升級由 **system-upgrade-controller（`rancher/rke2-upgrade`）** 執行滾動升級。

## 影響

- 滾動升級期間控制節點短暫離線（單一控制節點，**升級控制節點＝控制平面短暫中斷**）；租戶服務在既有節點上持續運作。
- 工作節點逐臺升級，Kata runtime、Calico、CCM 版本需與 RKE2 版本相容【未在 Lab 實測】【推定：RKE2 官方支援矩陣中，Kata（containerd 內嵌）與 Calico 版本隨 RKE2 minor 版對應；跨 minor 升級前應查 RKE2 release notes 的相容表。Lab 用 rke2-canal 而非 Calico（0.25）作為 CNI data plane，無法在 Lab 驗證 Calico 相容性；惟 Calico GlobalNetworkPolicy CRD 已安裝且有實際 GNP 物件——WORKPKG-JJ 複驗 2026-12-16】。
- 升級前必須確認：etcd 快照最新、server token 可用（還原Needed）、無進行中的故障。

## 前置條件

- 本機 kubeconfig 可用（Lab：`export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`）。
- `hwyuan-gitops` repo 的 push 權限（升級採 GitOps：改 values → Argo CD 同步）。
- 升級前**必做**：手動觸發一次 etcd 快照並記錄檔名，作為回滾基準點：
  ```bash
  # 在控制節點上（經 SSM）：
  /var/lib/rancher/rke2/bin/etcdctl ... snapshot save /var/lib/rancher/rke2/<日期>-pre-upgrade.snap
  ```
  【推定：路徑與憑證參數同 control-node-replacement.md 驗證節；正式管線應由備份排程自動涵蓋，手動快照為雙保險】
- 無進行中的故障（任何 CrashLoop、DiskPressure 先修復）。**WORKPKG-JJ 複驗 2026-12-16**：5 節點全部 DiskPressure=False（舊「3/4 節點 DiskPressure」記錄已過時，見 `lab/CLUSTER-STATUS.md`）。

## 處理步驟

1. **升級前檢查**：
   ```bash
   kubectl get nodes -o wide                      # 全部 Ready
   kubectl -n kube-system get pods                # 無 CrashLoop
   aws s3 ls s3://hwyuan-rke2-etcd-snapshots/ | tail -5   # 正式 bucket；Lab 實際路徑：s3://hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/（WORKPKG-JJ 修正 2026-12-16：Lab 帳號無 hwyuan-rke2-etcd-snapshots，NoSuchBucket）
   ```
   任一項異常就先修復，不要升級。預期輸出：nodes 全 Ready、pods 無 `CrashLoopBackOff`／`Error`、快照清單最後一筆時間距現在 <1h。
2. **確認目標版本**（stable channel，鎖定 patch；0.3 已記錄選定版本）：
   ```bash
   curl -fL https://update.rke2.io/v1-release/channels | grep stable
   ```
   預期輸出：stable channel 對應的版本字串（形如 `v1.3x.y+rke2rN`）；Plan 中寫完整版本號，**不寫 channel 別名**。
3. **更新 system-upgrade-controller 的 Plan**（GitOps：改 `hwyuan-gitops` repo 的 values，push 到 main，由 Argo CD 同步）：
   - 先在工作節點池的 Plan 指定新版本（`kubernetes.rke2` 的 version 欄位）；
   - 控制節點的 Plan **最後**再更新（降低控制平面中斷時間）。
   預期輸出：`kubectl -n system-upgrade get plans` 中目標 Plan 的 version 已更新、`desiredReady` 逐臺增加。
4. **觀察滾動升級**：
   ```bash
   kubectl -n system-upgrade get pods -w
   kubectl get nodes -o wide   # 看 INTERNAL-IP／版本欄位逐臺更新
   ```
   每節點升級完成、Ready 後再繼續下一臺（controller 預設逐臺）。預期輸出：upgrade Job Pod 逐臺 `Completed`；節點版本欄位逐臺變成目標版本，無節點停留 `NotReady` 超過 10 分鐘【推定：10 分鐘為單節點升級的合理上限，逾時即人工介入】。
5. **升級後核對 CCM 與 IRSA**：
   ```bash
   kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.spec.providerID}{"\n"}{end}'
   ```
   確認 providerID 格式、uninitialized taint 已移除；`service-account-issuer` 等 kube-apiserver 參數仍在（升級不改 config.yaml，但需確認）。**WORKPKG-JJ 修正（2026-12-16）**：正式環境（外部 CCM）providerID 應為 `aws:///<zone>/<instance-id>`；Lab 無外部 CCM，實測 5 節點 providerID 全為 `rke2://ip-172-31-x-x` 格式，Lab 比對時改用私有 IP 經 `describe-instances --filters Name=private-ip-address` 對應執行個體。預期輸出：每個節點都有 providerID、無 `node.cloudprovider.kubernetes.io/uninitialized` taint。

## 驗證

- `kubectl get nodes`：全部 Ready，版本為目標版本：
  ```bash
  kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.nodeInfo.kubeletVersion}{"\n"}{end}'
  ```
- 租戶測試網站與 TCP 服務持續可用（升級期間抽樣存取）。
- Argo CD Applications 全部 Healthy；平臺元件無 CrashLoop。
- etcd 快照仍每小時正常上傳（升級後 `etcd-s3` 設定未失效）：正式環境 `aws s3 ls s3://hwyuan-rke2-etcd-snapshots/ | tail -1`；Lab 實際路徑 `s3://hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/`（WORKPKG-JJ 修正 2026-12-16），應在升級後 1 小時內有新檔。**【已實測】**WORKPKG-MH 2026-12-16 18:06 CST 複驗：每小時 cron 首份自動快照（`etcd/ip-172-31-8-178/etcd-snapshot-ip-172-31-8-178-1797415205`，61,141,024 bytes）已於 18:00:06 CST 上傳成功（WORKPKG-IO 落地、cron `0 * * * *`），管線有效；注意新桶 `hwyuan-etcd-snapshot`（WORKPKG-JH）仍空、cron 未改指（見 `docs/WORKPKG-MH.md`）。
- 記錄升級時間與任何異常，回填 tasks.md 0.3 的實測記錄。

## 回滾

- system-upgrade-controller 不支援「一鍵降版」；回滾方式：
  1. 將 Plan 的 version 改回上一個版本，等待滾動「降級」【未在 Lab 實測】【推定：RKE2 官方不保證降版安全——etcd 與 kube-apiserver 的 storage version 一旦寫入新格式，降版可能拒絕啟動或遺資料；因此降版只應作為「相鄰 patch 版、且升級後立即發現問題」的緊急手段，跨 minor 降版一律改走快照還原】；
  2. 若降版失敗：控制節點以 etcd-restore.md 從升級前快照還原（升級前先手動做一次快照並記錄名稱）；
  3. 工作節點：經 control-node-replacement.md 的相同流程逐臺替換回舊版本 AMI（0.20a Image Builder 保留歷史版本 AMI）。
- 升級前**必做**：手動觸發一次 etcd 快照並記錄檔名，作為回滾基準點。

## 失敗處理

- **單節點升級卡住（Job Pod 不結束）**：看 `kubectl -n system-upgrade logs <upgrade-pod>`；常見為節點 DiskPressure 導致鏡像拉取失敗（Lab 實測過 `crictl rmi --prune` 可解，見 `docs/KUBECONFIG-AND-ACCESS.md` §2.3）。清 disk 後刪 Job 重試。
- **控制節點升級後未 Ready**：經 SSM 看 `journalctl -u rke2-server`；若 etcd 起不來，評估是否降版被拒（storage version 問題），直接走回滾步驟 2。
- **升級後工作節點連不上 apiserver**：確認 NLB 與 tls-san 未變；必要時重啟該節點 rke2-agent。
- **降版也失敗**：停止 further 降版嘗試，以升級前快照還原控制節點（etcd-restore.md），工作節點逐臺換回舊 AMI；記錄事件供事後分析。
