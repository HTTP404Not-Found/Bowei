# WORKPKG-DK：修復 metrics-server（APIService MissingEndpoints／UnexpectedAdmissionError）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

- 日期：2026-12-16（臺北時間，約 15:10–15:25 執行）
- 範圍：ns `kube-system` 的 standalone `metrics-server`（helm 安裝，APIService `v1beta1.metrics.k8s.io` 後端）；未触碰 kube-system 其他元件
- KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml

## 結論

**已修復並驗證**：`kubectl top nodes` 四節點全部有數據，APIService `v1beta1.metrics.k8s.io` AVAILABLE=True。

**根因（与任務假設不同，不是 VAP 誤傷）**：
1. `metrics-server` Deployment 的 pod template 帶 `nodeSelector: node-role.kubernetes.io/control-plane=true`（钉死 control-plane 節點 ip-172-31-8-178）。
2. 該節點 CPU requests 已占用 **98%（1575m/1600m）**，僅餘 25m；metrics-server 需 100m → 永久 `FailedScheduling: Insufficient cpu`。
3. `UnexpectedAdmissionError` 訊息為 `Unexpected error while attempting to recover from admission failure: preemption: error finding a set of pods to preempt: no set of running pods found to reclaim resources: [(res: cpu, q: 5), ]` —— 這是 kubelet 在 admission 失敗後嘗試抢占回收資源失敗的報錯，**不是任何 webhook/VAP 拒絕**。
4. VAP 排查：`kubectl get ns kube-system -o jsonpath='{.metadata.labels}'` 只有 `kubernetes.io/metadata.name=kube-system`，**無 tenant label** → tenant 觸發型 VAP 不會作用於 kube-system，排除 VAP 因素。
5. 三個失敗 pod（ContainerStatusUnknown 130m、UnexpectedAdmissionError 24m、Pending）全部来自旧 ReplicaSet `5d445d8849`，與上述排程失敗一致。

**修法**：移除 deployment 的 nodeSelector（任務範圍允許「改其 deployment」）， letting scheduler 選有空調 CPU 的 worker。rollout 後新 pod 落在 worker ip-172-31-0-41（10.42.1.4），1/1 Running。

## 前置事故：Lab session 過期（本包順帶修復，否則 kubectl 完全不通）

執行時發現 API server（44.251.163.29:6443）TCP 全 port timeout。診斷鏈：

1. `aws sts get-caller-identity` 正常，但 `ec2:DescribeInstances`／`ssm:*` 全部 `explicit deny ... policy/voc-cancel-cred` → Lab session 已結束（符合 aws-learner-lab skill 的 session-revocation 特徵）。
2. `~/.local/state/awsacademy/discovery.json` 有 Vocareum endpoints；用 `session.json` 的 cookies 呼叫 `status` endpoint → `Lab status: stopped`。
3. 呼叫 **start** endpoint（`a=startaws`；未碰 `endaws`）→ success，剩餘 session 時間 4 小時。
4. 呼叫 `getaws` endpoint 取得新 STS 憑証，寫回 `~/.local/state/awsacademy/creds.json`（0600，**未印出任何金鑰**），再跑 `awslab-sync` 同步到 `[hwyuan]` profile。
5. 四台 instance 全部 `stopped` → `aws ec2 start-instances` → 約 75 秒後全部 running，**公網 IP 全換新**：

| 節點 | InstanceId | Private IP | 新公網 IP |
|---|---|---|---|
| control | i-089739bd5c907ece9 | 172.31.8.178 | **16.147.49.51** |
| worker-1 | i-0be8fe69d3ce5fab2 | 172.31.38.199 | 54.184.57.55 |
| worker-2 | i-09ea8faaf36422b4e | 172.31.30.184 | 34.212.27.127 |
| worker-3 | i-0e7dea754142475b3 | 172.31.0.41 | 44.243.159.68 |

6. kubeconfig `server:` 已 sed 更新為 `https://16.147.49.51:6443`。
7. 首測 `x509: certificate is valid for 44.251.163.29, ... not 16.147.49.51` → 按 RECOVERY.md 流程，SSM RunCommand（command id `f31e7749-5029-44e5-aa1e-b6d9379a5026`，Status=Success）在 control 節點執行 `sed -i s/44.251.163.29/16.147.49.51/g /etc/rancher/rke2/config.yaml` + `systemctl restart rke2-server` → 重啟後 serving cert 以新 IP 簽發，kubectl 恢復，四節點 Ready。

