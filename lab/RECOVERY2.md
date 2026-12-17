# RECOVERY2.md — 工作包 DQ：新 session 公網 IP 全換後集群恢復記錄

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 〔WORKPKG-HT 註記（2026-12-16）〕本檔「4 節點／4 台／四節點」等敘述為 2026-12-16 第 5 台加入前的舊快照文字，依「只插入、不刪舊字」原則保留原文。叢集現況實為 **5 節點**：第 5 台 `hwyuan-worker-kvm`（`i-0eacd984ee9376403`、`m8i.large`、Nested Virtualization enabled、`172.31.6.23`／`184.35.219.188`、us-west-2c、RKE2 worker、Ready、供 Kata/KVM 驗證）。⚠️ 此節點為手動 launch、不在 terraform 管理內，**Lab 重設後可能消失**；是否長期保留待 owner 確認。權威值見 `docs/WORKPKG-GG.md` §2.1，詳情見 `docs/WORKPKG-GV.md`、`docs/WORKPKG-HT.md`。

日期：2026-12-16（臺北時間 15:19–15:25）
範圍：kubeconfig IP 更新、control tls-san 確認、rke2-server 狀態、4 節點 Ready 驗証、NodePort 驗証。
憑証：`[hwyuan]` profile 已 awslab-sync 至 15:18 新憑証，STS 驗証 OK（帳號 175827184138、voclabs role）。本檔不含任何金鑰。

## 1. 實例狀態與新公網 IP（stop→start 後全部更新）

四台均 `running`，SSM 可達：

| 節點 | InstanceId | 舊公網 IP | 新公網 IP |
|---|---|---|---|
| control | i-089739bd5c907ece9 | 44.251.163.29 | **16.147.49.51** |
| worker-1 | i-0be8fe69d3ce5fab2 | — | **54.184.57.55** |
| worker-2 | i-09ea8faaf36422b4e | — | **34.212.27.127** |
| worker-3 | i-0e7dea754142475b3 | — | **44.243.159.68** |

Private IP 未變（worker 的 `server: https://172.31.8.178:9345` 仍有效，無需更動）。

## 2. kubeconfig 更新

`/home/ubuntu/hwyuan/lab/kubeconfig.yaml` server 已 sed 更新：
`https://44.251.163.29:6443` → `https://16.147.49.51:6443`

## 3. control tls-san（SSM 檢查）

SSM RunCommand（command 2d8fe3a3-5994-4aed-b547-32242bc0ddca）讀 `/etc/rancher/rke2/config.yaml`：
**tls-san 已含新 IP 16.147.49.51**（檢查時已由平行工作包完成更新＋重啟；rke2-server 於 15:20:51 CST 進入 start，其後 `active`）。
本工作包未重複 append（避免 duplicated entry），僅驗証最终狀態：

```yaml
tls-san:
  - 16.147.49.51
```

kubectl 對 `https://16.147.49.51:6443` 無 x509 SAN 錯誤 → tls-san 生效確認。

## 4. 節點驗証

`kubectl get nodes`（timeout 20s）四台全 **Ready**：

```
ip-172-31-0-41     Ready
ip-172-31-30-184   Ready
ip-172-31-38-199   Ready
ip-172-31-8-178    Ready   (control-plane,etcd)
```

VERSION 全 v1.37.3+rke2r1。
注：control 節點 EXTERNAL-IP 顯示 44.247.27.229（舊 session cloud-provider annotation 殘留，不影響連線，同 WORKPKG-AB 記錄）。

## 5. NodePort 驗証（4 新公網 IP × 4 連接埠 = 16 組合）

全部 **HTTP 200**：

| 公網 IP | 30080 | 30081 | 30082 | 30090 |
|---|---|---|---|---|
| 16.147.49.51 (control) | 200 | 200 | 200 | 200 |
| 54.184.57.55 (worker-1) | 200 | 200 | 200 | 200 |
| 34.212.27.127 (worker-2) | 200 | 200 | 200 | 200 |
| 44.243.159.68 (worker-3) | 200 | 200 | 200 | 200 |

服務對應：30080=demo/nginx、30081=demo/whoami、30082=site-demo/hwyuan-site、30090=hwyuan-portal/frontend。

## 6. 過程備註

- 第一次 NodePort 掃描時 30082/30090 回 000：瞬時狀態（pod 剛重啟、endpoints 尚未填充）；其他子代理正在 redeploy hwyuan-portal（backend/frontend 有新 ReplicaSet）。數分鐘後重測全 200。
- SG（sg-0a0ded879f15b2787）30080/30081/30082/30090/80/443 均 0.0.0.0/0，6443/9345 白名單 140.245.120.154/32 → 無需修改。
- 未刪除或搬移任何檔案；未動其他子代理的資源。
