# STATUS-PHASE2-OP — 任務 1.44 OpenCost 交付狀態（2026-12-16）

本檔記錄任務 1.44（OpenCost，platform manifest）的交付狀態。
子代理分工：本檔只寫 1.44；`policies/vap` 由另一子代理負責，未碰。
驗證方式：`yq` 全檔可解析；`kubectl kustomize <dir>` 渲染成功（PATH=$HOME/.local/bin）。

## 1.44 OpenCost — 骨架完成
- DoD（tasks.md 233–236 行）：依 namespace 回傳 CPU、記憶體、GPU、PV、網路成本；與 AWS 帳單抽樣比對誤差可接受
- 交付：`platform/opencost/`
  - `kustomization.yaml`、`namespace.yaml`（Namespace＋IRSA placeholder ServiceAccount）
  - `values.yaml`：OpenCost Helm chart values 骨架
    - chart：opencost（repo：https://opencost.github.io/opencost-helm-chart/；2026-12-16 查證最新 chart 2.5.36／appVersion 1.121.5）
    - key 名稱已對照 chart main 分支 values.yaml 驗證（`serviceAccount.annotations` IRSA、`opencost.prometheus.internal.*`、`opencost.exporter.defaultClusterId`／`apiPort`、`opencost.cloudCost`、`opencost.ui`）
    - 指向 kube-prometheus-stack（monitoring namespace，任務 1.9）；service name／port 為【推定】
    - 不寫靜態金鑰：AWS 帳單資料走 IRSA；`exporter.aws.access_key_id`／`secret_access_key` 保持空白
- 狀態：🟡 骨架完成。IRSA role ARN、Prometheus service 實際名稱、控制節點 nodeSelector/tolerations、GPU/PV/網路成本實測、與 AWS 帳單抽樣比對皆需實際 cluster 環境（未完成）。
- 未決：
  1. IRSA role（hwyuan-opencost）權限範圍【推定】：ce:GetCostAndUsage／GetCostForecast、ec2:Describe*、pricing:GetProducts。
  2. OpenCost 跑在控制節點（architecture.md〈叢集與平台元件〉）→ nodeSelector/tolerations 待補實際標籤。
  3. 與 billing-worker（任務 1.45）對接：cost-model API（apiPort 9003）每小時 Allocation API 對帳；本目錄僅提供資料層。
  4. `cloudCost.refreshRateHours`（chart 預設 6）與 1.45 每小時對帳的匹配待設計確認。
- 驗證：yq OK（3/3 檔）；`kubectl kustomize platform/opencost` → BUILD OK（2 resources：Namespace、ServiceAccount）

## 驗證記錄（實際輸出摘要）
```
yq：platform/opencost 3/3 檔 OK（kustomization.yaml、namespace.yaml、values.yaml）
kubectl kustomize platform/opencost → BUILD OK（2 resources）
```

## 注意事項
- 只寫 `platform/opencost/` 與本檔；未碰其他目錄（policies/vap 由另一子代理負責）。
- 未執行 git commit/push（此目錄目前非 git repo，且需使用者確認）。
- IRSA role ARN、Prometheus service 名稱、cluster id 等均為 placeholder/【推定】，上線前需填入實際值。
