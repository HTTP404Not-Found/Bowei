# QA4 定位（唯讀）：VPA 可行性探查

日期：2026-12-18｜KUBECONFIG=hwyuan/lab/kubeconfig.yaml｜只讀探查

## 事實

1. **版本**：server `v1.37.3+rke2r1`（client v1.37.4）；6 nodes 全部 kubelet `v1.37.3+rke2r1`，Ubuntu 24.04.5。In-place pod resize API（`InPlaceOrRecreate`）自 1.33 GA → API 層面支援。
2. **VPA 現況**：`kubectl get crd | grep -i vertical` → 無（exit 1）；無 vpa/recommender/updater deployment；無 `vpa` namespace → **VPA 完全未安裝**。
3. **metrics-server**：存在且可用 — `kube-system/metrics-server` 1/1（2d4h）＋`rke2-metrics-server`；`kubectl top nodes` 有輸出（如 ip-172-31-8-178 CPU 46%/Mem 74%）。VPA recommender 的用量來源無缺口。
4. **ArgoCD selfHeal**：`spec.syncPolicy = {automated: {prune: true, selfHeal: true}}`（app `c8818350d02170d02680--my-stack-web`）→ **VPA 改 Deployment requests 會被 selfHeal 回滾**；要用 VPA 須排除該資源或改 Off。
5. **chart resources**：`hwyuan-gitops/charts/generic-app/templates/deployment.yaml`（38 行）本身無 resources 塊，經 `_helpers.tpl:56` `generic-app.resources` 渲染（include 於 `_helpers.tpl:310`），自動注入 ephemeral-storage 1Gi/4Gi；chart 預設 values.yaml:58-64 cpu 250m/1、mem 256Mi/512Mi。ArgoCD app `spec.source.helm.parameters` 覆蓋 `resources.limits.cpu=500m`。
6. **tenant 實際 values**：deploy `c8818350d02170d02680--my-stack-web` resources = requests cpu 250m/mem 256Mi/eph 1Gi，limits cpu 500m/mem 512Mi/eph 4Gi → **與 chart＋app parameters 完全一致**（無 drift）。
7. **RuntimeClass `kata`**：handler `kata-qemu-runtime-rs`，kata 4.4.0，overhead `podFixed: cpu 100m/memory 320Mi`，scheduling nodeSelector 綁 KVM pool。Kata sandbox 對 in-place resize 支援【不確定】（K8s 1.37 API 支援，但 kata shim 是否回應 resize 未實測）；最壞 fallback 為重建（recreate）。

## 結論（初步）

- VPA 本身未安裝；技術上可裝（metrics-server 已在）。
- **主要障礙是 ArgoCD selfHeal=true**：VPA 直接改 Deployment 會被回滾，等於白做；須改 syncPolicy 或接受 Off 模式只做觀察。
- Kata overhead（podFixed 100m/320Mi）會反映在 pod 用量，recommender 看到的數字含沙箱開銷；in-place 對 kata 的可行性【不確定】，需實測。
