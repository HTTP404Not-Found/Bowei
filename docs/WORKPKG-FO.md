# WORKPKG-FO — BL-017：修 repo 不一致（traefik values/manifests、test-app runAsNonRoot、grpc-example）

> 執行：2026-12-16（CST）。
> 範圍：`hwyuan-gitops/platform/traefik/`、`hwyuan-gitops/platform/test-app/` ＋ 本檔（新檔）。
> 限制遵守：**未刪除或搬移任何檔案；未寫入任何金鑰；同一步驟失敗 3 次即停手**（本次無失敗重試）。
> 備註：`hwyuan-gitops/` 目錄非 git repository，變更以檔案就位；未 commit／push。

## 一、結論

**BL-017 三項 repo 缺陷已全數修復，`kustomize build` 兩目錄皆通過，且 helm 重渲染結果與 `manifests.yaml` 位元一致。**

1. **traefik `values.yaml` vs `manifests.yaml` 落差（根因：values 鍵位置錯誤＋chart 預設值未覆寫）**
   - 真因一：chart `traefik/traefik` 43.3.0 的 placement 鍵在**頂層**（`nodeSelector`／`tolerations`／`affinity`），原 values 寫在 `deployment.nodeSelector`／`deployment.tolerations` 底下，被 chart 默默忽略 → 原 renders 完全沒有 nodeSelector／tolerations。BN 觀察到的落差即源於此，並非 helm template 不同步。
   - 真因二：`ingressClass.isDefaultClass` chart 預設 **true**，原 values 只寫註解「不設 default」而未設值 → renders 的 IngressClass 帶 `is-default-class: "true"`，與註解矛盾。
   - 修法：values 改為 chart 有效鍵——移除從未生效且與 1.5 DoD（工作節點）相反之 control-plane nodeSelector／toleration，改以頂層 `affinity.nodeAffinity` 必要條件 `node-role.kubernetes.io/control-plane DoesNotExist`（涵蓋全部 worker，含未打 pool 標籤的節點）；`ingressClass.isDefaultClass: false` 明確覆寫。以 chart 43.3.0 重新 `helm template` 產生 `manifests.yaml`，diff 僅 3 處（service ETP、Deployment affinity、IngressClass annotation）。
   - 同時把 WORKPKG-DN 已於 live 驗證的 `service.spec.externalTrafficPolicy: Local` 納入 values／renders（避免 `apply -k` 退回 Cluster 造成客戶端 IP 流失；BL-013 連動之 repo 端持久化）。
2. **test-app `runAsNonRoot` bug**：`traefik/whoami:v1.10.2` 以 root（UID 0）執行且無非 root 變體；`deployment.yaml` 原 `runAsNonRoot: true` 導致 `CreateContainerConfigError`（BN 曾以 live patch 移除）。現改為明確 `runAsNonRoot: false` 並加註原因，其餘硬化（readOnlyRootFilesystem、allowPrivilegeEscalation:false、drop ALL、seccomp RuntimeDefault）維持不變，與 live 行為一致。
3. **grpc-example 無效規則**：`IngressRouteTCP` 的 `HostSNI` matcher 要求 router 層 TLS，否則 Traefik 回 `ERR invalid rule: "HostSNI(...), has HostSNI matcher, but no TLS on router"`。已於 `spec` 補 `tls: {}`（Traefik 以預設自簽憑證終止 TLS、後端維持明文），規則合法化；服務主體仍為骨架（whoami 佔位），真 gRPC server 待後續替換。

## 二、證據

### 2.1 檔案變更

| 檔案 | 變更 |
|---|---|
| `hwyuan-gitops/platform/traefik/values.yaml` | 重寫為有效 chart 鍵：`deployment.replicas: 2`；頂層 `affinity.nodeAffinity`（control-plane `DoesNotExist`）；`service.spec.externalTrafficPolicy: Local`；`ingressClass.isDefaultClass: false`（原 `deployment.nodeSelector/tolerations` 移除；原註解錯字「抢占」改「搶占」） |
| `hwyuan-gitops/platform/traefik/manifests.yaml` | 以 `helm template traefik traefik/traefik --version 43.3.0 --namespace traefik -f values.yaml` 重渲染；輸出 8 kinds 不變，僅 3 處 diff：`spec.externalTrafficPolicy: Local`（L176）、Deployment `spec.template.spec.affinity`（L229）、IngressClass annotation `is-default-class: "false"`（L336） |
| `hwyuan-gitops/platform/test-app/deployment.yaml` | L40–44 `securityContext.runAsNonRoot: true` → `false`，加 3 行原因註解；其餘不動 |
| `hwyuan-gitops/platform/test-app/ingressroute.yaml` | L27–34 `IngressRouteTCP/grpc-example` 的 `spec` 新增 `tls: {}` 與原因註解；原 `HostSNI`／service 不動 |
| `docs/WORKPKG-FO.md` | 本檔（新增） |

