# CLUSTER-CLEANUP.md — 集群清理 runbook（Completed pods＋gnp-bz-test ns＋磁碟盤點）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 建立：2026-12-16（WORKPKG-DP）。背景：API server `https://44.251.163.29:6443` 不可達、voclabs 憑証遭 `voc-cancel-cred` deny，WORKPKG-DP 清理無法執行；本檔為**恢复後待辦 runbook**。
> 全域規則：繁體中文臺灣用字；不寫金鑰；同一步驟失敗 3 次即停手；不刪除或搬移任何檔案（本 runbook 只刪 Kubernetes 資源，不動檔案）。
> 前置：`export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；確認 `kubectl cluster-info` 可連（若執行個體重啟後 EIP 已變，先更新 kubeconfig server，並注意 rke2 `tls-san` 須含新 IP，見 RECOVERY.md §4）。

## 1. 盤點（清理前，必做）

```bash
# Completed（Succeeded phase）總數與各 ns 分佈
kubectl get pods -A --field-selector=status.phase=Succeeded \
  -o custom-columns=NS:.metadata.namespace,NAME:.metadata.name,NODE:.spec.nodeName \
  --no-headers | awk '{c[$1]++} END {for (n in c) print n, c[n]}'
kubectl get pods -A --field-selector=status.phase=Succeeded --no-headers | wc -l

# 對照基線（WORKPKG-DP §3.1）：demo ~15、hwyuan-portal 7、全集群歷史 47
```

記錄實際數字後再進入刪除步驟；若總數與基線差異大，先查明原因（可能有新工作負載在產生 Completed pod）。

## 2. 刪除 Completed pods（分批，按 ns）

```bash
# demo（WORKPKG-DA 記錄的 chaos 殘留）
kubectl delete pods -n demo --field-selector=status.phase=Succeeded
# hwyuan-portal（WORKPKG-CN 記錄的 backend-887c84957-* 舊 RS 殘留）
kubectl delete pods -n hwyuan-portal --field-selector=status.phase=Succeeded

# 驗證：應歸零
kubectl get pods -n demo --field-selector=status.phase=Succeeded --no-headers | wc -l
kubectl get pods -n hwyuan-portal --field-selector=status.phase=Succeeded --no-headers | wc -l
kubectl get pods -A --field-selector=status.phase=Succeeded --no-headers | wc -l
```

注意：
- 若這些 pod 由 Job／CronJob 管理，删除後 controller 不會重建（已 Complete 的 Job 不會重跑），安全。
- 其他 ns 的 Succeeded pod（歷史全集群 47 個）不在本包授權範圍（任務僅授權 demo／hwyuan-portal），如需擴大範圍須另行確認。
- 舊 ReplicaSet 本身（`kubectl get rs -n hwyuan-portal`，`backend-887c84957` 應為 0 replica）不佔 pod 資源，**不需**也不建議手动删 RS（deployment 控制者會自行收斂）。

## 3. gnp-bz-test ns 清理（GNP-TEST.md 移交）

```bash
kubectl delete ns gnp-bz-test   # 含 bz-server/bz-client/bz-probe 3 個 pod，预期无 finalizer 阻塞
kubectl get ns gnp-bz-test      # 應回 NotFound
```

## 4. 節點磁碟盤點（API 恢復後）

```bash
# 方法 A：kubelet stats summary（免 SSH；RKE2 節點名称為 ip-172-31-*）
for n in $(kubectl get nodes -o name); do
  echo "== $n"
  kubectl get --raw "/api/v1/nodes/${n#node/}/proxy/stats/summary" \
    | jq -r '.node.fs | "usedBytes=\(.usedBytes) availableBytes=\(.availableBytes) time=\(.time)"'
  kubectl get --raw "/api/v1/nodes/${n#node/}/proxy/stats/summary" \
    | jq -r '.node.runtime.imageFs | "imageFs used=\(.usedBytes) avail=\(.availableBytes)"'
done

# 各 ns 資源佔用（含 ephemeral-storage）
kubectl top pods -A --no-headers 2>/dev/null | head -30
```

- 基線對照（RECOVERY.md，12-16 13:08）：根碟 30GB，control 24%／worker-1 28%／worker-2 22%／worker-3 21%，DiskPressure 全 False。
- 若 DiskPressure 回升：參考 RECOVERY.md §5 的 SSM 清理（`crictl rmi --prune`、`apt-get clean`、`journalctl --vacuum-size=100M`）。

**SSM／SSH 路徑（如可用）**：RKE2 實際路徑如下，勿用 `/var/lib/containerd`（那是 vanilla containerd 的路徑）：

```bash
df -h /                                        # 根碟
sudo crictl --config /var/lib/rancher/rke2/agent/etc/crictl.yaml ps -a   # containerd socket: /run/k3s/containerd/containerd.sock
du -sh /var/lib/rancher/rke2/agent/containerd   # image/layer 佔用
du -sh /var/lib/rancher/rke2/server/db/etcd      # etcd data（control 節點）
```

節點對照（RECOVERY.md §1）：control i-089739bd5c907ece9（172.31.8.178）、worker-1 i-0be8fe69d3ce5fab2（172.31.38.199）、worker-2 i-09ea8faaf36422b4e（172.31.30.184）、worker-3 i-0e7dea754142475b3（172.31.0.41）。

## 5. 完成後記錄

將實際删除數量、盤點數字回填 `docs/WORKPKG-DP.md`（或新开 WORKPKG 記錄），並更新本檔 §1 基線。
