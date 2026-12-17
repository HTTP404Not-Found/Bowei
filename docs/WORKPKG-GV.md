# WORKPKG-GV：新節點 ip-172-31-6-23 盤點（來源、狀態、影響）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16。範圍：本檔（新檔；未修改、未刪除、未搬移任何既有檔案）。
> 上游參考：`docs/WORKPKG-CX.md`（決策 A：m8i.large＋NV 新增 worker）、`docs/WORKPKG-FT.md`（§未解決事項 3：TG 未含新 worker）、`docs/WORKPKG-GG.md`（§2.1：節點清單變動）、`docs/WORKPKG-FV.md`。
> 環境：KUBECONFIG=`~/hwyuan/lab/kubeconfig.yaml`、AWS_PROFILE=hwyuan、region us-west-2。

## 一、結論

1. **來源**：`ip-172-31-6-23`＝EC2 `i-0eacd984ee9376403`，**`m8i.large`**、tags `Name=hwyuan-worker-kvm`／`role=worker`／`project=hwyuan`，launch 時間 2026-12-16T07:51:58Z（約 15:51 台北），`CpuOptions.NestedVirtualization=enabled`。機型、NV 參數、命名（`worker-kvm`）與 **WORKPKG-CX 決策 A**（新增一台 m8i.large＋NV worker 驗證 Kata KVM）完全吻合——**判定為 CX 決策 A 的執行產物（FR 的 m8i worker）**。注意：`docs/WORKPKG-FR.md` 不存在；此判定基於屬性比對，非文件直接記載（見未解事項 1）。
2. **狀態**：Kubernetes **Ready**，無 taint、未 cordon（`Unschedulable=false`）、四項 condition 全 False/True 正常；RKE2 v1.37.3+rke2r1、Ubuntu 24.04.5、containerd 2.3.7。角色為一般 **worker**（`ROLES=<none>`，非 control-plane）。Kata 面已就緒：節點帶 `katacontainers.io/kata-runtime=true`，且 `kata-test` namespace 的 pod（`kata-cap`、`kata-srv`，runtimeClass `kata`）曾在此節點成功 Running——**間接證明 `/dev/kvm` 可用、CX 決策 A 的硬體驗證目標已達成**。
3. **對 Traefik TG 的影響（目前為負面）**：NLB `hwyuan-apps-nlb` 的 TG `hwyuan-traefik-80`／`hwyuan-traefik-443` 僅註冊舊三節點（0-41、30-184、38-199），**未含 172.31.6.23**；而 traefik Deployment 已 rollout 到新 RS，兩 pod 分別在 **6-23** 與 38-199。加上 `externalTrafficPolicy: Local`，NLB 流量現在只能經 38-199（healthy）進入；**落在 6-23 的 traefik pod 對 NLB 完全不可達**（不在 TG、且 TG 內舊節點因無本地 pod 轉 unhealthy：80/443 各僅 38-199 healthy）。這正是 WORKPKG-FT 未解事項 3 預警的情境，已實際發生。
4. **對容量的影響（正面）**：叢集 worker 由 3 台增至 **4 台**（總節點 5），可調度容量 +2 vCPU／+~7.6GiB RAM／+110 pods；`shared` pool 節點由 1 台（0-41）變 2 台（0-41、6-23），滿足 test-app/whoami 的 required podAntiAffinity（FT §未解事項 4 的資源前提已成立）。新節點在 **us-west-2c**，與 alertmanager PVC 所在 AZ 相同，利於重排程（FV §方案評估 6）。
5. **叢集外管理缺口**：此節點 **不在 terraform 管理內**（`hwyuan-infra/terraform/lab-cluster*` 無對應 tfstate 記錄；無 KeyPair、根碟 40GB gp3 **未加密**，與 CX 建議「根碟 ≥50GB encrypted」不符）。屬手動 launch 的 Lab 內臨時節點。

## 二、證據

### 2.1 Kubernetes 側（2026-12-16 ~16:10 台北實測）

```
$ kubectl get nodes -o wide
ip-172-31-6-23   Ready   <none>   13m   v1.37.3+rke2r1   172.31.6.23   <none>   Ubuntu 24.04.5 LTS   containerd://2.3.7-k3s1
```

