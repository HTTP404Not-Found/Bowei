# WORKPKG-FV：BL-042／BL-043 — control-plane taint 影響評估（結論：暫不施加）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（UTC+8；實測 15:48–15:58 CST／07:48–07:58Z）
> 依據：`docs/BACKLOG.md` BL-042、BL-043；`docs/WORKPKG-EL.md`；`docs/WORKPKG-CF.md`；`docs/RKE2-FINAL-DECISION.md` §6／§7
> 叢集：RKE2 `v1.37.3+rke2r1`（kubectl client `v1.37.4`），`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
> 限制遵守：未刪除／搬移任何檔案；未寫入金鑰；**未變更任何叢集設定**（本次決策為暫不施加 taint）；同一步驟零失敗（未達 3 次）。

## 一、結論

**決策：暫不施加 control-plane taint（NoSchedule），本次只交付影響評估。**

1. **現況**：5 個節點 `spec.taints` 皆為空；control-plane 節點 `ip-172-31-8-178` 無 taint（與 WORKPKG-EL／CF 記述一致）。
2. **DaemonSet 盤點（9 個）**：6 個容忍 NoSchedule（`ebs-csi-node`、`ebs-csi-node-windows`、`efs-csi-node`、`rke2-canal`、`kube-prometheus-stack-prometheus-node-exporter`、`nvidia-device-plugin-daemonset`〔僅容忍 GPU 專用 key，但其 nodeSelector 只選 GPU 節點〕）；**3 個完全無 toleration**：
   - `kube-system/kata-deploy`
   - `kube-system/rke2-traefik`（hostPort 80／443）
   - `velero/node-agent`
   這 3 個 DS 目前在 control-plane 節點都有 Running pod。
3. **影響**：`NoSchedule` 不會驅逐既有 pod，因此**施加當下不會中斷**；但 3 個無 toleration 的 DS 一旦重建（DS rollout、pod 被刪、節點重開機），新 pod 將無法排回 control-plane 節點，造成持續性覆蓋缺口：
   - `rke2-traefik`：control-plane 節點失去 ingress pod（該節點 hostPort 80／443 不再由 traefik 監聽；NodePort 仍由 kube-proxy 轉發）。
   - `kata-deploy`：control-plane 節點失去 kata runtime 的安裝／更新管理（節點標籤 `katacontainers.io/kata-runtime=true` 仍在）。
   - `velero/node-agent`：control-plane 節點上的 pod volume 檔案級備份／還原能力喪失（control-plane 上有 `alertmanager-0` 等使用 PVC 的 pod）。
4. **其他關鍵元件皆安全**（詳 §三）：standalone `metrics-server` 有 control-plane toleration；`kyverno` 4 個 Deployment 無 toleration 但完全未釘在 control-plane（全部在 worker）；`rke2-coredns`、`system-upgrade-controller` 有 control-plane toleration；`kube-proxy` 為 static pod（owner=Node），不受 taint 影響。
5. **依工作包規則「若會影響，只寫評估不施加」→ 本次不施加**：不下 `kubectl taint`、不改 `config.yaml`、不重啟 `rke2-server`。前置修補與施加程序列於 §五，待 owner 拍板或另包執行。

## 二、評估方法

1. `kubectl get nodes -o json | jq`：確認各節點 `spec.taints`、control-plane 標籤與所在 AZ。
2. `kubectl get ds -A -o json | jq`：逐一列出 9 個 DS 的 tolerations、nodeSelector、updateStrategy、hostPort。
3. `kubectl get pods -A --field-selector spec.nodeName=ip-172-31-8-178`：列出 control-plane 節點上全部 17 個 pod 與 owner kind／priorityClassName。
4. `kubectl get deploy,sts -A -o json | jq`：篩出 nodeSelector／affinity 指向 control-plane 的工作負載，逐一核對 tolerations（`metrics-server`、`rke2-metrics-server`、`rke2-coredns`、`kyverno`、`alertmanager`、`kube-prometheus-stack-operator`、`system-upgrade-controller`）。
5. 核對 static pod（etcd／apiserver／controller-manager／scheduler／kube-proxy／cloud-controller-manager）之 ownerReferences 為 `Node`，確認 taint 不影響 kubelet 直接管理的靜態 pod。
6. 核對 control-plane 上有 PVC 的 pod 之 PV nodeAffinity 與各 worker 所在 AZ，確認重排程無硬性卡死（us-west-2c 已有 worker `ip-172-31-6-23`）。

## 三、證據

### 3.1 節點與 taint 現況（15:55 CST／07:55Z）

```text
$ kubectl get nodes -o wide
NAME               STATUS   ROLES                AGE    VERSION
ip-172-31-0-41     Ready    <none>               12h    v1.37.3+rke2r1
ip-172-31-30-184   Ready    <none>               12h    v1.37.3+rke2r1
ip-172-31-38-199   Ready    <none>               12h    v1.37.3+rke2r1
ip-172-31-6-23     Ready    <none>               <4m    v1.37.3+rke2r1   ← 評估期間新加入
ip-172-31-8-178    Ready    control-plane,etcd   12h    v1.37.3+rke2r1

