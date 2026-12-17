# NODE-RESERVE-TEST：控制節點 kubelet 資源保護実測記録（WORKPKG-CF）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（UTC）｜對象：RKE2 控制節點 `i-089739bd5c907ece9`（`ip-172-31-8-178`，Ubuntu 24.04，`v1.37.3+rke2r1`）
> 方法：SSM RunShellScript 改 `/etc/rancher/rke2/config.yaml` → `systemctl restart rke2-server` → kubectl／節點日志雙重験証
> 詳細过程見 `docs/WORKPKG-CF.md`；本檔偏重「如何重現／験証」。

## 1. 測試目標

確認 0.26 定案的 kubelet 資源保護參数（system-reserved／kube-reserved／eviction-hard／pod-max-pids）能在 RKE2 控制節點生效，且節點維持 Ready。

## 2. 最終設定（config.yaml 追加區塊）

```yaml
kubelet-arg:
  - "system-reserved=cpu=200m,memory=500Mi,ephemeral-storage=1Gi"
  - "kube-reserved=cpu=200m,memory=500Mi"
  - "eviction-hard=nodefs.available<1Gi,imagefs.available<1Gi"   # 定案原文 node-filesystem.available 是無效名，見 §5
  - "pod-max-pids=4096"                                           # 定案原文 pod-pids-limit 非有效 flag，見 §5
```

## 3. 験証步驟（可重現）

### 3.1 節點端：kubelet 實際參数

```bash
# SSM 或節點上：
journalctl -u rke2-server --since '10 min ago' | grep 'Running kubelet' | tail -1
# 應見 --system-reserved=… --kube-reserved=… --eviction-hard=nodefs.available<1Gi,imagefs.available<1Gi --pod-max-pids=4096
tail -50 /var/lib/rancher/rke2/agent/logs/kubelet.log   # 確認無 "command failed"/"unsupported eviction signal"
```

实测結果（06:57:13Z）：四參数全部出现在 cmdline；kubelet 正常 sync pods。

### 3.2 API 端：Allocatable 縮小

```bash
export KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml
kubectl get node ip-172-31-8-178 -o jsonpath='{.status.allocatable}'
```

| 資源 | Before | After | 験証公式 |
|------|--------|-------|----------|
| cpu | 2 | **1600m** | 2000m − 200m(system) − 200m(kube) ＝ 1600m ✓ |
| memory | 8003768Ki | **6979768Ki** | −500Mi−500Mi＝−1024000Ki ✓ |
| ephemeral-storage | 28579587664 | **27936292864** | 30083776512 −1Gi(system-reserved) −1Gi(eviction nodefs) ✓ |
| pods | 110 | 110 | 無 pid reserved ✓ |

三項数値与公式**精確吻合**（非近似）。

### 3.3 節點健康

```bash
kubectl get nodes   # 4/4 Ready
kubectl get node ip-172-31-8-178 -o jsonpath='{range .status.conditions[*]}{.type}={.status}{"\n"}{end}'
# Ready=True、DiskPressure=False、PIDPressure=False、MemoryPressure=False、EtcdIsVoter=True
```

### 3.4 restart 行為（呼応 WORKPKG-AY）

- `systemctl restart rke2-server` 約 25 秒回 active；kube-apiserver／etcd static pod 容器全程不中斷（API 零中断）。
- 中斷的只有 kubelet：若參数錯誤导致 crash loop，節點 Ready 会在 heartbeat 超過 40s 後転 Unknown（本次実測 ~2 分鐘，修正後恢复）。
- **SSM 不依赖 rke2**：即使 kubelet／API 全死，仍可經 SSM rollback。

## 4. Eviction 行為説明（生效後）

- `nodefs.available<1Gi,imagefs.available<1Gi`：根碟（=/nodefs，29G，当前用 46%）可用空間低于 1Gi 時 kubelet 開始驅逐 pods（ DiskPressure 保護）。
- 注意：RKE2 預設 eviction-hard 为 `nodefs/imagefs.available<5%`（30GB 碟≈1.4Gi，比定案 1Gi **厳**）；本次套用後 1Gi 取代預設。想要更大緩衝可改用百分比式或調高 Threshold。
- `enforce-node-allocatable` 未設（定案無）→ reserved 只影響排程計算（Allocatable），**不做 cgroup 強制**；系统daemon 超用仍可能排挤 pods，但排程器不會超卖。

## 5. 踩坑記録（重要，供後續工作包引用）

1. **`node-filesystem.available` 不是有效 eviction signal**：kubelet 直接 `exit status 1`（`unsupported eviction signal node-filesystem.available`）→ crash loop → 節點 Unknown。正確名：`nodefs.available`（另有 `imagefs.available`、`memory.available`、`nodefs.inodesFree`、`imagefs.inodesFree`）。**定案文件 §7 需修正**。
2. **`pod-pids-limit` 不是有效 kubelet flag**：実為 `--pod-max-pids`（節點 `kubelet --help` 確認）。照定案原文套会在 kubelet 啟動時报 unknown flag。
3. **改 config.yaml 前必験 YAML**：`python3 -c 'import yaml; yaml.safe_load(open(...))'` 通過再覆盖；本次用 base64 編碼传输追加區塊，避免 SSM JSON 引号被吃（WORKPKG-AB 踩坑 #7 一致）。
4. **restart 後 rke2-server "active" ≠ kubelet 健康**：第一次 restart 後 systemctl 回 active，但 kubelet 在 crash loop；要檢查 kubelet.log／節點 Ready condition，不能只看 service 状態。
5. **副作用実例**：控制節點 cpu requests 已近滿（1575m/98% 新 Allocatable），reserved 後 standalone metrics-server（钉 control-plane、request 100m）replacement 变 `Insufficient cpu` Pending——**套 reserved 前应先看 `kubectl describe node` 的 Allocated resources**，确认平台元件仍有排程空間。

## 6. Rollback

```bash
# SSM RunShellScript（i-089739bd5c907ece9）
cp /etc/rancher/rke2/config.yaml.bak-cf-20261216-065507 /etc/rancher/rke2/config.yaml
systemctl restart rke2-server
```

## 7. 結論

- 参数生效験証：**通過**（Allocatable 三項精確縮小＋cmdline 証拠＋4/4 Ready）。
- 定案文件两处参数名錯誤已実測修正；**建議同步修正 `docs/RKE2-FINAL-DECISION.md` §7**，避免後續工作包（如 worker 節点套用）踩同一条坑。
- 遗留：控制節點無 taint（定案假设不成立）、metrics-server replacement Pending、兩套 metrics-server 并存——均記録於 `docs/WORKPKG-CF.md`「发现／注記」，留待後續工作包。