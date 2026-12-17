> ⚠ **≡ ARCHIVE（BZ6 標記，2026-12-17）——本樹已封存，勿再 commit／修改。**
> 真值在 `/home/ubuntu/hwyuan/hwyuan-gitops/`（git remote：GitHub `HTTP404Not-Found/hwyuan-gitops`，private repo；
> Argo CD 以唯讀 deploy key Secret `argocd/repo-hwyuan-gitops-github` 透過 ssh:// 讀取）。
> 集群內 `git://git-source.git-source.svc.cluster.local:9418/` git-daemon repo 亦已凍結為 archive
> （僅繼續服務舊 `ua9-wave.git`，與本 tree 無關）。
> 歷史比對：本 tree 相對真值落後／分歧（see docs/WORKPKG-BZ6.md in 真值 tree）。

# hwyuan-gitops

hwyuan 平台的 Argo CD GitOps 骨架與准入政策（Kyverno／VAP）YAML。
本 repo 是 cluster 期望狀態的單一來源：`bootstrap/` 手動 apply 一次，之後全部由 Argo CD 自行管理。

## 元件清單

| 目錄 | 內容 | 說明 |
|---|---|---|
| `bootstrap/` | `root-app.yaml`、`applicationset-platform.yaml`、`appproject-tenants.yaml` | 唯一手動 apply 的 root app；ApplicationSet 以 git directory generator 自動展開 `platform/*`；AppProject 界定租戶範圍 |
| `platform/argocd/` | Argo CD 安裝佔位 | 目前為 placeholder，values 待補強 placement |
| `platform/traefik/` | Ingress 入口 | Traefik 安裝佔位 |
| `platform/kyverno/`、`platform/kyverno-policies/` | 政策引擎 | Kyverno 安裝與政策下發 |
| `platform/validating-admission-policies/` | VAP 下發 | 對應 `policies/vap/` 的 8 條規則 |
| `platform/external-secrets/` | 密鑰同步 | ESO 安裝佔位 |
| `platform/kube-prometheus-stack/` | 監控 | Prometheus／Grafana stack |
| `platform/loki/` | 日誌 | 日誌聚合 |
| `platform/cluster-autoscaler/` | 節點自動擴容 | autoscaler |
| `platform/descheduler/` | 重新平衡 | descheduler |
| `platform/velero/` | 備份 | Phase 2 新增 |
| `platform/system-upgrade-controller/` | 節點升級 | Phase 2 新增 |
| `platform/external-dns/` | DNS | Phase 2 新增 |
| `platform/usage-dashboard/` | 用量儀表板 | Phase 2 新增 |
| `platform/opencost/` | 成本 | Phase 2 新增 |
| `policies/kyverno/` | Kyverno 政策＋CLI 測試 | 4 條 legacy ClusterPolicy（`kyverno.io/v1`，v1.20 叢集不再執行、僅存查）＋6 條 CEL 政策（4 條 `*-cel.yaml` 遷移版＋tenant-images＋windows-validate）＋`tests/` 11 個測試目錄 |
| `policies/vap/` | ValidatingAdmissionPolicy | 映像來源與 digest、runtimeClassName、節點選擇、host namespaces、hostPort、privileged、Kata annotation、Service 類型，各附 Binding（failurePolicy: Fail、Deny） |

## 目錄結構

```
hwyuan-gitops/
├── bootstrap/            # root app + ApplicationSet + AppProject（手動 apply 這層）
├── platform/             # 15 個平台元件子目錄，各含 kustomization.yaml
│   ├── argocd/  traefik/  kyverno/  kyverno-policies/
│   ├── validating-admission-policies/  external-secrets/
│   ├── kube-prometheus-stack/  loki/  cluster-autoscaler/
│   ├── descheduler/  velero/  system-upgrade-controller/
│   ├── external-dns/  usage-dashboard/  opencost/
├── policies/
│   ├── kyverno/          # 政策 YAML + tests/（kyverno test 案例）
│   └── vap/              # ValidatingAdmissionPolicy + Binding
├── .github/workflows/    # validate.yml CI
├── STATUS.md             # 逐條 DoD 狀態
├── STATUS-PHASE2.md      # Phase 2 平台元件狀態
├── STATUS-PHASE2-OP.md   # Phase 2 營運元件狀態
├── VERIFY.md             # 驗證紀錄
├── KYVERNO-CLI-TESTS.md  # Kyverno CLI 測試結果
└── VAP-FIX.md            # VAP CEL 修正紀錄
```

## 測試方式

1. **YAML 解析（yq）**：全部 `.yaml`／`.yml` 以 `yq eval '.'` 驗證可解析。
2. **Kustomize build**：每個含 `kustomization.yaml` 的目錄跑 `kubectl kustomize <dir>`，全數可 build。
3. **Kyverno CLI 測試**：`cd policies/kyverno && kyverno test tests/<案例>/`。現行口徑為 **CLI v1.20.0**，跑 7 個 CEL／新測試目錄（45 斷言全過，見 `KYVERNO-CLI-TESTS.md`「v1.20 對齊」節）；legacy `kyverno.io/v1` 4 個測試目錄 v1.20 無法載入、**自 v1.20 排除**（如需重跑須用 v1.19.2）。CI workflow 已於 **WORKPKG-LO（2026-12-16）** 完成升級：`validate.yml` 採雙版本並行——`kyverno` job 用 v1.20.0 跑 7 目錄、`kyverno-legacy` job（過渡期）用 v1.19.2 跑 legacy 4 目錄，合計 61/61；owner 清理 legacy 政策後可移除 `kyverno-legacy` job。
4. **CI**：`.github/workflows/validate.yml` 於 push／PR 自動執行上述三步。

## 部署備註

- 手動 apply 僅限 `bootstrap/root-app.yaml`；repoURL 為 placeholder（`REPLACE_OWNER`），推送前須替換。
- 政策與 VAP 已於 lab cluster 單獨 apply 驗證（見 `VAP-FIX.md`）。