$ kubectl get nodes -o json | jq -r '.items[] | [.metadata.name, ((.spec.taints // [])|tostring)] | @tsv'
ip-172-31-0-41	[]
ip-172-31-30-184	[]
ip-172-31-38-199	[]
ip-172-31-6-23	[]
ip-172-31-8-178	[]
```

- `ip-172-31-8-178`：labels 含 `node-role.kubernetes.io/control-plane=true`、`node-role.kubernetes.io/etcd=true`；`spec.taints` 為 `null`。
- 節點分布：1 control-plane（us-west-2c）＋4 worker（0-41 在 2c、30-184 在 2b、38-199 在 2a、6-23 在 2c 新加入）。
- 節點標籤 `node-role.kubernetes.io/control-plane=true` 已存在，施加 taint 的 key／value 可沿用 §7 定案的 `node-role.kubernetes.io/control-plane=true:NoSchedule`。

### 3.2 DaemonSet toleration 盤點（`kubectl get ds -A -o json | jq`，共 9 個）

| # | Namespace／Name | nodeSelector | tolerations（摘要） | 容忍 control-plane NoSchedule？ | CP 節點現有 pod |
|---|---|---|---|---|---|
| 1 | `kube-system/ebs-csi-node` | `kubernetes.io/os=linux` | `[{operator: Exists}]`（全容忍） | ✅ | `ebs-csi-node-7nvq6` Running |
| 2 | `kube-system/ebs-csi-node-windows` | `kubernetes.io/os=windows` | `[{operator: Exists}]` | ✅（desired 0） | 無（非 Windows 節點） |
| 3 | `kube-system/efs-csi-node` | `kubernetes.io/os=linux` | `[{operator: Exists}]` | ✅ | `efs-csi-node-dmcvr` Running |
| 4 | `kube-system/kata-deploy` | `{}` | `[]` | ❌ **無** | `kata-deploy-hlwr4` Running |
| 5 | `kube-system/rke2-canal` | `kubernetes.io/os=linux` | `NoSchedule Exists`＋`CriticalAddonsOnly Exists`＋`NoExecute Exists` | ✅ | `rke2-canal-9dfgz` Running |
| 6 | `kube-system/rke2-traefik` | `kubernetes.io/os=linux` | `[]` | ❌ **無** | `rke2-traefik-28c6l` Running（hostPort 80／443） |
| 7 | `monitoring/kube-prometheus-stack-prometheus-node-exporter` | `kubernetes.io/os=linux` | `NoSchedule Exists` | ✅ | `...-node-exporter-jvw4k` Running |
| 8 | `nvidia-device-plugin/nvidia-device-plugin-daemonset` | `hwyuan.uk/node-class=gpu` | `NoSchedule hwyuan.uk/dedicated Exists`＋`NoSchedule node-restriction.kubernetes.io/pool Exists` | ⚠️ 否，但只排 GPU 節點（control-plane 非 GPU） | 無（0／0） |
| 9 | `velero/node-agent` | `{}` | `[]` | ❌ **無** | `node-agent-lpqh4` Running |

補充：
- 3 個無 toleration DS 的 `updateStrategy` 皆為 `RollingUpdate`（`maxUnavailable: 1`）。
- `rke2-traefik` 容器宣告 `hostPorts: [80, 443]`；`kata-deploy`、`node-agent` 無 hostPort。
- 管理方式：`rke2-traefik` 為 Helm 管理（`helm.sh/chart=rke2-traefik-42.4.203`，release `rke2-traefik-kube-system`）；`velero/node-agent` 標籤 `helm.sh/chart=velero-12.2.6`（以 kubectl last-applied 管理）；`kata-deploy` 無 Helm 標籤（kubectl last-applied）。

### 3.3 control-plane 節點既有 pods（17 個）

| 類別 | Pods | 說明 |
|---|---|---|
| Static pods（owner=`Node`，`system-cluster-critical`） | `etcd`、`kube-apiserver`、`kube-controller-manager`、`kube-scheduler`、`kube-proxy`、`cloud-controller-manager` | kubelet 直接管理，**不受 taint／scheduler 影響**（`kube-proxy` 因此無需 toleration） |
| DaemonSet pods（7） | `ebs-csi-node-7nvq6`、`efs-csi-node-dmcvr`、`kata-deploy-hlwr4`、`rke2-canal-9dfgz`、`rke2-traefik-28c6l`、`...node-exporter-jvw4k`、`velero/node-agent-lpqh4` | 其中 `kata-deploy`、`rke2-traefik`、`node-agent` 所屬 DS 無 toleration |
| Deployment／STS pods（4） | `rke2-coredns-...-8t97t`（有 control-plane toleration）、`alertmanager-kube-prometheus-stack-0`（無 toleration）、`kube-prometheus-stack-operator-...-979m8`（無 toleration）、`system-upgrade-controller-...-mtmns`（有 control-plane toleration＋nodeAffinity control-plane） | `NoSchedule` 不驅逐，故維持 Running；`alertmanager`／operator 若重建會改排 worker（`alertmanager` PVC 在 us-west-2c，已有 worker `ip-172-31-6-23` 可承接） |

### 3.4 非 DaemonSet 關鍵元件 toleration／nodeSelector

| 元件 | 類型／replicas | nodeSelector／affinity | tolerations | 判定 |
|---|---|---|---|---|
| `kube-system/metrics-server`（standalone） | Deployment／1 | 現行 spec `nodeSelector: null`（pod 在 `ip-172-31-0-41` Running，07:23Z 重建） | 含 `node-role.kubernetes.io/control-plane:NoSchedule Exists`（另 not-ready／unreachable NoExecute 300s） | ✅ 不受影響（註：CF 記錄的 `nodeSelector=control-plane` 已不在現行 spec；tolerations 仍在） |
| `kube-system/rke2-metrics-server` | Deployment／1 | `kubernetes.io/os=linux` | 無 | ✅ 不受影響（pod 在 worker `ip-172-31-38-199`） |
| `kube-system/rke2-coredns-rke2-coredns` | Deployment／2 | `kubernetes.io/os=linux`＋podAntiAffinity | 含 control-plane NoSchedule Exists、etcd NoExecute Exists、CriticalAddonsOnly | ✅ 不受影響 |
| `system-upgrade/system-upgrade-controller` | Deployment／1 | nodeAffinity **必須** `node-role.kubernetes.io/control-plane`（Exists） | 5 條，含 control-plane NoSchedule Exists、etcd NoExecute Exists | ✅ 不受影響（設計上就排 CP） |
| `kyverno` 4 個 Deployment（admission ×2、background ×1、cleanup ×1、reports ×1） | Deployment | 僅 `kubernetes.io/os=linux` 或空；**無** control-plane nodeSelector／affinity | 全部無 toleration | ✅ 不受影響：全部 pod 在 worker（30-184／38-199）；taint 後仍排 worker，符合「租戶元件不排 CP」方向 |
| `kube-system/kube-proxy` | 靜態 pod（owner=`Node`，非 DS） | — | — | ✅ 不受 taint 影響 |

### 3.5 taint 語意確認

- `NoSchedule` 僅阻擋新 pod 排入，不驅逐既有 pod；目前 CP 節點 17 個 pod 會續跑。
- 靜態 pod 由 kubelet 直接管理，不受 taint 影響（`kube-proxy` 安全）。
- 風險集中在「DS pod 重建後無法排回 CP 節點」：影響是持續性功能覆蓋缺口，而非立即中斷。

## 四、影響判定與決策

| 元件 | 是否有 control-plane toleration | 施加當下影響 | 重建後影響 | 判定 |
|---|---|---|---|---|
| `rke2-canal`、`ebs-csi-node`、`efs-csi-node`、node-exporter | 有 | 無 | 無 | 安全 |
| `nvidia-device-plugin` | 無，但只選 GPU 節點 | 無 | 無 | 安全 |
| `metrics-server`（standalone） | 有 | 無 | 無 | 安全 |
| `rke2-metrics-server` | 無，但跑 worker | 無 | 仍排 worker | 安全 |
| `rke2-coredns` | 有 | 無 | 無 | 安全 |
| `system-upgrade-controller` | 有（且 nodeAffinity CP） | 無 | 無 | 安全 |
| `kyverno`（4 Deployments） | 無，但全在 worker | 無 | 仍排 worker | 安全 |
| `kube-proxy`（static pod） | 不適用 | 無 | 無 | 安全 |
| `kata-deploy` | **無** | 無 | **CP 節點失去 kata runtime 管理** | **受影響** |
| `rke2-traefik` | **無** | 無 | **CP 節點失去 hostPort 80／443 ingress pod** | **受影響** |
| `velero/node-agent` | **無** | 無 | **CP 節點失去檔案級備份／還原 agent** | **受影響** |
| `alertmanager`、`kube-prometheus-stack-operator`（目前在 CP） | 無 | 無 | 重建後改排 worker（可接受） | 次要 |

**決策理由**：
1. 任務規則明定「若會影響，只寫評估不施加」。實測存在 3 個無 toleration 且目前部署於 control-plane 節點的 DaemonSet，施加後其重建覆蓋會缺失，屬實質影響。
2. 影響可透過前置修補消除（補 toleration 後再施加），但在未修補前不應施加；本次不動叢集，保留現況（taint 空）與可回退性。

## 五、建議後續（要施加 taint 的前置條件；本次皆未執行）

1. **補 toleration**（建議先以 HelmChartConfig／chart values 修改；下列 patch 為示意，未執行）：
   ```bash
   # velero node-agent
   kubectl -n velero patch ds node-agent --type=json -p '[{"op":"add","path":"/spec/template/spec/tolerations","value":[{"key":"node-role.kubernetes.io/control-plane","operator":"Exists","effect":"NoSchedule"}]}]'
   # kata-deploy
   kubectl -n kube-system patch ds kata-deploy --type=json -p '[{"op":"add","path":"/spec/template/spec/tolerations","value":[{"key":"node-role.kubernetes.io/control-plane","operator":"Exists","effect":"NoSchedule"}]}]'
   # rke2-traefik：Helm 管理（chart rke2-traefik-42.4.203），建議以 HelmChartConfig 設 .Values.tolerations；
   # 直接 patch DS 可能被 helm-controller 還原，需先驗證 chart 是否支援 .Values.tolerations。
   ```
   另可視需要為 `alertmanager`、`kube-prometheus-stack-operator` 補 toleration（或接受其重啟後排 worker）。
2. **修補後複驗**（應無 NO-TOLERATION 項目，且 3 個 DS 在 CP 節點仍有 Running pod）：
   ```bash
   kubectl get ds -A -o json | jq -r '.items[] | [.metadata.namespace,.metadata.name,((.spec.template.spec.tolerations//[])|tostring)] | @tsv'
   kubectl -n kube-system rollout status ds/rke2-traefik
   kubectl -n kube-system rollout status ds/kata-deploy
   kubectl -n velero rollout status ds/node-agent
   ```
3. **施加 taint**（二選一；建議先 A 驗證，再 B 持久化對齊 §7）：
   - A. 立即、可逆：`kubectl taint nodes ip-172-31-8-178 node-role.kubernetes.io/control-plane=true:NoSchedule`
     回退：`kubectl taint nodes ip-172-31-8-178 node-role.kubernetes.io/control-plane=true:NoSchedule-`
   - B. 持久（對齊定案 §7）：SSM 於 control 節點 `/etc/rancher/rke2/config.yaml` 先備份，再追加 `node-taint:` 區塊（`node-role.kubernetes.io/control-plane=true:NoSchedule`），`systemctl restart rke2-server`（CF 已證 static pods 不中斷、kubelet 短暫重啟）。
4. **施加後驗證**：
   - `kubectl get node ip-172-31-8-178 -o jsonpath='{.spec.taints}'` 顯示 taint。
   - 3 個已補 toleration 的 DS 在 CP 節點維持 Running。
   - 建立無 toleration 測試 pod：不排 CP、排 worker；刪除測試 pod 與 namespace。
   - `metrics-server`、`rke2-coredns`、`kyverno`、監控元件維持正常。

## 六、文件同步（BL-043）

- 已更新 `docs/RKE2-FINAL-DECISION.md` §6：於「控制平面節點加 taint（0.26）」條目下新增現況註記（taint 尚未施加；3 個 DS 無 toleration；暫緩；見 `docs/WORKPKG-FV.md`）。
- 已於同文件 §7 EL 修正註第 3 點末尾加註本次評估結論與本檔連結。
- 未修改 `docs/BACKLOG.md`：BL-042 仍為未結案（taint 尚未施加）；BL-043 的 §6 現況已同步，狀態由主流程更新。

## 七、未解決事項／移交

1. **taint 尚未施加**：本包結論為暫不施加；要落地需先補 3 個 DS toleration（§五）再另開施加包或由 owner 拍板。
2. **`rke2-traefik` 正確改法待驗證**：需確認 RKE2 `HelmChartConfig` 的 `.Values.tolerations` 是否被 `rke2-traefik` chart 支援（本次未實測）；直接 patch DS 可能被 helm-controller 還原。
3. **監控元件在 CP 的去留**：`alertmanager`、`kube-prometheus-stack-operator` 目前在 CP 且無 toleration；taint 後重啟會改排 worker（`alertmanager` PVC 在 2c，已有 worker 可接）。是否要保留在 CP 需 owner 決定。
4. **兩套 metrics-server 並存**：standalone `metrics-server` 與 RKE2 `rke2-metrics-server` 並存為既有問題（WORKPKG-CF §發現 #4）；本包僅記錄現況（standalone 現行 spec `nodeSelector=null`、跑在 worker；RKE2 版在 worker），未處理。
5. **環境變動觀察**：評估期間新增 worker `ip-172-31-6-23`（us-west-2c，加入 <4 分鐘），且 CP 上多個 pod 有近期重啟；屬其他工作包動作，本包未介入，僅記錄於證據時點。
6. **重跑盤點**：若後續執行 §五，需重新執行 `kubectl get ds -A -o json | jq` 確認無新增無 toleration 的 DS（含新加入節點可能帶入的 DS）。

## 驗收對照

- [x] `docs/WORKPKG-FV.md`（本檔）
- [x] 完成 DaemonSet tolerations、metrics-server、kyverno（含 coredns／system-upgrade-controller／static pod）影響評估
- [x] 依規則決策：有影響 → 只寫評估、不施加 taint；叢集未變更（taint 仍為空）
- [x] BL-043：`docs/RKE2-FINAL-DECISION.md` §6 已同步現況（§7 加註連結）
- [x] 未刪除／搬移檔案；未寫入金鑰；同一步驟零失敗
