# WORKPKG-HL — 3.8／3.9 DR 最小可行恢復演練（Velero restore 實測）

> 執行：2026-12-16（UTC 08:18–08:20）｜範圍：Lab 叢集（KUBECONFIG=`hwyuan/lab/kubeconfig.yaml`）、自建測試 ns `hl-dr-test`、本檔。
> 前情：WORKPKG-BQ 已完成 etcd 快照可讀性驗證（`snapshot status`＋`snapshot restore` dry-run，見 `lab/DR-TEST.md`）；WORKPKG-GZ 已完成 FSB（帶 volume）backup→restore 端到端；WORKPKG-FY 已refresh Velero cred（BSL `default` Available）。
> 安全邊界：**未重啟／停止任何節點、未執行 cluster-reset、未刪除或搬移任何 repo 檔案、未寫入任何金鑰**。破壞性操作（Terraform destroy、etcd cluster-reset）依任務限制略過，僅做非破壞性 restore 演練。

## 一、結論

| 項目 | 狀態 | 證據 |
|---|---|---|
| Velero 手動 backup（測試 ns） | 🟢 完成 | `hl-dr-backup` phase=**Completed**，0 errors／0 warnings，08:19:06→08:19:15 UTC（9 秒） |
| 模擬資料遺失（刪 ns） | 🟢 完成 | `kubectl delete ns hl-dr-test` → NotFound（08:19:34 UTC） |
| Velero restore 實測 | 🟢 完成 | `hl-dr-restore` phase=**Completed**，**0 errors**、1 warning（预期，見下），08:19:42→08:19:48 UTC（6 秒） |
| 還原資料驗證 | 🟢 完成 | `hl-marker` ConfigMap 還原成功，`marker` 值 `HL-DR-20261216` 與備份前逐字元一致 |
| etcd 即時健康（還原前後） | 🟢 通過 | static pod exec `etcdctl endpoint status/health`：單成員、IS LEADER=true、DB 46 MB、healthy（commit 28.5ms） |
| 測試資源清理 | 🟢 完成 | ns `hl-dr-test` 已刪（NotFound）；`velero backup delete hl-dr-backup --confirm` 已送（backup／restore 隨之移除，列表已無 hl-* 資源） |

**3.9 判準中可在 Lab 安全範圍內達成者（判準 4「Velero restore 完成、租戶資料可存取」）已通過。** 3.9 判準 1–3（token 副本、cluster-reset、物件基線比對）與 3.8 全部判準仍需可丟棄環境＋營運者確認，前置缺口見 `lab/DR-TEST.md`「未實測項目與所需前置」。

## 二、執行步驟與證據

1. **基線**（08:18:35 UTC）：4 節點全 Ready（1 control-plane/etcd ＋ 4 worker，v1.37.3+rke2r1）；etcd 健康（上表）；物件基線 155 pods／30 ns；Velero BSL `default` Available（bucket `hwyuan-velero-175827184138`）；node-agent DaemonSet 5/5 Running。
2. **建測試 ns**：`hl-dr-test` ＋ ConfigMap `hl-marker`（`marker=HL-DR-20261216`、`note=workpkg-hl-min-restore-drill`）。
3. **備份**：
   ```bash
   velero backup create hl-dr-backup --include-namespaces hl-dr-test --wait
   → Completed（9 秒，0 errors）
   ```
   （注意：velero CLI v1.18.2 的 `backup create` **無 `--timeout` 旗標**，第一次下指令報 unknown flag，去掉後成功。）
4. **模擬遺失**：`kubectl delete ns hl-dr-test --wait=true` → 確認 NotFound。
5. **還原**：
   ```bash
   velero restore create hl-dr-restore --from-backup hl-dr-backup --wait
   → Completed（6 秒，0 errors）
   ```
6. **驗證**：`kubectl -n hl-dr-test get configmap hl-marker -o jsonpath='{.data.marker}'` → `HL-DR-20261216`（與步骤 2 一致）→ **「資料可從備份還原且內容零遺失」通過**。
7. **清理**：刪 ns、`velero backup delete hl-dr-backup --confirm`；`velero backup get`／`restore get` 確認 hl-* 資源已不在列表；ns NotFound。

