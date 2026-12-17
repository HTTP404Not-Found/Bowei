# 叢集狀態快照（唯讀）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 〔WORKPKG-HT 註記（2026-12-16）〕本檔「4 節點／4 台／四節點」等敘述為 2026-12-16 第 5 台加入前的舊快照文字，依「只插入、不刪舊字」原則保留原文。叢集現況實為 **5 節點**：第 5 台 `hwyuan-worker-kvm`（`i-0eacd984ee9376403`、`m8i.large`、Nested Virtualization enabled、`172.31.6.23`／`184.35.219.188`、us-west-2c、RKE2 worker、Ready、供 Kata/KVM 驗證）。⚠️ 此節點為手動 launch、不在 terraform 管理內，**Lab 重設後可能消失**；是否長期保留待 owner 確認。權威值見 `docs/WORKPKG-GG.md` §2.1，詳情見 `docs/WORKPKG-GV.md`、`docs/WORKPKG-HT.md`。

- 時間：2026-12-16 06:38 CST（快照期間約 06:35–06:38，數字以多次觀測為準，見「注意事項」）
- KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
- 本快照完全唯讀：僅 kubectl get 與 curl，未做任何 apply/delete

## 1. 節點（kubectl get nodes -o wide）

| 節點 | 角色 | 狀態 | INTERNAL-IP | DiskPressure |
|---|---|---|---|---|
| ip-172-31-0-41 | <none> (worker) | Ready | 172.31.0.41 | False |
| ip-172-31-30-184 | <none> (worker) | Ready | 172.31.30.184 | **True** |
| ip-172-31-38-199 | <none> (worker) | Ready | 172.31.38.199 | **True** |
| ip-172-31-8-178 | control-plane,etcd | Ready | 172.31.8.178 (外部 44.247.27.229) | **True** |

- 4 節點全部 Ready，但 **3/4 節點 DiskPressure=True**（含 control-plane）。
- 版本 v1.37.3+rke2r1，Ubuntu 24.04.5，containerd 2.3.7。
- MemoryPressure / PIDPressure 全部 False。

## 2. Pod 總統計（kubectl get pods -A，按狀態）

快照期間集群仍在 churn（另一代理在活動），兩次觀測：

| 狀態 | 第一次 (~06:35) | 第二次 (~06:38) |
|---|---|---|
| Evicted | 887 | **1270** |
| ContainerStatusUnknown | 187 | 5 |
| Running | 26 | 17 |
| Completed | 19 | 28 |
| Pending | — | 13 |
| Error | 3 | 1 |
| ContainerCreating | 3 | — |

Evicted 分佈（第二次）：img-compat 1056、site-demo 175、hwyuan-portal 9、demo 7、kube-system 4。
→ 大量 pod 被 evict，與 DiskPressure 一致（kubelet 磁盘壓力驅逐）。

## 3. 各 namespace 狀態

### demo（5 Running / 其餘 Completed·Evicted·Error）
- nginx: 2 個 Running（68xkf、692nd），6 個 Completed，1 個 Evicted
- whoami: 2 個 Running（dpvjx、nnzwt），2 個 Error

### hwyuan-portal（2 Running）
- frontend-66665967d6-d8lt5：1/1 Running ✅
- backend-887c84957-l7tth：0/1 Running（ready=0，未通過 readiness）⚠️
- backend-887c84957-f68kl：Completed

### site-demo（0 Running）
- hwyuan-site 全部 pod 均為 Evicted / ContainerStatusUnknown ❌（175 個 Evicted）

### img-compat（0 Running）
- busybox-sleep 全部 Evicted / ContainerStatusUnknown（1056 個 Evicted）❌
- 仍在持續產生新 pod（Pending 13 個）→ 疑似仍有控制器/壓測在重試

### cert-demo、recovery-test、default
- 空（無任何 pod）

### kube-system（17 Running 中 19→13 多數 Running）
- etcd / kube-apiserver / controller-manager / scheduler / kube-proxy×4 / canal×4 / coredns×3 / metrics-server：Running ✅
- ⚠️ kube-apiserver 有 1 次重啟（RESTARTS=1）
- ❌ rke2-traefik 全部 Evicted（RKE2 的 NodePort/LoadBalancer 元件掛了）
- ❌ rke2-snapshot-controller：ContainerStatusUnknown + Pending
- 未見任何 Kyverno pod（已不在集群中；修復由另一代理處理）

## 4. curl 測試（NodePort，每格實測）

Service 定義：30080=demo/nginx、30081=demo/whoami、30082=site-demo/hwyuan-site、30090=hwyuan-portal/frontend（均為 NodePort）。

從本機（非集群內）測，curl -m 6/8：

| 節點 IP | :30080 | :30081 | :30082 | :30090 |
|---|---|---|---|---|
| 172.31.0.41 | 000 (連線失敗) | 000 | 000 | 000 |
| 172.31.30.184 | 000 | 000 | 000 | 000 |
| 172.31.38.199 | 000 | 000 | 000 | 000 |
| 172.31.8.178 | 000 | 000 | 000 | 000 |
| 44.247.27.229 (外部 IP) | 000 | 000 | 000 | 000 |

- 「000」= curl 無法建立連線/逾時，非 HTTP 錯誤碼。
- 可能原因：(a) 本機與節點私有 IP 不在同一網路且安全組未開 NodePort；(b) rke2-traefik 全數 Evicted，NodePort 入口本身已失效。
- 注意：這不代表服務在集群內也不通（未在集群內測，因唯讀限制不建 pod）。

## 5. 結論

**還活著：**
- 4 節點全部 Ready，控制平面（etcd/apiserver/scheduler/controller-manager）與 CNI（canal）、DNS（coredns）、metrics-server 正常運行。
- demo namespace 有 2 個 nginx + 2 個 whoami pod Running。
- hwyuan-portal frontend Running；backend 執行中但 readiness 未通過。

**掛掉／不健康：**
- 3/4 節點（含 control-plane）DiskPressure=True → 是 Evicted 風暴（>1200 pods）的直接原因。
- rke2-traefik 全 Evicted → NodePort 服務入口失效，所有 curl 測試 000。
- site-demo、img-compat 的應用 pod 0 個 Running（全 Evicted/unknown）。
- kube-apiserver 曾重啟 1 次；rke2-snapshot-controller 不健康。

**注意事項：** 快照期間集群仍在變動（Evicted 887→1270、Running 26→17），img-compat 疑似還有控制器在重試；本文件數字為 06:35–06:38 區間的觀測值。
