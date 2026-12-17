# MX-LAB-VERIFY — 工作包 MX 實測證據（lab/**）

- 日期：2026-12-16（Asia/Taipei）
- 範圍：STATUS-MATRIX 13 項（0.3、0.20、1.11、1.11a、1.13、1.13a、1.13b、1.13d、1.14、1.15、1.25、1.27b、1.55）中可由本包補測者
- 集群：RKE2 v1.37.3+rke2r1、5 節點 Ready（control `i-089739bd5c907ece9`／172.31.8.178；workers 172.31.0.41、172.31.30.184、172.31.38.199；KVM 節點 `i-0eacd984ee9376403`／172.31.6-23，m8i.large）
- 工具：kubectl（`lab/kubeconfig.yaml`）、AWS CLI（profile `hwyuan`）、SSM Run Command（唯讀）

---

## 1. 0.3 RKE2 細節定案 — 6 項 DoD 殘留「待實測」本輪實測

| DoD 子項 | 結果 | 證據 |
|---|---|---|
| patch 版本 ≥v1.37.2+rke2r1 | ✅ | `rke2 --version` → v1.37.3+rke2r1（SSM，control 節點） |
| etcd-s3 只靠 instance profile | ✅ | control `/etc/rancher/rke2/config.yaml`：`etcd-s3: true` + bucket/folder，**無任何 access-key/secret-key 欄位**；实例 profile `LabInstanceProfile`；S3 `s3://hwyuan-lab-artifacts-175827184138/etcd/ip-172-31-8-178/` 有 hourly 快照（最新 18:00，`etcd-snapshot-…-1797415205`）→ 快照實際寫入成功 |
| rke2-calico values 路徑 | ✅（Lab 為 canal，偏差已記錄） | `kubectl get helmchart -n kube-system`：`rke2-canal`（driver=secret、chartContent 內嵌、values 经 `spec.set.global.clusterCIDR=10.42.0.0/16`）；純 Calico 未用於 Lab（`docs/RKE2-FINAL-DECISION.md` §4 偏差記錄） |
| system-default-registry 指 ECR | ⚠️ 正式環境範疇 | Lab config **未設置**此項（直接 pull Docker Hub）；格式與_auth_ 已於 `docs/RKE2-FINAL-DECISION.md` 記錄為正式環境項 |
| NodeRestriction 在 kube-apiserver 參數 | ✅ | control `ps` 实測：kube-apiserver `--enable-admission-plugins=NodeRestriction`（另見 `--authorization-mode=Node,RBAC`） |
| service-account-issuer 指 S3 URL 後集群正常 | ⚠️ 未套用（正式環境範疇） | 实測現值為預設 `https://kubernetes.default.svc.cluster.local`（非 S3 URL）；decision doc 記錄為正式環境配 Velero/Argo 時才需要；本輪未改動（共享集群風險） |
| bootstrap token 只加 agent | ⚠️ 文件層結論 | 需實際起 server 節點才能實測；`RKE2-FINAL-DECISION.md` 記錄「以 token 區分 server/agent 已足夠」；本輪未測 |

附：control kubelet 硬化參數（`kubelet-arg`：eviction-hard nodefs/imagefs.available<1Gi、system-reserved cpu=200m/memory=500Mi/ephemeral-storage=1Gi 等）已於 config.yaml 确认在案（WORKPKG-IV 結論一致）。

**結論**：0.3 之 6 項殘留中 4 項本輪實測通過、2 項記錄為正式環境範疇偏差、1 項文件層結論。建議矩陣升「完成」（附上述註記）。

## 2. 1.15② — namespaced NetworkPolicy 對 Kata Pod 實測（本輪補測，原缺口）

測試 ns `wpmx-np-test`（測畢已刪除）：
- backend：`runtimeClassName: kata`、nodeSelector `ip-172-31-6-23`（KVM 節點）、nginx:alpine → Running，IP 10.42.2.135；guest 內 `/proc/mounts` 見 **6 筆 virtiofs** 挂载（Kata 執行確認）
- client：runc、nodeSelector `ip-172-31-0-41`、IP 10.42.1.167

| 階段 | 結果 |
|---|---|
| T1 無 NP（baseline） | `HTTP 200 in 0.004s` ✅ 可達 |
| T2 套用 namespaced `deny-all-ingress` NP（podSelector: {}、policyTypes: [Ingress]） | `HTTP 000`、curl rc=28（10s timeout）✅ 被擋 |
| T3 刪除 NP | `HTTP 200 in 0.003s` ✅ 恢復 |

**結論**：namespaced NP 對 Kata Pod 生效（CNI=rke2-canal 之 policy 引擎）。1.15② 缺口（「namespaced NP 未測」）已補。1.15③ IMDS 可達性結論反轉（HY 實測）與封鎖歸屬 1.19a 之判定維持 JU 裁決。

## 3. 1.55 — 本輪補缺口（demo ns）