### 2.2 驗證輸出

```console
# 1) values 與 manifests 完全一致（helm v4.3.3 + chart 43.3.0）
$ helm template traefik traefik/traefik --version 43.3.0 --namespace traefik \
    -f platform/traefik/values.yaml | diff -q platform/traefik/manifests.yaml -
render-identical（exit 0，無 diff）

# 2) kustomize build（kubectl v1.37.4 / kustomize v5.8.1）
$ kubectl kustomize platform/traefik/   → exit 0、12 kinds
$ kubectl kustomize platform/test-app/  → exit 0、5 kinds
$ yq eval 'select(di)' platform/traefik/*.yaml platform/test-app/*.yaml → 全數解析 OK

# 3) 對 live cluster（KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml）server-side dry-run，
#    僅驗證 schema/admission、未變更任何叢集資源
$ kubectl apply --dry-run=server -f <kustomize platform/test-app 輸出>   → exit 0
  deployment.apps/whoami configured (server dry run)
  ingressroutetcp.traefik.io/grpc-example configured (server dry run)
$ kubectl apply --dry-run=server -f <kustomize platform/traefik 輸出>  → exit 0
  service/traefik configured、deployment.apps/traefik configured、
  ingressclass.networking.k8s.io/traefik configured（其餘 unchanged）
```

- `IngressRouteTCP` CRD 已核對：`spec.tls` 為合法物件欄位（`kubectl get crd ingressroutetcps.traefik.io` 之 openAPIV3Schema），`tls: {}` 通過 server dry-run。
- kustomize build 前後 kinds 數與 WORKPKG-E 基準一致（traefik manifests 8 kinds＋WORKPKG-DL namespace 1＋WORKPKG-DN redirect 3＝12；test-app 5）。
- 本包模型呼叫次數 ≤25；未刪檔、未搬檔、未寫入任何金鑰。

## 三、未解決事項

1. **live cluster 尚未套用新 repo 內容**：本包依範圍僅改 repo，驗證以 server-side dry-run 完成。要生效需 `kubectl apply -k platform/traefik/`、`kubectl apply -k platform/test-app/`（或 Argo CD sync）。套用預期效果：traefik Deployment 加 worker nodeAffinity 觸發 rolling update；IngressClass default annotation 由 `"true"` 變 `"false"`；grpc-example 規則由無效轉合法（Traefik 不再報 invalid rule）；test-app 與 live 已 patch 狀態等價。套用前須確認沒有其他工作包正在動同一批資源。
2. **BL-013 尚未完全結案**：`externalTrafficPolicy: Local` 已入 values/manifests，但 NLB TG 的 `preserve_client_ip.enabled=true` 屬 cloud 端、不在 repo（Lab 重設後遺失需重建）；且 podAntiAffinity／DaemonSet 未處理（BL-014／BN 未解項 6），ETP=Local 下無 pod 節點會 unhealthy（容量 2/3，兩 pod 需分布不同節點）。
3. **grpc-example 僅「規則合法化」**：後端仍為 whoami:80 佔位（非 gRPC），`tls: {}` 使用 Traefik 預設自簽憑證；1.7 DoD「gRPC 經 h2 可呼叫」仍待真 gRPC server 上線後以 grpcurl 實測；若未來採 NLB TLS 終止或 cert-manager，需一併調整 router TLS 設定。
4. **test-app 仍以 root 執行**：`runAsNonRoot: false` 為 `traefik/whoami:v1.10.2` 映像限制（要綁 :80）。若資安政策要求非 root，需更換映像（自建 non-root whoami 或改監聽高位埠＋Service targetPort）並補 `runAsNonRoot: true`／`runAsUser`。
5. **BACKLOG／STATUS 文件未更新**：`docs/BACKLOG.md` BL-017 仍為「程式碼缺陷／另立修復包」；本包範圍不含該檔，待文件治理包標記已修並引用本檔。
