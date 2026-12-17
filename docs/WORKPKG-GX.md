# WORKPKG-GX：control-plane taint 落地（補 3 個 DS toleration → 施加 taint → 驗証通過）

> 日期：2026-12-16（UTC+8；執行約 16:00–16:21 CST／08:00–08:21Z）
> 依據：`docs/WORKPKG-FV.md`（評估：9 DS 中 3 個無 toleration）、`docs/RKE2-FINAL-DECISION.md` §6／§7
> 叢集：RKE2 `v1.37.3+rke2r1`，`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
> 限制遵守：未刪除／搬移任何檔案；未寫入金鑰；同一步驟零失敗（未達 3 次停手門檻）。

## 一、結論

**control-plane taint 已落地並驗証通過；無需回滾。**

1. 3 個無 toleration 的 DaemonSet 已補上 `node-role.kubernetes.io/control-plane Exists:NoSchedule`：
   - `kube-system/kata-deploy`：`kubectl patch ds`（GitOps 無 ArgoCD Application 會還原，見 §二.1）。
   - `velero/node-agent`：`kubectl patch ds`（同上）。
   - `kube-system/rke2-traefik`：**HelmChartConfig**（`helm.cattle.io/v1`，`spec.valuesContent` 設 `.Values.tolerations`）→ rke2 helm-controller 自動 re-render DS，**實測 chart 支援此 value**（FV §七.2 的疑問已解決）。
2. taint 已施加：`kubectl taint node ip-172-31-8-178 node-role.kubernetes.io/control-plane:NoSchedule`（key 無 value；toleration 用 `operator: Exists` 匹配）。
3. 驗証全過：5 節點 Ready、taint 在、8 個 DS pod 在 CP 節點 Running、3 個 DS 刪除後重建**都排回 control**、無 toleration 測試 pod 排 worker、NodePort 5 節點 × 4 埠全 200、網域端點 200/302 如設計。
4. GitOps manifests 已同步（`hwyuan-gitops/platform/kata-deploy`、`platform/velero` 加同款 toleration），避免未来重新匯入時遺失。

## 二、執行步驟與證據

### 2.1 前置確認

- 節點：5 個（1 control `ip-172-31-8-178` ＋ 4 worker，含新 worker `ip-172-31-6-23`）；施加前所有節點 `spec.taints` 為空。
- ArgoCD 已安裝但 **0 個 Application**（仅 AppProject `default`／`tenants`）→ `hwyuan-gitops` 目錄未处于自動同步狀態，直接 `kubectl patch` 不會被 GitOps 還原（仍同步改了 manifests 保持一致，見 §四）。
- DS 盤點重跑（FV §七.6 要求）：仍為 9 個 DS，無新增無 toleration 者；缺 toleration 的仍是 FV 所列 3 個。

### 2.2 補 toleration（16:0x CST）

```bash
TOL='[{"key":"node-role.kubernetes.io/control-plane","operator":"Exists","effect":"NoSchedule"}]'
kubectl -n kube-system patch ds kata-deploy --type=json -p '[{"op":"add","path":"/spec/template/spec/tolerations","value":'"$TOL"'}]'
kubectl -n velero      patch ds node-agent  --type=json -p '[{"op":"add","path":"/spec/template/spec/tolerations","value":'"$TOL"'}]'
```

rke2-traefik 用 HelmChartConfig（新資源，未刪除任何東西）：

```yaml
apiVersion: helm.cattle.io/v1
kind: HelmChartConfig
metadata:
  name: rke2-traefik
  namespace: kube-system
spec:
  valuesContent: |-
    tolerations:
      - key: node-role.kubernetes.io/control-plane
        operator: Exists
        effect: NoSchedule
```

結果（16:1x CST）：

```text
$ kubectl -n kube-system get ds rke2-traefik -o jsonpath='{.spec.template.spec.tolerations}'
[{"effect":"NoSchedule","key":"node-role.kubernetes.io/control-plane","operator":"Exists"}]