- conditions：`MemoryPressure/DiskPressure/PIDPressure=False`、`Ready=True (KubeletReady)`；`Taints: <none>`；`Unschedulable: false`。
- labels 重點：`node-restriction.kubernetes.io/pool=shared`（與 0-41 同 pool）、`katacontainers.io/kata-runtime=true`、`topology.kubernetes.io/zone=us-west-2c`。
- capacity：`cpu=2`、`memory=7962840Ki`（~7.6GiB）、`pods=110`、`ephemeral-storage≈37.7GiB`。
- 節點上實際運行的 pod（實測）：`rke2-canal`、`rke2-traefik`、`ebs/efs-csi-node`、`kata-deploy`、`node-exporter`、`velero node-agent`、`loki-gateway`、`test-app/whoami`、`traefik/traefik-7d89667969-9sw9h`、`kata-test/*`。
- Kata 驗證：`kata-test` 的 `kata-cap`／`kata-srv`（runtimeClass=`kata`，handler `kata-qemu-runtime-rs`）曾於此節點 `Running`（08:07:30Z 起）→ QEMU sandbox 可啟動，`/dev/kvm` 可用（間接證據；未在節點內直接 `ls /dev/kvm`，因無 SSH/key）。`kata-deploy` DS 5/5 Ready。

### 2.2 AWS 側

```
$ aws ec2 describe-instances --filters Name=private-ip-address,Values=172.31.6.23
i-0eacd984ee9376403  m8i.large  172.31.6.23  running  2026-12-16T07:51:58Z  us-west-2c
Tags: Name=hwyuan-worker-kvm, role=worker, project=hwyuan
CpuOptions: CoreCount=1, ThreadsPerCore=2, NestedVirtualization=enabled
subnet-02cd48578aac2156c / sg-0a0ded879f15b2787 (hwyuan-lab-sg) / LabInstanceProfile / 無 KeyPair
卷：vol-02ec5e052eab04bd4 40GB gp3 Encrypted=False（根碟）
```

- 既有 worker tags 為 `hwyuan-worker-1/2/3`；新節點命名 `hwyuan-worker-kvm` 為獨立手動命名，非 terraform 產物（`terraform/lab-cluster*` 目录無 tfstate 收錄此 instance id，全 repo grep 僅命中 WORKPKG-FY/GG 兩份文件）。
- AMI `ami-07c8d811e6ed3823c`（Ubuntu 24.04.5），與 CX §未解事項 4 所指 AMI 相同。

### 2.3 Traefik／NLB TG 現況（實測）

- `kubectl -n traefik get pods -o wide`：新 RS `traefik-7d89667969` 兩 pod → `ip-172-31-6-23`（10.42.2.23）＋ `ip-172-31-38-199`（10.42.4.15）；舊 RS 已縮至 0。Service `externalTrafficPolicy: Local`、EXTERNAL-IP `<pending>`（LBC 未安裝，NLB 為 CLI 直建）。
- NLB `hwyuan-apps-nlb` listener：TCP 80→TG `hwyuan-traefik-80`（port 30879）、TCP 443→TG `hwyuan-traefik-443`（port 30091）。
- TG target health（rollout 後實測）：
  - `hwyuan-traefik-80`：172.31.38.199 **healthy**；172.31.0.41、172.31.30.184 unhealthy（Local policy 下无本地 traefik pod）。
  - `hwyuan-traefik-443`：172.31.38.199 **healthy**；0-41、30-184 unhealthy。
  - **172.31.6.23 不在任何 TG**（`hwyuan-admin-tg`、`hwyuan-console-tg-http` 亦未含）。
- 影響量化：NLB 入口容量實質上只剩 38-199 單點；6-23 上的 traefik pod 僅供 cluster 內（ClusterIP/NodePort 直連）流量。

## 三、未解決事項

1. **建立者無文件直證**：無 CloudTrail 查詢權限／无 launch 腳本歸檔，「CX 決策 A 執行產物」為屬性比對推定（m8i.large＋NV enabled＋`worker-kvm` 命名＋時間序）。`docs/WORKPKG-FR.md` 不存在；若 owner 知道實際執行包，應回填記載。
2. **NLB TG 未納管新節點**（FT 未解事項 3 已發生）：需把 `172.31.6.23:30879/30091` 加入 `hwyuan-traefik-80/443`，或（根本解）安裝 AWS Load Balancer Controller／以 IaC 動態維護 targets；否則 traefik 每轮 rollout 都可能把 pod 排到 TG 外節點，造成入口單點甚至全 unhealthy。本包範圍限文檔，未執行任何 TG 變更。
3. **不在 terraform／IaC 內**：Lab 重設時此節點不會被自動重建或清理；`STATUS-MATRIX.md`、`ONCALL-CHEATSHEET.md` 等「4 節點」假設待文件治理包更新（GG 未解事項 3 已記）。
4. **根碟 40GB 未加密**：與 CX 決策 A 建議（≥50GB、encrypted）不符；若此節點要長期承擔 Kata 基準測試，需 owner 決定是否重建或接受現況。
5. **`/dev/kvm` 為間接證據**：僅由 kata-runtimeClass pod Running 推定；如需直接證據，需節點 shell（無 key）或未來以 privileged pod 驗證。
6. **成本**：m8i.large＋NV 是否長期保留（GG 未解事項）待 owner 拍板；NV 本身無額外費用，但 m8i 與 t3 價差【不確定】。