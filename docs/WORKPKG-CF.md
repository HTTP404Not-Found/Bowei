# WORKPKG-CF：0.26 控制節點資源保護 — kubelet reserved/eviction 參數実套（SSM）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（UTC）｜叢集：RKE2 4 節點（control `i-089739bd5c907ece9`／`ip-172-31-8-178` ＋ worker×3，us-west-2，`v1.37.3+rke2r1`）
> 依據：`docs/RKE2-FINAL-DECISION.md` §7、`docs/WORKPKG-C.md`（0.26 定案）
> 限制遵守：未刪除／搬移任何檔案；一次只改一個節點（僅控制節點）；SSM rollback 路徑先備份再改；同一步驟失敗未達 3 次（僅 1 次失敗，根因即修正）。

## 結論

✅ **已実套並驗證**：控制節點 `/etc/rancher/rke2/config.yaml` 加入 `kubelet-arg` 四項，restart rke2-server 後 kubelet 參數生效；**4/4 節點 Ready**；控制節點 Allocatable 如预期縮小（cpu 2→1600m、memory −1000Mi、ephemeral-storage −2Gi）。

⚠️ **定案文件兩处參數名有誤，実測修正後才成功**（本包未改 `RKE2-FINAL-DECISION.md`，請後續同步修正 §7）：

| # | 定案原文 | 問題 | 修正 |
|---|---------|------|------|
| 1 | `pod-pids-limit=4096` | 非有效 kubelet flag（實為 `--pod-max-pids`，經節點 `kubelet --help` 確認）；照套會使 kubelet 無法啟動 | `pod-max-pids=4096` |
| 2 | `eviction-hard=node-filesystem.available<1Gi,…` | eviction signal 名稱錯誤；kubelet 直接 crash loop：`unsupported eviction signal node-filesystem.available`（實測发生，節點一度 Ready=Unknown ~2 分鐘） | `nodefs.available<1Gi` |

## 做了什么

1. **前置確認**：SSM `DescribeInstanceInformation` Online（Agent 3.3.4793.0）；讀取 config.yaml 現況（僅 token／write-kubeconfig-mode／tls-san，無 kubelet-arg）；記錄基準 Allocatable。
2. **備份**（SSM）：`/etc/rancher/rke2/config.yaml.bak-cf-20261216-065507`。
3. **寫入**（SSM）：base64 編碼避開引號地追加 `kubelet-arg` 區塊；`python3 yaml.safe_load` 驗證通過後才覆盖原檔。
4. **第一次 restart**（SSM `systemctl restart rke2-server`，25s 回 active，與 WORKPKG-AY 一致；static pods 不中斷、API 全程可用）→ **發現 kubelet crash loop**（exit status 1）。
5. **診断**（SSM tail kubelet.log）：根因＝無效 eviction signal 名（見上表 #2）。
6. **修正＋第二次 restart**：`sed` 將 `node-filesystem.available`→`nodefs.available`，YAML 再驗證，restart 後 kubelet 稳定運行（06:57:43Z 起正常 sync pods）。
7. **驗證**：4 節點 Ready；Allocatable 對比；kubelet cmdline 證據；控制節點 conditions 全健康。

## 実際套用的最終參數

```yaml
kubelet-arg:
  - "system-reserved=cpu=200m,memory=500Mi,ephemeral-storage=1Gi"
  - "kube-reserved=cpu=200m,memory=500Mi"
  - "eviction-hard=nodefs.available<1Gi,imagefs.available<1Gi"
  - "pod-max-pids=4096"
```

## 証拠

### Allocatable 對比（ip-172-31-8-178，kubectl）

| 資源 | Before | After | 差異 | 説明 |
|------|--------|-------|------|------|
| cpu | `2` | `1600m` | −400m | system-reserved 200m ＋ kube-reserved 200m |
| memory | `8003768Ki` | `6979768Ki` | −1000Mi | 500Mi＋500Mi（精確吻合） |
| ephemeral-storage | `28579587664` | `27936292864` | −1Gi−1Gi | system-reserved 1Gi ＋ eviction nodefs 1Gi（30083776512−1073741824−1073741824＝27936292864，精確吻合） |
| pods | `110` | `110` | — | 無 pid reserved，不变 |

### kubelet 實際 cmdline（journalctl，06:57:13Z，修正後）

```
Running kubelet … --eviction-hard=nodefs.available<1Gi,imagefs.available<1Gi
--kube-reserved=cpu=200m,memory=500Mi --pod-max-pids=4096
--system-reserved=cpu=200m,memory=500Mi,ephemeral-storage=1Gi …
```

### 節點狀態（验证時點 ~07:00Z）