$ kubectl -n kube-system rollout status ds/kata-deploy   → successfully rolled out
$ kubectl -n velero      rollout status ds/node-agent    → successfully rolled out
$ kubectl -n kube-system rollout status ds/rke2-traefik  → successfully rolled out
```

複驗（`kubectl get ds -A`）：`kata-deploy`、`rke2-traefik`、`node-agent` 的 DS spec 皆含 control-plane toleration；其餘 6 個原本就有全容忍或 `NoSchedule Exists` 容忍。

### 2.3 施加 taint（16:1x CST）

```bash
$ kubectl taint node ip-172-31-8-178 node-role.kubernetes.io/control-plane:NoSchedule
node/ip-172-31-8-178 tainted
$ kubectl get node ip-172-31-8-178 -o jsonpath='{.spec.taints}'
[{"effect":"NoSchedule","key":"node-role.kubernetes.io/control-plane"}]
```

回滾指令（未使用）：`kubectl taint nodes ip-172-31-8-178 node-role.kubernetes.io/control-plane:NoSchedule-`

### 2.4 toleration 生效驗証：刪 pod 看它排回 control（16:1x CST）

刪除 CP 上 3 個 DS pod 强制重建：

| DS | 刪除的 pod | 重建後落點 |
|---|---|---|
| `kata-deploy` | `kata-deploy-b8wsn` | `kata-deploy-8z296` → **ip-172-31-8-178**（control）Running |
| `rke2-traefik` | `rke2-traefik-26hz2` | `rke2-traefik-lnvsz` → **ip-172-31-8-178**（control）Running |
| `velero/node-agent` | `node-agent-wzpnl` | `node-agent-x2z9k` → **ip-172-31-8-178**（control）Running |

反向測試：建無 toleration 測試 pod（ns `taint-test-gx`，測完已刪）→ 排到 worker `ip-172-31-6-23`，**未排 CP** → taint 對無 toleration 工作負載確實生效。

### 2.5 施加後總驗証（16:15–16:21 CST）

1. **5 節點全 Ready**：

```text
ip-172-31-0-41     Ready   <none>              12h   v1.37.3+rke2r1
ip-172-31-30-184   Ready   <none>              12h   v1.37.3+rke2r1
ip-172-31-38-199   Ready   <none>              12h   v1.37.3+rke2r1
ip-172-31-6-23     Ready   <none>              27m   v1.37.3+rke2r1
ip-172-31-8-178    Ready   control-plane,etcd  12h   v1.37.3+rke2r1  taint=control-plane:NoSchedule
```

2. **DS 覆蓋**：所有 Linux DS 在 5 節點（含 control）皆 `5/5`（`ebs-csi-node`、`efs-csi-node`、`kata-deploy`、`rke2-canal`、`rke2-traefik`、node-exporter、`node-agent`）；CP 節點上共 17 個 pod（6 static＋8 DS／Deployment＋alertmanager＋operator 等）全部 Running。
3. **NodePort（丛集內 busybox/curl pod 實測，5 節點 × 4 埠 = 20 組全 HTTP 200）**：
   - `:30080`（demo/nginx）、`:30081`（demo/whoami）、`:30082`（site-demo/hwyuan-site）、`:30090`（hwyuan-portal/frontend），對 `172.31.8.178`、`172.31.0.41`、`172.31.30.184`、`172.31.38.199`、`172.31.6.23` 全部 200。
   - 註：從本機公網直連 NodePort 不通（SG 限制，非叢集問題）；故改叢集內實測。
4. **traefik hostPort**：`http(s)://172.31.8.178/`（CP）回 **404**（traefik 在監聽、無匹配路由時的标准回應；worker 节点 :80 同样 404，行为一致）→ CP 節點 ingress 覆蓋正常。
5. **網域端點**：`https://console.hwyuan.uk/` **200**、`https://admin.hwyuan.uk/` **302**（導向 Cognito，如設計）、`https://whoami.apps.hwyuan.uk/` **200**；丛集內 DNS 解析 `whoami.apps.hwyuan.uk` 正常（→ NLB IP）。
6. **核心元件**：`rke2-coredns` ×2 Running、standalone `metrics-server` Running、`rke2-metrics-server` Running；static pods（etcd／apiserver／scheduler／controller-manager／kube-proxy）不受 taint 影響（owner=Node）。