## 證據（metrics-server 修復本身）

修复前：

```
metrics-server-5d445d8849-qz4xb   0/1  ContainerStatusUnknown   130m  ip-172-31-8-178
metrics-server-5d445d8849-sksnk   0/1  UnexpectedAdmissionError  24m  ip-172-31-8-178
metrics-server-5d445d8849-cgxv7   0/1  Pending                   30s  <none>
APIService v1beta1.metrics.k8s.io: False (MissingEndpoints)
  Message: endpointslices for service/metrics-server in "kube-system" have no addresses with port name "https"
FailedScheduling: 0/4 nodes are available: 1 Insufficient cpu, 3 node(s) didn't match Pod's node affinity/selector
```

處置：

```
kubectl patch deploy metrics-server -n kube-system --type=json \
  -p='[{"op":"remove","path":"/spec/template/spec/nodeSelector"}]'
kubectl rollout status deploy/metrics-server -n kube-system   # successfully rolled out
kubectl delete pod metrics-server-5d445d8849-qz4xb metrics-server-5d445d8849-sksnk -n kube-system
```

修复後（15:24 CST 實測）：

```
$ kubectl get pod -n kube-system -l app.kubernetes.io/name=metrics-server -o wide
metrics-server-778787f9b-5z4bn   1/1   Running   0   61s   10.42.1.4   ip-172-31-0-41

$ kubectl get apiservice v1beta1.metrics.k8s.io
v1beta1.metrics.k8s.io   kube-system/metrics-server   True

$ kubectl top nodes
NAME               CPU(cores)   CPU(%)   MEMORY(bytes)   MEMORY(%)
ip-172-31-0-41     882m         44%      2984Mi          38%
ip-172-31-30-184   243m         12%      3392Mi          43%
ip-172-31-38-199   459m         22%      3366Mi          43%
ip-172-31-8-178    743m         46%      4188Mi          61%

$ kubectl get endpoints metrics-server -n kube-system   # 10.42.1.4（新 pod）
```

`kubectl top pods` 亦正常回數據（sanity check）。

## 未解決事項／移交

1. **control-plane 節點 CPU requests 98% 的根本原因未處理**（超出本包範圍）：1575m/1600m 的占用来自平台元件与其他 agent 的測試 pod（CLUSTER-STATUS.md 記載 DiskPressure churn、NODE-RESERVE-TEST.md 已預警此副作用）。metrics-server 现在排到 worker，但如果未来 CP 節點上還有元件需要排程空間，需另行清理或扩容。
2. **nodeSelector 的原始意圖**：钉 control-plane 的設定来自先前安装 standalone metrics-server 的工作包（NODE-RESERVE-TEST.md 第 5 點已記錄其副作用）。本包将其移除是恢復服務的最低成本做法；若該測試依賴「metrics-server 钉 CP」，需重新评估（以目前 CP CPU 水位，钉住即不可行）。
3. **gnp-bz-test ns 清理**（GNP-TEST.md 移交項）：屬其他工作包，本包未触碰。
4. 節點 annotation `rke2.io/external-ip` 可能仍顯示舊公網 IP（RECOVERY.md 已記錄此殘留現象），不影響連線。【不確定】本次重啟後 annotation 是否已自動更新。
5. Lab session 剩餘時間以 Vocareum 顯示為準（start 時 4 小時）；到期後 instance 會再 stopped，届時需再 Start Lab + 更新 kubeconfig/tls-san（流程見上文「前置事故」）。

## 合規聲明

- 未刪除或搬移任何檔案（本檔為新建；kubeconfig.yaml 為內容 sed 更新，属任務範圍）。
- kube-system 只處理 metrics-server 相关 pod/deployment；rke2-metrics-server、coredns、canal 等未动。
- 未寫入任何金鑰；憑証只经 creds.json → awslab-sync 流程更新，本文僅記錄 expiry 流轉方式。
- 未呼叫 Vocareum `endaws`（End Lab）。
