# WORKPKG-RC5｜根碟線上擴容＋分割區擴充＋kubelet 映像 GC 門檻

- **來源**：PD-2 緊急項 5（根碟太小）
- **日期**：2026-12-17（UTC 2026-12-16 晚間執行）
- **範圍**：hwyuan lab RKE2 集群全部 5 節點（含 kvm 節點 i-0eacd984ee9376403）
- **環境**：AWS_PROFILE=hwyuan、region us-west-2、KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml

## 一、問題描述

| 節點 | Instance | 內網 IP | 根碟（擴容前） | 擴容前使用率 |
|---|---|---|---|---|
| hwyuan-worker-1 | i-0be8fe69d3ce5fab2 | 172.31.38.199 | 30G gp3（vol-0a48a50d83175f8e0） | **77%**（剩 6.5G）⚠️ |
| hwyuan-worker-2 | i-09ea8faaf36422b4e | 172.31.30.184 | 30G gp3（vol-052cc3fe02ea8a341） | **70%**（剩 8.6G）⚠️ |
| hwyuan-worker-3 | i-0e7dea754142475b3 | 172.31.0.41 | 30G gp3（vol-07c8cd5259a9c2fc2） | 62% |
| hwyuan-control | i-089739bd5c907ece9 | 172.31.8.178 | 30G gp3（vol-0c296ee4c6f3224c4） | 50% |
| hwyuan-worker-kvm | i-0eacd984ee9376403 | 172.31.6.23 | 40G gp3（vol-02ec5e052eab04bd4） | 52% |

worker-1／worker-2 已逼近 eviction-hard（nodefs.available<1Gi）與 DiskPressure 風險區；與 1.11 CLUSTER-STATUS 教訓（預設磁碟過小）同源。

## 二、執行內容

### 1. EBS 線上加大（Lab 允許 modify-volume，實測成功）

五顆根碟全部 `aws ec2 modify-volume --size 60 --volume-type gp3` 線上擴容，**無需停機、無需卸載**：

- worker-1/2/3、control：30G → 60G
- worker-kvm：40G → 60G

### 2. 節點內分割區＋檔案系統擴充（SSM RunCommand，五台全部成功）

根碟皆為 NVMe（`/dev/nvme0n1`）＋ GPT ＋ ext4：

```
growpart /dev/nvme0n1 1        # 分割區 p1 延伸（CHANGED: size 60815327→123729887 sectors）
resize2fs /dev/nvme0n1p1       # ext4 線上擴充（on-line resizing required）
```

cloud-guest-utils（growpart）節點上原無，腳本自動 `apt-get install` 補裝。

### 3. kubelet 映像 GC 門檻收緊

kubelet 預設為 `imageGCHighThresholdPercent=85 / imageGCLowThresholdPercent=80`（configz 實查確認）。定案改為：

| 參數 | 原值（預設） | 新值 |
|---|---|---|
| image-gc-high-threshold | 85 | **80** |
| image-gc-low-threshold | 80 | **70** |

理由：根碟已是本次緊急項，GC 觸點下移可讓映像回收提前介入，保留更多 eviction 緩衝；80/70 仍屬保守區間，不會造成映像頻繁進出。

**套用手机台**：五台 `/etc/rancher/rke2/config.yaml` 皆先備份為 `config.yaml.bak-rc5`，再写入 `kubelet-arg` 兩條，並重啟服务（worker 重啟 `rke2-agent`、control 重啟 `rke2-server`）。

## 三、修改檔案清單

| 檔案 | 修改 |
|---|---|
| `lab/control-userdata.sh` | kubelet-arg 增加 image-gc-high/low 兩條 |
| `lab/worker-userdata.sh` | config.yaml heredoc 增加 kubelet-arg 區塊（image-gc 兩條） |
| `hwyuan-infra/terraform/lab-cluster/templates/control-userdata.sh.tftpl` | 同上（kubelet-arg 兩條） |
| `hwyuan-infra/terraform/lab-cluster/templates/worker-userdata.sh.tftpl` | 增加 kubelet-arg 區塊 |
| `hwyuan-infra/terraform/lab-cluster3/templates/control-userdata.sh.tftpl` | 同上（kubelet-arg 兩條） |
| `hwyuan-infra/terraform/lab-cluster3/templates/worker-userdata.sh.tftpl` | 增加 kubelet-arg 區塊 |
| `hwyuan-infra/terraform/lab-cluster/main.tf` | control `volume_size` 30→60；`worker_disk_size_gb` 預設 50→60 |
| `hwyuan-infra/terraform/lab-cluster3/main.tf` | control `volume_size` 30→60 |
| `hwyuan-infra/terraform/lab-cluster3/variables.tf` | `worker_disk_size_gb` 預設 50→60 |
| `docs/WORKPKG-RC5.md` | 本文件（新增） |

註：任務原文指「hwyuan-infra/lab userdata」；實際集群节点由 `lab/{control,worker}-userdata.sh` 手工 provision（無 EC2 terraform），故 lab 端腳本與 hwyuan-infra terraform 模板（lab-cluster／lab-cluster3）兩处同步更新，確保重建節點时不会退回 30G／預設 GC。

## 四、驗證結果（全數通過）

### df（五台全部 58G 可用 fs）

| 節點 | 擴容後 | 使用率 |
|---|---|---|
| worker-1 | 58G，剩 36G | **77% → 38%** |
| worker-2 | 58G，剩 38G | **70% → 35%** |
| worker-3 | 58G，剩 40G | 62% → 30% |
| control | 58G，剩 44G | 50% → 25% |
| worker-kvm | 58G，剩 38G | 52% → 34% |

### kubelet／集群健康

- `kubectl get nodes`：5 台全部 **Ready**（含 control-plane 重啟後）。
- configz 实查：五台 kubelet `imageGCHighThresholdPercent=80 / imageGCLowThresholdPercent=70` ✓。
- Pods：124 Running；唯一 CrashLoopBackOff 為 `test-app/whoami`（age 6h53m，**早於本次作業、既有問題**，與 RC5 無關）。
- control kubelet.log 僅有重啟瞬間（16:38 UTC）kube-proxy status patch 的 transient race 訊息，其後無錯誤。
- EBS 層：五顆 volume `describe-volumes` 均為 60G in-use ✓。

## 五、成本與後續

- 成本：gp3 $0.08/GB-月；4 台 +30G、kvm +20G ≈ **每月 +$11.2**（lab 可接受；正式環境本就該 60G 起跳）。
- 回滚：各節點 `config.yaml.bak-rc5` 可還原 GC 設定；EBS 扩容本身不可逆（只能再加大）。
- 後續建議（非本包範圍）：
  1. `scripts/ebs-daily-snapshot.sh` 已存在，確認其涵蓋新 volume id 即可（同 id，无需改）。
  2. worker eviction-hard 目前為 RKE2 預設 5%（control 已為 1Gi 硬化）；若未来節點重建，可考慮 worker userdata 同步加入 eviction 硬化。
  3. whoami CrashLoopBackOff 為既有問題，另案處理。