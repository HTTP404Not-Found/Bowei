# VERIFY-UNITTEST-STACK — helm-unittest 驗証紀錄

日期：2026-12-16
環境：helm 4.3.3（`~/.local/bin/helm`）＋ helm-unittest plugin v1.3.0（`helm plugin list` 確認已裝）

## 範圍

只新增測試檔，未改任何模板／values（generic-app 未碰）：

- `charts/tenant/tests/tenant_test.yaml`（18 個 test case）
- `charts/stack/tests/stack_test.yaml`（14 個 test case）

## 執行指令與結果

```console
$ helm unittest charts/tenant
PASS  tenant chart（任務 1.19：namespace／ResourceQuota／LimitRange／網路政策）  charts/tenant/tests/tenant_test.yaml
Charts:      1 passed, 1 total
Test Suites: 1 passed, 1 total
Tests:       18 passed, 18 total

$ helm unittest charts/stack
PASS  stack chart（任務 1.58–1.61：sync wave／headless Service／PVC）  charts/stack/tests/stack_test.yaml
Charts:      1 passed, 1 total
Test Suites: 1 passed, 1 total
Tests:       14 passed, 14 total
```

## tenant 測試覆蓋

| 面向 | 涵蓋 |
|---|---|
| Namespace | tenant 留空不算繪、`t-<tenant>` 命名、`name` 覆寫、PSA privileged 標籤（含 enforce/audit/warn/version）、podSecurity 可改 restricted |
| ResourceQuota | `tenant-quota` 名稱與 namespace、hard 配額照 values 注入、portal-api 自訂 pods、`enabled: false` 不产生 |
| LimitRange | `tenant-defaults`、Container type、default/defaultRequest 數值、`enabled: false` 不产生 |
| NetworkPolicy | `tenant-baseline`、Ingress＋Egress、同 namespace 放行、Traefik namespaceSelector（含自訂）、CoreDNS UDP/TCP 53、網際網路 ipBlock allow-list、`enabled: false` 不产生 |
| Calico GNP | `t-<tenant>-deny`、order 100、namespaceSelector 表示式、deny 169.254.0.0/16／TCP 25／UDP 19、最後 Allow 基準、`enabled: false` 不产生 |

## stack 測試覆蓋

| 面向 | 涵蓋 |
|---|---|
| sync wave（1.58） | 無依賴＝wave 1、依賴 db 的 web＝wave 2、三層鏈 a→b→c＝1/2/3、`wait-for-deps` initContainer（service_started 依賴時） |
| namespace（1.61） | `t-<tenant>--<stack>` 命名、tenant/stack 留空不算繪 |
| headless Service | 同名 Service `clusterIP: None`、sync-wave 1、selector、完整 labels、`extraServiceNames` 額外 Service（redis-primary）、ports 定義 |
| PVC（1.59） | 具名卷→PVC、ReadWriteOnce、size/storageClass 照 values、未填 storageClass 時省略、size 預設 5Gi |
| Job 轉換（1.58） | `service_completed_successfully` 依赖→Job（OnFailure） |

## 已知限制／未測項

- helm-unittest 的 assert path 不支援带引號的 key（如 `metadata.labels."app.kubernetes.io/name"`），已改為整組 map 比對。
- test 層 `set` 與 suite 層 `set` 會合併；需要獨立 services 的 case 已改用整份 `services` map 覆寫＋`documentSelector`。
- 循环依赖拒绝（examples/cycle.yaml 负例）与 `maxServices: 10` 上限 fail 未寫成 unittest（helm-unittest 無「模板應 fail」的断言型別）；如需可另用 CI 步骤跑 `helm template` 期望非零匯出。
- `stack.resources` 的 ephemeral-storage 自動注入、networkpolicy-networks.yaml（自訂 networks 隔離）、podAffinity（sharedVolumes）未含在本次交付範圍（任務只要求 wave／headless svc／PVC）。

## 更新 — WORKPKG-OA 复验（2026-12-16，stack chart 0.3.1）

上列「範圍」「測試覆蓋」「已知限制」各節為歷史記錄（當時 tenant 18／stack 14 cases）。OA 包修正（`dependencyWait.image` 预设改为平台 ECR 实存映像含 digest、chart 0.3.0→0.3.1、文档同步；详见 `docs/WORKPKG-OA.md`）后重跑：

| chart | suites | tests | 结果 |
|---|---|---|---|
| stack | 4（stack／an／bd／iq） | 36 | 全 PASS（362ms） |
| tenant | 1 | 35 | 全 PASS（164ms） |
| generic-app | 16 | 59 | 全 PASS（含 5 snapshots，389ms） |

- `helm lint charts/stack --strict` → 0 failed
- `helm template s-demo charts/stack -f charts/stack/examples/default.yaml` → exit 0；渲染出的 `wait-for-deps` initContainer 映像为新预设（平台 ECR busybox:1.36 amd64、含 digest）
- `helm template s-cycle -f charts/stack/examples/cycle.yaml` → exit 1（循环依赖拒绝，预期行为）
- 旧「已知限制」末点更正：ephemeral-storage 自动注入已由 IQ suite 覆盖、podAffinity（sharedVolumes）与 network_mode sidecar 已由 AN suite 覆盖、LimitRange flat 标量回规已由 BD suite 覆盖；**networkpolicy-networks.yaml（自订 networks 隔离）仍无 unittest 断言**（仅由 examples/default.yaml 的 helm template 冒烟覆盖）。