- 4/4 Ready（`ip-172-31-0-41`、`ip-172-31-30-184`、`ip-172-31-38-199`、`ip-172-31-8-178`）。
- 控制節點 conditions：Ready=True、MemoryPressure=False、DiskPressure=False、PIDPressure=False、EtcdIsVoter=True。

### SSM Command IDs（us-west-2）

| 用途 | CommandId |
|------|-----------|
| 讀基準 config／kubelet 現況 | `81c867ca-1e3f-4004-97fb-777af5ce83ec` |
| 備份＋寫入 config.yaml（YAML 驗證） | `d4e24b3b-497b-4b92-8343-f2de452dbbf1` |
| 第一次 restart rke2-server | `87ee0e23-2dba-4dfe-b09d-d1201b706b74` |
| kubelet.log 診断（crash 根因） | `b19b7fc4-4454-45bd-a22e-2f3f39e4f026` |
| 修正 eviction signal＋第二次 restart | `2c229236-610e-4b2a-9321-a7988fe7fb0c` |
| 最終 cmdline／備份檔確認 | （見輸出，Success） |

## 時間線（UTC）

- 06:55:07 備份＋寫入 config.yaml
- 06:55:24–06:55:49 第一次 restart（rke2-server active；但 kubelet 因無效 signal 名 crash loop）
- 06:56:33 控制節點 Ready=Unknown（heartbeat 中斷；API 由 static pods 維持、全程可用）
- 06:56:40 診断定位 `unsupported eviction signal node-filesystem.available`
- 06:57:13–06:57:43 修正＋第二次 restart，kubelet 恢复穩定
- ~07:00 驗證全数通過（4/4 Ready、Allocatable 縮小）

## 发现／注記

1. **RKE2 預設 eviction-hard 為 `nodefs/imagefs.available<5%`**（30GB 根碟≈1.4Gi，由 before Allocatable 差值 1504188848B≈5% 反推確認）。定案的 1Gi 下限**比預設寬鬆**；套用後 1Gi 取代了 5% 預設。定案參數照定案施加，此項僅記錄觀察——若想要更大緩衝可改回百分比式。
2. **控制節點 taint：定案文件假设「RKE2 預設已有」不成立**——実測 `spec.taints` 為空（RKE2 不像 kubeadm 自動加 `node-role.kubernetes.io/control-plane:NoSchedule`）。本包未加（超出驗收範圍；加 NoSchedule 會影響無 toleration 的 DaemonSet／既有排程）。建議另開工作包評估，並一併处理「租戶 Pod 不得排控制節點」（§7）。
3. **未設 `enforce-node-allocatable`**（定案亦無）：reserved 只影響 Allocatable／排程計算，無 cgroup 層強制。Lab 场景足夠；正式環境若要強制需加 cgroup flags（`--help` 明示 enforce system-reserved/kube-reserved 時須併設 `*-reserved-cgroup`）。
4. **副作用：standalone `metrics-server`（kube-system，nodeSelector 钉住 control-plane）新 replica Pending**：控制節點現有 Running pods cpu requests ≈1575–1675m（`kubectl describe node` 1575m/98%），＋metrics-server 100m＝1675m＞1600m 新 Allocatable → `Insufficient cpu`。变更前（2000m）可排入。注：舊 replica 本就先因 `UnexpectedAdmissionError`（108 分钟前，早於本包）不健康，且叢集另有 RKE2 自帶 `rke2-metrics-server` Running 中——兩套 metrics-server 并存属既有問題，非本包造成，但本包使 replacement 無法排入。建議後續：清理控制節點上的租戶／殘留 pods（如 `bs-restore-demo/whoami`，§7 方向）或調整 metrics-server requests/nodeSelector。
5. `systemctl restart rke2-server` 不終止 static pods（WORKPKG-AY 已験証）：本次兩輪 restart，kube-apiserver／etcd 容器全程未中斷；中斷的只有 kubelet（節點registrations 短暂 Unknown）。

## Rollback（如需）

```bash
# SSM RunShellScript（控制節點 i-089739bd5c907ece9）
cp /etc/rancher/rke2/config.yaml.bak-cf-20261216-065507 /etc/rancher/rke2/config.yaml
systemctl restart rke2-server
```

## 験収対照

- [x] kubelet 參數生效：Allocatable 縮小（cpu/memory/ephemeral 三項精確吻合）＋ kubelet cmdline 四參數在案
- [x] 4 節點 Ready
- [x] `docs/WORKPKG-CF.md`（本檔）
- [x] 未刪除／搬移檔案；未寫入金鑰（config.yaml 既有 token 未於本檔重現）；一次只改一個節點