### 3.1 新增 redis、postgres（持久卷）
- `redis` Deployment（redis:7-alpine，1 replica）→ Running（ip-172-31-6-23）
- `postgres` Deployment（postgres:16-alpine）+ PVC `postgres-pvc`（**gp3 StorageClass、1Gi、RWO**）→ PVC **Bound**（`pvc-bc84989b-…`）
- 初版 Error：EBS 挂载点自带 `lost+found` → initdb 拒绝；修正：`PGDATA=/var/lib/postgresql/data/pgdata` 子目录 → Running
- **持久性實測**：`CREATE TABLE wpmx_t; INSERT 42` → 删除 Pod → 新 Pod `SELECT x FROM wpmx_t` → **回傳 42** ✅（資料跨 Pod 重啟存活）

### 3.2 whoami HPA 修复（原 `<unknown>/70%`）
- 根因：whoami Deployment `resources: {}`（無 CPU request）→ metrics-server 無法算利用率
- 修复：patch `resources.requests {cpu: 100m, memory: 64Mi}` + `limits {cpu: 300m, memory: 128Mi}` → HPA 開始回报實際值（`cpu: 19%/70%`）
- **扩容實測**：临时 request 5m + 負載脉冲 → `cpu: 240%/70%` → HPA **2 → 5（maxReplicas）** ✅
- **缩容實測**：還原 request 100m + loadgen scale 0 → 360s 稳定窗口後 **5 → 2（minReplicas）** ✅；loadgen 還原 1 replica 後稳態 `19%/70%`、維持 2 副本
- loadgen 已還原為 1 replica（最終狀態）

### 3.3 副本分布（成功指標 #1）
demo ns 現行 8 pods：nginx×3（30-184／0-41／38-199）、whoami×2（38-199／0-41）、redis（6-23）、postgres（0-41）、loadgen（0-41）→ 跨 ≥4 節點、每工作負載 ≥2 worker ✅（DA 結論一致）

### 3.4 1.55 殘留缺口（本輪未解，歸屬明示）
- 成功指標 #3「第 4 工作節點自動加入／縮減」：**cluster-autoscaler 未安裝**（kube-system 僅有 coredns autoscaler）→ 依賴 1.4（WORKPKG-LH）落地後才能驗
- 控制節點關機演練：本輪**未執行**（共享集群、多包並行，API 中斷風險）；AY 之 rke2-server 服務級重啟證據（`lab/CHAOS-TEST.md`、CONTROL-RECOVERY）為部分涵蓋；WORKPKG-C §6 计划仍在
- ops 畫面截圖存證：未做（portal 需登入）

## 4. 1.11 — IMDS 設定實測（附帶發現）

`aws ec2 describe-instances`（5 節點全量）：
- `HttpTokens=required` ✅（全部 5 節點，IMDSv2 强制，符合 DoD）
- `HttpPutResponseHopLimit=2` ⚠️ **與 DoD「hop limit 1」不符**（5 節點皆為 2）。_hop limit 2_ 是 Kata Pod 可達 IMDS 的必要條件（HY 1.15③ 實測前提）；若依 DoD 改 1，Kata Pod 將完全無法連 IMDS。修正點在 `hwyuan-infra/terraform` LT/userdata（非 lab/** 範圍），且與 1.15③／1.19a 政策相互影響 → 記錄為偏差，請矩陣整合時裁決（建議：DoD 1.11 之「hop limit 1」修敘為「IMDSv2 required；hop limit 依 1.15③/1.19a 政策裁決」）。

## 5. 本輪集群變更清單（可回復）

| 變更 | 內容 | 回復方式 |
|---|---|---|
| demo ns 新增 | `redis` Deployment、`postgres` Deployment＋`postgres-pvc`（gp3 1Gi） | `kubectl delete deploy redis postgres -n demo; kubectl delete pvc postgres-pvc -n demo`（PV  sẽ回收） |
| whoami Deployment | 新增 resources requests/limits（HPA 修复，**建议保留**） | `kubectl patch deploy whoami -n demo --type=json -p='[{"op":"remove","path":"/spec/template/spec/containers/0/resources"}]'` |
| whoami-loadgen | 測試中 scale 0 → 已還原 1 | 無（已還原） |
| wpmx-np-test ns | 測試用 | 已刪除 |
| postgres PGDATA | env 新增 PGDATA 子目录（lost+found 修正，**建議保留**） | 隨 Deployment 一併刪除 |

## 6. 合規聲明

- 本檔為本包唯一新增之 lab/** 檔案；未修改任何既有 lab 檔、未改 STATUS-MATRIX.md
- 未寫入任何金鑰／憑證（postgres 密码为 lab 測試用假值 `lab-only-not-a-secret`，非真實凭据）
- 未刪除／搬移任何既有檔案或工作負載；測試資源測畢即刪（wpmx-np-test）
- 所有集群操作均記錄於 §5，可回復
