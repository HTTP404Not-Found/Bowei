# WORKPKG-QA5：VPA 研究（版本需求／InPlaceOrRecreate／Kata／ArgoCD 相容性）
查詢日期：2026-12-18（以 kubernetes/autoscaler master 文件為準）

## 1. 版本需求與 updateMode
- 現行預設版本：VPA 1.8.1；支援 VPA 1.6–1.8 对应 K8s 1.34–1.38（1.8.x↔1.36–1.38、1.7.x↔1.35–1.37、1.6.x↔1.34–1.36）。
  來源：https://github.com/kubernetes/autoscaler/blob/master/vertical-pod-autoscaler/docs/installation.md（Compatibility 表）
- **Off**：只產生建議（status.recommendation），不自動套用。**Initial**：只在 Pod 建立時由 admission controller 套用建議。**Recreate**：建議偏離時 eviction＋重建 Pod 帶新 resources。
  來源：https://github.com/kubernetes/autoscaler/blob/master/vertical-pod-autoscaler/docs/components.md
- **InPlaceOrRecreate**：先嘗試 in-place resize（不重建），失敗（infeasible/deferred 逾 5 分/QoS 改變）才 fallback 到 recreate。
  - 需求：**K8s 1.33+ 且 `InPlacePodVerticalScaling` feature gate 開啟**（1.33 起 beta 默认開）；VPA 1.4.0 需 `InPlaceOrRecreate` gate、1.5.0 起預設開、1.7.0 已移除該 gate；功能狀態 1.4 alpha／1.5 beta／1.6 GA。
  - 來源：https://github.com/kubernetes/autoscaler/blob/master/vertical-pod-autoscaler/docs/features.md（In-Place Updates 節）
  - K8s 官方：https://kubernetes.io/blog/2025/05/16/kubernetes-v1-33-in-place-pod-resize-beta/
- 另有更新的 `InPlace` 模式（不 eviction、纯 in-place）與 `CPUStartupBoost`、`initialDelaySeconds`（1.9.0 alpha）等，見同一 features.md。

## 2. 元件與資源需求
- 三元件：**recommender**（依用量算建議、寫入 VPA status；歷史預設存 VerticalPodAutoscalerCheckpoint，可改用 Prometheus）、**updater**（判斷哪些 Pod 要更新，eviction 或 in-place update）、**admission-controller**（MutatingWebhook，在新 Pod 建立時套用建議 requests）。
  來源：https://github.com/kubernetes/autoscaler/blob/master/vertical-pod-autoscaler/docs/components.md
- **必須部署 metrics-server**（安裝前提，recommender 靠 Metrics API 取即時用量）；Prometheus 僅為可選的 history provider（`--storage=prometheus`）。
  來源：installation.md（Prerequisites）、faq.md（Prometheus 節）
- 部署方式：官方腳本 `./hack/vpa-up.sh`（manifest 進 kube-system），亦有官方 Helm chart `charts/vertical-pod-autoscaler`。
  來源：installation.md；https://github.com/kubernetes/autoscaler/tree/master/vertical-pod-autoscaler/charts

## 3. Kata Containers ＋ in-place resize
- Kata 維護者（lifupan）明言：先前靠 VM memory hot-unplug，**hot-unplug 成功率低**；需要 sandbox（pod）層級 resize 政策，否則 memory 縮小常需重開 VM。
  來源：https://github.com/kata-containers/kata-containers/issues/12404（closed，2025 討論）
- Kata peer-pods 的 OCP e2e「Pod InPlace Resize」測試失敗（自訂資源型別 `kata.peerpods.io/vm` 与 cpu/memory 不相容），尚未解。
  來源：https://github.com/kata-containers/kata-containers/issues/12866（open）
- 結論：in-place resize 的實際行為由 container runtime 負責（features.md 亦註明「無法保證零中斷，runtime 負責實際 resize」）→ **Kata 沙箱熱插拔支援不保證，上線前必須實測**（先 Recreate 模式過渡最穩）。【不確定：qemu/CLH/Dragonball 各自對 container-level cpu/memory resize 的支援細節，未逐項查】

## 4. VPA ＋ ArgoCD / GitOps
- 機制衝突：VPA updater 會 patch Deployment 的 `spec.template.spec.containers[].resources`；若 ArgoCD 對該 Application 開 `selfHeal`，會把改动 roll back 回 Git 值，造成 VPA↔ArgoCD 反覆對打。
  （此為機制推論；ArgoCD/VPA 雙方官方文件皆無 VPA 專屬指引 →【不確定：官方建議】）
- 官方可行做法（ArgoCD Diff Customization 文件）：用 `ignoreDifferences` 忽略 `/spec/template/spec/containers/N/resources`，或 `managedFieldsManagers` 忽略特定 manager（如 vpa-updater）的欄位，避免 drift 誤判與 selfHeal 回滾。
  來源：https://argo-cd.readthedocs.io/en/stable/user-guide/diffing/
- 社群常見做法（線索，非官方）：(a) VPA 用 Off 模式只產建議、由人回寫 Git；(b) 只對被 VPA 管理的 Deployment 關 selfHeal 或 exclude resources 欄位。
  來源（線索）：https://oneuptime.com/blog/post/2026-02-26-argocd-resource-right-sizing-policies/view

## 5. VPA ＋ HPA 通用注意點
- 官方 known-limitations：**VPA 與 HPA 不可作用於同一資源指標（同用 CPU 或同用 memory）**；可 VPA 管 memory＋HPA 管 CPU，或 HPA 用 custom/external metrics。
  來源：https://github.com/kubernetes/autoscaler/blob/master/vertical-pod-autoscaler/docs/known-limitations.md
- 另注意：VPA 不支援有 pod-level `resources`  stanza 的工作負載（README IMPORTANT 警告）；Recommendation 可能超出節點資源導致 Pod pending。

## 未解決／不確定
- Kata 各 runtime（qemu/CLH/Dragonball）對 container-level in-place resize 的逐一支援狀態：未逐項查，【不確定】。
- VPA＋ArgoCD 無官方白皮書級建議，上述第 4 點以 ArgoCD 官方 ignoreDifferences 機制＋社群實務拼湊。
