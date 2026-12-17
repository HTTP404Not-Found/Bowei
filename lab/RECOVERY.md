# RECOVERY.md — 工作包 AB：EC2 啟動與叢集恢復記錄

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 〔WORKPKG-HT 註記（2026-12-16）〕本檔「4 節點／4 台／四節點」等敘述為 2026-12-16 第 5 台加入前的舊快照文字，依「只插入、不刪舊字」原則保留原文。叢集現況實為 **5 節點**：第 5 台 `hwyuan-worker-kvm`（`i-0eacd984ee9376403`、`m8i.large`、Nested Virtualization enabled、`172.31.6.23`／`184.35.219.188`、us-west-2c、RKE2 worker、Ready、供 Kata/KVM 驗證）。⚠️ 此節點為手動 launch、不在 terraform 管理內，**Lab 重設後可能消失**；是否長期保留待 owner 確認。權威值見 `docs/WORKPKG-GG.md` §2.1，詳情見 `docs/WORKPKG-GV.md`、`docs/WORKPKG-HT.md`。

日期：2026-02-16（UTC 04:31–05:08）／臺北時間 12:31–13:08
範圍：4 台 EC2 啟動、kubeconfig IP 更新、磁碟扩容與清理、webhook/evicted pods 清除、叢集驗証。
憑証：新憑証已寫入 `~/.aws/credentials` 的 `[hwyuan]` profile，STS 驗證 OK（帳號 175827184138、voclabs role）。本檔不含任何金鑰。

## 1. 實例狀態與公網 IP（全部有變）

啟動前：四台均 `stopped`、PublicIpAddress=null。
`aws ec2 start-instances` 後約 1 分鐘全數 `running`，status checks 全 `ok`，SSM 全 `Online`。

| 節點 | InstanceId | Private IP | 舊公網 IP | 新公網 IP |
|---|---|---|---|---|
| control | i-089739bd5c907ece9 | 172.31.8.178 | 44.247.27.229 | **44.251.163.29** |
| worker-1 | i-0be8fe69d3ce5fab2 | 172.31.38.199 | 184.35.35.55 | **34.222.228.228** |
| worker-2 | i-09ea8faaf36422b4e | 172.31.30.184 | 44.243.34.0 | **44.248.204.186** |
| worker-3 | i-0e7dea754142475b3 | 172.31.0.41 | 34.221.146.47 | **44.247.15.1** |

Private IP 全部未變（worker 的 `server: https://172.31.8.178:9345` 設定仍有效，無需更動）。

## 2. kubeconfig 更新

`/home/ubuntu/hwyuan/lab/kubeconfig.yaml` server 已 sed 更新：
`https://44.247.27.229:6443` → `https://44.251.163.29:6443`

## 3. SG 檢查（sg-0a0ded879f15b2787）

- 6443、9345：`140.245.120.154/32`（本機出口 IP，`curl https://api.ipify.org` 確認相符）→ **無需修改**。
- 30080/30081/30082/30090、80、443：`0.0.0.0/0` → 外部可達。

## 4. TLS 憑証問題（重要）

首次 kubectl 失敗：`x509: certificate is valid for 44.247.27.229, ... not 44.251.163.29`。
原因：control 節點 `/etc/rancher/rke2/config.yaml` 的 `tls-san` 寫死舊公網 IP。
修法（SSM，command f3a7937e-7d6a-4f59-80d6-14b41c3a31a9）：

```
sed -i s/44.247.27.229/44.251.163.29/g /etc/rancher/rke2/config.yaml
systemctl restart rke2-server
```

重啟後 serving cert 以新 IP 簽發，kubectl 恢復正常。
注意：节点 annotation `rke2.io/external-ip` 與 ExternalIP address 仍顯示舊 IP 44.247.27.229（cloud-provider 中繼資料殘留），不影響連線，僅記錄。

## 5. 磁碟壓力修復（根碟 8GB → 30GB）

啟動後根碟仍 89–92% 高占用。處理：

1. SSM 清理（crictl 需指定 rke2 socket `/run/k3s/containerd/containerd.sock`，PATH 內無 crictl）：
   `crictl rmi --prune`、`apt-get clean`、`journalctl --vacuum-size=100M`。
2. **根碟扩容**：`aws ec2 modify-volume --size 30`（四顆 vol 全部成功，voclabs 允許）：
   - control: vol-0c296ee4c6f3224c4
   - worker-1: vol-0a48a50d83175f8e0
   - worker-2: vol-052cc3fe02ea8a341
   - worker-3: vol-07c8cd5259a9c2fc2
3. SSM 擴充分割區與檔案系統（t3 為 NVMe 裝置，非 /dev/sda）：
   `growpart /dev/nvme0n1 1` + `resize2fs /dev/nvme0n1p1`，四台全部 CHANGED 成功。