### 還原 warning（非錯誤，記錄）

`hl-dr-test: could not restore, ConfigMap:kube-root-ca.crt already exists. Warning: the in-cluster version is different than the backed-up version`——與 WORKPKG-GZ 觀察到的同類 warning 一致：`kube-root-ca.crt` 由 cluster 自動產生，還原時同名衝突屬预期行為，不影響驗收（items 全數還原、0 errors）。

## 三、與 3.8／3.9 演練設計（`docs/phase3/dr-drills.md`）的對應

| 3.9 步驟 | 本包狀態 |
|---|---|
| 1. 基線（S3 快照清單、物件基線、Velero 備份存在性） | 🟢 物件基線已記（155 pods／30 ns）；etcd S3 快照清單因作業端 AWS token 失效未能 list（見未解決事項 2），沿用 BQ 記錄（1 份快照） |
| 2. server token 跨 Region 副本 | 🔴 未做（Secrets Manager 無 server-token Secret，BQ 已確認；屬前置缺口） |
| 3–5. cluster-reset 還原 | 🔴 未做（破壞性，任務限制「不得動真節點」；需可丟棄環境＋營運者確認） |
| 6. Velero restore 租戶資料 | 🟢 **本包實測通過**（以測試 ns 代替租戶 ns） |
| 7. 驗證（etcd 健康＋資料可存取） | 🟢 etcd 健康通過；還原資料逐字元一致 |
| 8. RTO／RPO | 🟡 僅 Velero 路徑可量測：**backup 9s＋restore 6s**（小 ns、無 volume）；完整 RTO（含 cluster-reset）與 RPO（快照時間差）不可在 Lab 安全範圍內量測 |

3.8（cluster 重建）：需 Terraform destroy＋Argo CD bootstrap，皆超出本包安全範圍；`TF_DIR` 實際路徑與 Lab 限制已見 dr-drills.md「已知限制」。

## 四、未解決事項

1. **完整 3.9 演練前置未補齐**（沿用 BQ 清單）：server-token Secret 跨 Region 副本、節點 etcd-s3 組態＋每小時 cron、可丟棄環境＋營運者雙重確認、cluster-reset 實測。本包僅補上「Velero restore 在 Lab 實際可行」這一塊拼圖。
2. **作業端 AWS CLI token 失效**：`aws sts get-caller-identity`／`aws s3 ls` 回 `InvalidClientTokenId`／`InvalidToken`（voclabs session token 過期）。不影響 Velero（server 用 in-cluster cred、BSL Available），但影響作業端直接 list／下載 S3 etcd 快照的能力；下次使用需先 refresh（同 WORKPKG-FY 路徑）。
3. **velero CLI 旗標差異**：`backup create` 無 `--timeout`（v1.18.2）；重現指令已修正。
4. **FSB（帶 volume）restore 已由 GZ 實測**，本包為無 volume 的最小路徑；兩者合計覆蓋 Lab 可用的 Velero 還原情境。大 volume 效能、排程備份（`daily-backup` 03:00 UTC）实际觸發仍未驗（見 WORKPKG-GZ 未解事項）。
5. **3.8 演練**：Argo CD 已部署（`argocd` ns 存在，3h）但 bootstrap／App-of-Apps 狀態與租戶網站可達性未在本包驗證；完整 rebuild 演練仍需可丟棄環境。

## 五、重現指令

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl create ns hl-dr-test
kubectl -n hl-dr-test create configmap hl-marker --from-literal=marker=HL-DR-20261216
velero backup create hl-dr-backup --include-namespaces hl-dr-test --wait
kubectl delete ns hl-dr-test --wait=true
velero restore create hl-dr-restore --from-backup hl-dr-backup --wait
kubectl -n hl-dr-test get configmap hl-marker -o jsonpath='{.data.marker}'   # 應為 HL-DR-20261216
# 清理
kubectl delete ns hl-dr-test
velero backup delete hl-dr-backup --confirm
```
