# STATUS-PHASE2 — Phase 2 GitOps manifests 狀態（2026-12-16）

本檔記錄 Phase 2 相關 platform/ manifests 的交付狀態。
驗証方式：`yq` 全檔可解析；`kubectl kustomize <dir>` 渲染成功（PATH=$HOME/.local/bin）。

## 2.1 Velero — 骨架完成
- DoD：使用 IRSA；每日排程；還原單一租戶 namespace 成功
- 交付：`platform/velero/`
  - `kustomization.yaml`、`namespace.yaml`（Namespace＋IRSA placeholder ServiceAccount）
  - `schedule.yaml`：每日 03:00 UTC Schedule（velero.io/v1）
  - `restore-example.yaml`：租戶 namespace 還原範例（**未納入 resources**，演練時啟用）
  - `values.yaml`：Helm chart values 骨架（S3 bucket、region 為 placeholder）
- 狀態：🟡 骨架完成。IRSA role ARN、S3 bucket 名、實際 cluster 演练未完成（需環境）。
- 驗証：yq OK；`kubectl kustomize velero` → 3 resources（Namespace、ServiceAccount、Schedule）→ **DW 2026-12-16 回填：其後已補 `manifests.yaml`，kustomize build 現為 25 個資源**（另含 restore-example.yaml、schedule.yaml 等檔案在目錄中）

## 2.1a 租戶自助備份 — 未開始
- 不在本次範圍（另一子代理/後續任務）。骨架中已預留 `hwyuan.uk/backup: "true"` labelSelector。

## 2.1b AWS Backup 跨帳號跨 Region — 未開始
- 不在本次範圍。

## 2.2 system-upgrade-controller — 骨架完成
- DoD：`rancher/rke2-upgrade` 的 server plan（一次一台）與 agent plan；版本鎖在 GitOps repo；CI 檢查只能逐 minor 往上升、不得降版；AMI 同步更新
- 交付：`platform/system-upgrade-controller/`
  - `plan-server.yaml`：concurrency: 1（一次一台）、cordon/drain、`rancher/rke2-upgrade`
  - `plan-agent.yaml`：agent plan（concurrency: 1【推定】）
  - `versions-configmap.yaml`：版本鎖 ConfigMap（RKE2_VERSION）
  - `values.yaml`：SUC Helm chart values 骨架
- 狀態：🟡 骨架完成。**CI 逐 minor 檢查與 AMI 同步更新未實作**（屬 CI pipeline，不在本 repo 範圍）。版本號 v1.30.5+rke2r1 原為【推定】範例值 → **已回填（WORKPKG-FL 驗證，2026-12-16）**：Lab 叢集實測運行 **v1.37.3+rke2r1**（`kubectl get nodes`，4 節點一致），`versions-configmap.yaml` 之 `RKE2_VERSION` 與 plan-server／plan-agent 版本鎖均為 `v1.37.3+rke2r1`；`kubectl kustomize` build OK（14 個資源），集群端 `rke2-version-lock` ConfigMap 已套用同一版本。（原 DW 回填註記「留待整合包／實作包更新」由本行取代；詳見 `docs/WORKPKG-FL.md`。）
- 未決：server→agent 升級順序控制（建議 Argo CD Sync Wave 或 CI gate）；nodeSelector 標籤需依實際 cluster 調整；Plan 的 prepare script 為【推定】。
- 驗証：yq OK；`kubectl kustomize system-upgrade-controller` → 4 resources（Namespace、ConfigMap、2 Plans）→ **DW 2026-12-16 回填：其後已補 `manifests.yaml`，kustomize build 現為 14 個資源**

## 2.4 自訂網域綁定 — 資料層骨架完成
- DoD：TXT 驗證所有權 → CNAME → 憑證（ACM＋NLB SNI，或經核可的 Let's Encrypt）→ 路由生效；憑證數量配額已確認
- 交付：`platform/external-dns/`
  - `kustomization.yaml`、`namespace.yaml`（Namespace＋IRSA placeholder ServiceAccount）
  - `values.yaml`：external-dns Helm values 骨架（provider aws、txtOwnerId、domainFilters placeholder）
- 狀態：🟡 骨架完成。實際網域 allowlist、ACM/NLB SNI 設定、憑證配額確認需環境與決策。

## 2.5 租戶用量儀表板 — 資料層骨架完成
- DoD：入口網站顯示各應用 CPU、記憶體、流量與費用
- 交付：`platform/usage-dashboard/`
  - `kustomization.yaml`、`namespace.yaml`、`queries-configmap.yaml`（CPU/記憶體/流量 PromQL 樣板；費用為 placeholder）
- 狀態：🟡 骨架完成。**前端顯示屬於 portal（入口網站）範疇**，本目錄僅提供資料層查詢樣板。費用資料來源不確定（Cost Explorer／分攤模型待定），已在 ConfigMap 中標註 placeholder。流量指標名為【推定】，需依實際 Traefik/loki 匯出調整。

## 2.3 / 2.6 / 2.7 — 未開始（不在本次子任務範圍）

> **DW 範圍註記（2026-12-16）**：本節「未開始」僅指 **gitops repo 內之 manifest 交付**；backend 端 2.3（abuse）、2.6（domains）、2.7（usage）之服務實作與測試**已完成**（`app/services/abuse.py`、`domains.py`、`usage.py`＋測試，見 `docs/phase2-coverage.md`，測試基線 267 passed）。引用本節時請加範圍限定，避免與 phase2-coverage「部分完成」誤讀為矛盾。

## 驗證記錄（實際輸出摘要）
```
yq：17/17 檔 OK（velero 5、system-upgrade-controller 6、external-dns 3、usage-dashboard 3）
kubectl kustomize：
  velero                     → BUILD OK (3 resources)   # DW 2026-12-16 回填：其後 kustomize build 為 25 個資源（已補 manifests.yaml）
  system-upgrade-controller  → BUILD OK (4 resources)   # DW 2026-12-16 回填：其後 kustomize build 為 14 個資源（已補 manifests.yaml）
  external-dns               → BUILD OK (2 resources)
  usage-dashboard            → BUILD OK (2 resources)
```

## 注意事项
- 未碰 `policies/`（另一子代理负责）。
- 未执行 git commit/push（需使用者确认）。
- IRSA role ARN、S3 bucket、網域名稱、RKE2 版本號等均為 placeholder/【推定】，上線前需填入實際值。
