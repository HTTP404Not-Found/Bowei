# hwyuan-charts

hwyuan 平台的 Helm chart repo：租戶 workload 用的 `generic-app`、租戶資源框架 `tenant`、多服務堆疊 `stack`。
chart 目標為推到 ECR 以 OCI 發佈（部署／CI 動作，不在本 repo 的離線範圍內）。

## 元件清單

| Chart | 路徑 | 內容 |
|---|---|---|
| `generic-app` | `charts/generic-app/` | 通用應用：Deployment／StatefulSet／CronJob／Job、Service（含 headless）、IngressRoute（Traefik）、PDB、HPA、PVC、NetworkPolicy、ServerTransport、快照測試（helm-unittest）與 `values.schema.json` |
| `tenant` | `charts/tenant/` | 租戶框架：Namespace、ResourceQuota、LimitRange、全域＋租戶內 NetworkPolicy |
| `stack` | `charts/stack/` | 服務堆疊：Namespace、Deployment、Job、Service、PVC、ResourceQuota、LimitRange、NetworkPolicy |

### generic-app 重點行為

- 所有 workload 一律注入 `enableServiceLinks: false`、`automountServiceAccountToken: false`（`templates/_helpers.tpl` 的 `podSpec`）。
- `resources` 未填時注入 ephemeral-storage requests 1Gi／limits 4Gi。
- 支援 Dockerfile HEALTHCHECK → readiness（CMD 與 CMD-SHELL），預設不設 liveness；無 HEALTHCHECK 時不設探針。
- 支援 command／args／workingDir／user／stdin／tty／restartPolicy／stopSignal／terminationGracePeriodSeconds。
- IngressRoute 需要 `hostname` ＋ 任一 `expose: http` 埠。

## 目錄結構

```
hwyuan-charts/
├── charts/
│   ├── generic-app/
│   │   ├── Chart.yaml
│   │   ├── values.yaml
│   │   ├── values.schema.json
│   │   ├── templates/        # deployment/statefulset/cronjob/job/service/
│   │   │                     # ingressroute/pdb/hpa/pvc/networkpolicy/
│   │   │                     # serverstransport/_helpers.tpl
│   │   ├── tests/            # helm-unittest（deployment、statefulset、hpa、dind）
│   │   │   └── __snapshot__/
│   │   └── examples/         # helm template 用的範例 values
│   ├── tenant/
│   │   ├── Chart.yaml / values.yaml / examples/
│   │   └── templates/        # namespace、resourcequota、limitrange、
│   │                         # networkpolicy、globalnetworkpolicy
│   └── stack/
│       ├── Chart.yaml / values.yaml / examples/
│       └── templates/        # namespace、deployment、job、service、pvc、
│                             # resourcequota、limitrange、networkpolicy*
├── .github/workflows/helm.yml  # CI：lint + template
├── STATUS.md                   # 任務 DoD 狀態
└── VERIFY.md                   # 驗證輸出
```

## 測試方式

1. **helm lint**：`helm lint charts/<chart> --strict --set-string tag=ci-test`。
2. **helm template**：default values ＋ `examples/` 各組 values，退出碼 0 即通過。
3. **helm-unittest**：`helm unittest charts/generic-app`（`tests/` 內含快照與案例檔）。
4. **CI**：`.github/workflows/helm.yml` 以矩陣（generic-app／tenant／stack）在 push／PR 自動跑 lint 與 template。

## 備註

- 各 chart 子目錄另有 `STATUS-*.md`／`VERIFY-*.md` 記錄逐項 DoD 與實測輸出。
- chart 尚未 push 到 registry（任務範圍限制：不得 push、不得動 AWS）。