最終 `df -h /`（05:08 UTC）：

| 節點 | 使用率 |
|---|---|
| control (i-0897...ece9) | 29G / 6.5G used / **24%** |
| worker-1 (i-0be8...ab2) | 29G / 7.9G used / **28%** |
| worker-2 (i-09ea...b4e) | 29G / 6.0G used / **22%** |
| worker-3 (i-0e7d...75b3) | 29G / 5.8G used / **21%** |

## 6. Webhook 鎖死檢查

`kubectl get validatingwebhookconfigurations` 與 `mutatingwebhookconfigurations` 均回 **No resources found**——kyverno 的 webhook 配置已不存在（前次工作階段已删，或 kyverno ns 已被清空；`kyverno` ns 存在但無任何 deploy/daemonset/pod）。**本次無需刪除 webhook，寫入通道未被鎖死**（以實際 create/delete namespace 驗證，見下）。

## 7. Evicted / Failed pods 清除

- 初始 Failed pods：**1003**（幾乎全集中在 worker-1，976 個；原因均為 `The node had condition: [DiskPressure]`）。
- 分批刪除（注意：`kubectl get pods -A -o name` 輸出不含 namespace，直接 xargs delete 會打到 default ns 而 NotFound；需用 `namespace/name` 格式）。
- 三輪後 **Failed pods = 0**。
- 磁碟扩容後未再產生新 evicted pod。

## 8. 工作負載修復：hwyuan-portal（30090）

- 現象：backend/frontend `ImagePullBackOff`，ECR HEAD 回 **403 Forbidden**。
- 根因：`hwyuan-portal` ns 的 `ecr-pull` dockerconfigjson secret 是上一個工作階段建立的，**ECR token 已過期**（ECR login token 有效期限 12 小時）。ECR 端確認兩個 pinned digest 都還在（frontend `sha256:9ad6ce46...`、backend `sha256:0de471fa...`）。
- 修法：以 `aws ecr get-login-password` 重建 `ecr-pull` secret，删除兩個卡住的 pod 讓 deployment 重建。
- 結果：backend/frontend 均 `1/1 Running`。

## 9. 最终驗証（05:07–05:08 UTC）

### 節點狀態（kubectl get nodes）

```
NAME               STATUS   ROLES                AGE   VERSION
ip-172-31-0-41     Ready    <none>               9h    v1.37.3+rke2r1
ip-172-31-30-184   Ready    <none>               9h    v1.37.3+rke2r1
ip-172-31-38-199   Ready    <none>               9h    v1.37.3+rke2r1
ip-172-31-8-178    Ready    control-plane,etcd   9h    v1.37.3+rke2r1
```

四節點 conditions：Ready=True、DiskPressure=False、MemoryPressure=False、PIDPressure=False（control 另有 EtcdIsVoter=True）。

### Pod 狀態

85 pods：38 Running、47 Completed（Completed 為先前一次性任务残留，非 Failed）、0 Failed/Evicted。

### 外部 NodePort（curl http://44.251.163.29:<port>/）

| Port | Service | 結果 |
|---|---|---|
| 30080 | demo/nginx | **HTTP 200** |
| 30081 | demo/whoami | **HTTP 200** |
| 30082 | site-demo/hwyuan-site | **HTTP 200** |
| 30090 | hwyuan-portal/frontend | **HTTP 200**（修復 ECR secret 後） |

### 寫入探測

`kubectl create ns recovery-probe-ab` → created、Active；`kubectl delete ns` → 成功。**API 寫入通道正常，無 webhook 鎖死。**

## 10. 結論

- 四台 EC2 running、status checks ok、SSM Online。
- 公網 IP 全部更換；kubeconfig 與 control tls-san 已更新。
- 根碟 8GB→30GB、使用率降至 21–28%，DiskPressure 全數解除。
- Failed pods 1003→0；ECR 過期 secret 已重建；portal 恢復 Running。
- 四節點 Ready、四個 NodePort 全 200、寫入正常。**叢集完全恢復。**

## 遗留事項

1. 根碟虽已扩到 30GB，但下次 Learner Lab 工作階段到期重啟後公網 IP 又會變——tls-san 需再更新（或改用 Elastic IP / 自建 DNS）。
2. control 節點 annotation 的舊 ExternalIP（44.247.27.229）為 cloud-provider 殘留，未清除，無功能影響。
3. 47 個 Completed pods 為歷史残留，未刪除（不影響排程與验收）。
4. ECR pull secret _token 12 小時過期——portal 若要長期運行需排程刷新 secret 或改用 IRSA（本帳號不允許建 role，不可行）。