## 三、變更清單（全部可回滾）

| # | 變更 | 回滾方式 |
|---|---|---|
| 1 | `ds/kata-deploy`（kube-system）加 control-plane toleration | `kubectl -n kube-system patch ds kata-deploy --type=json -p '[{"op":"remove","path":"/spec/template/spec/tolerations"}]'` |
| 2 | `ds/node-agent`（velero）加同款 toleration | 同上（ns velero） |
| 3 | 新資源 `HelmChartConfig/rke2-traefik`（kube-system） | `kubectl -n kube-system delete helmchartconfig rke2-traefik` |
| 4 | 節點 taint `node-role.kubernetes.io/control-plane:NoSchedule`（ip-172-31-8-178） | `kubectl taint nodes ip-172-31-8-178 node-role.kubernetes.io/control-plane:NoSchedule-` |
| 5 | GitOps manifests 同步（見 §四） | 移除新增的 `tolerations` 區塊即可還原（該目錄非 git repo，無法用 git 還原） |

## 四、GitOps 同步（hwyuan-gitops）

- `platform/kata-deploy/manifests/kata-deploy.yaml`：DS `spec.template.spec` 加 `tolerations`（control-plane Exists:NoSchedule，附 WORKPKG-GX 註解）。
- `platform/velero/manifests.yaml`：`node-agent` DS 同上。
- rke2-traefik 的 toleration 以丛集內 `HelmChartConfig` 承載（非 gitops 路徑）；若未来把 HelmChartConfig 纳入 GitOps，建议新增 `platform/rke2-traefik/helmchartconfig.yaml`（本包未新增，避免动到未验证的 sync 路径）。
- 目前 ArgoCD 無 Application，這些改動不影響現行丛集；同步目的是保持 declarative 來源與 live 狀態一致。

## 五、未解決事項／移交

1. **taint 持久化（FV §五.3 选项 B）未做**：本次用 `kubectl taint`（选项 A，节点重开机后若 RKE2 config 未写 `node-taint` 会丢失）。要对齐 §7 定案，需 SSM 到 control 节点改 `/etc/rancher/rke2/config.yaml` 加 `node-taint:` 并重启 `rke2-server`（CF 已证 static pods 不中断）——属另包／owner 动作。
2. **`alertmanager`、`kube-prometheus-stack-operator`** 仍在 CP 且无 toleration（FV §七.3）：taint 后若重建会改排 worker（PVC 在 2c，已有 worker 可接）。是否补 toleration 留 CP 由 owner 决定；本次未动。
3. **两版 metrics-server 并存**、**`traefik` ns 的 LoadBalancer `<pending>`**：既有问题，本包未处理（与 taint 无关）。
4. **公網 NodePort 直連不通**：本機測 `44.247.27.229:3008x` 全部 timeout（SG 未开放）；验証改用丛集内实测。若需公网验收路径，需调整 SG 或经 ALB／NLB（现有网域端点已覆盖）。
5. **BL-042 结案的文档同步**：`docs/RKE2-FINAL-DECISION.md` §6／`docs/BACKLOG.md` 未由本包修改（范围外）；建议主流程将 BL-042 标记为已完成并链接本档。

## 驗收對照

- [x] 3 個 DS 補 toleration（kata-deploy／rke2-traefik〔HelmChartConfig〕／velero node-agent）
- [x] toleration 生效验証：删 pod 重建排回 control；无 toleration pod 不排 CP
- [x] taint 施加：`ip-172-31-8-178` `node-role.kubernetes.io/control-plane:NoSchedule`
- [x] 5 節點 Ready；所有 DS 在 CP 仍有 pod（5/5）；NodePort 20/20 全 200；網域 200/302
- [x] 未触发回滚；未删除／搬移档案；未写金钥；零步骤失败