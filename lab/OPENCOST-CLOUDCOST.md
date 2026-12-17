# OPENCOST-CLOUDCOST：OpenCost 資料源與 cloudCost 接線手冊（runbook）

- 日期：2026-12-16（WORKPKG-CS 評估產物；結論詳見 `docs/WORKPKG-CS.md`）
- 適用版本：opencost chart 2.5.36／appVersion 1.121.5（叢集現況，REVISION 3）
- 快速結論：
  - **資料源切回外部 Prometheus：可做**（監控堆疊已就緒、渲染已驗證），叢集恢復後照 §2 執行。
  - **cloudCost（AWS 帳單）：本 lab 不可行**（憑證遭撤、無 OIDC provider、無 pod-identity-webhook、CUR／Athena 權限缺失），完整路徑見 §3，供真實帳號或任務 1.2a 完成後使用。
  - **節點計價偏差（−24%／−59%）另有免憑證解法**：節點標籤＋公開 Price List API，見 §4。

## §0 現況快照（2026-12-16 實查＋AZ／BG／BL／CH 記錄）

| 項目 | 現況 |
|---|---|
| OpenCost | ns `opencost`，helm release `opencost` REVISION 3，pod 2/2 Running（本工作階段前段實查） |
| 資料源 | 內建 collector（`COLLECTOR_DATA_SOURCE_ENABLED=true`），**in-memory**（`/var/configs` 權限不足回落，重啟丟歷史） |
| Prometheus endpoint env | `http://prometheus-server.prometheus-system.svc.cluster.local:80`（chart 預設值，指向不存在的名稱；collector 模式下被忽略） |
| 監控堆疊 | ns `monitoring`：`kube-prometheus-stack-prometheus:9090`（ClusterIP 10.43.162.61）、grafana、alertmanager、operator、kube-state-metrics、node-exporter×4；26/29 targets up |
| cloudCost | `CLOUD_COST_ENABLED=false`（values `cloudCost.enabled: false`） |
| IRSA | 無：帳號無 IAM OIDC provider（實測空列表）、叢集無 pod-identity-webhook、role `hwyuan-opencost` 未建（任務 1.2a【待實測】） |
| AWS 憑證 | voclabs 教學 lab 臨時憑證（帳號 175827184138）；本工作階段中遭 `voc-cancel-cred` explicit deny，所有 iam／ce 呼叫失敗 |
| 節點計價 | 節點無 region／zone／instance-type 標籤→OpenCost 用預設費率（AZ 日誌 `Found a SUSE Rancher node default`；CH 量化 CPU −24%／RAM −59%） |

## §1 缺口與依賴關係

```
任務 1.44 完整化
├─ 資料源接線（Prometheus）────────── 監控堆疊已就緒（BL）→ 只差 values 切換＋實測（§2）
├─ cloudCost（AWS 帳單）
│   ├─ ① CUR 2.0 投遞到 S3 ───────── billing 權限；voclabs 子帳號【不確定】能否建
│   ├─ ② Athena database／table ──── CUR 投遞可順建（CloudFormation）
│   ├─ ③ IAM role（Cloud Costs policy）─ iam:CreateRole／AttachRolePolicy；lab 憑證遭 deny
│   ├─ ④ IRSA 注入 token ─────────── 任務 1.2a：OIDC provider＋pod-identity-webhook（皆未建）
│   └─ ⑤ cloud-integration.json ＋ cloudCost.enabled=true
└─ 計價正確性（獨立於 cloudCost）── 節點標籤／providerID→公開 Price List API（§4，免憑證）
```

③④ 任缺其一，cloudCost 就起不來；① 又依賴 billing 層權限。本 lab 四者全缺→cloudCost 判定不可行（詳見 WORKPKG-CS.md）。

## §2 切換到外部 Prometheus（建議；免 AWS）

### 2.1 values 變更

檔：`hwyuan-gitops/platform/opencost/values.yaml`（本包未改，以下為待套用變更；BG 慣例：values 為唯一事實源，manifests.yaml 由 `helm template` 重渲染）。

```yaml
serviceAccount:
  create: false            # 維持：SA 由 namespace.yaml 提供（含未來 IRSA annotation 位置）
  name: opencost

opencost:
  exporter:
    apiPort: 9003
    defaultClusterId: hwyuan-main
    collectorDataSource:
      enabled: false       # ← 原 true：關內建 collector（兩步之一；只關不指 Prometheus 會沒有資料源）
  prometheus:
    internal:
      enabled: true        # ← 原 false：改用叢集內 Prometheus（BG 計畫「1.9 就緒後改回 true」即此）
      serviceName: kube-prometheus-stack-prometheus   # ← chart 預設 prometheus-server（不存在）
      namespaceName: monitoring                        # ← chart 預設 prometheus-system（不存在）
      port: 9090                                      # ← chart 預設 80（錯）
    external:
      enabled: false       # 替代方案：若用 external，則 enabled: true＋url: http://kube-prometheus-stack-prometheus.monitoring.svc.cluster.local:9090
  cloudCost:
    enabled: false         # 維持 false：IRSA／CUR 未就緒（§3）
  ui:
    enabled: true
```

### 2.2 渲染驗證（免叢集，已跑過）

```bash
helm template opencost opencost/opencost --version 2.5.36 -n opencost \
  -f hwyuan-gitops/platform/opencost/values.yaml \
  --show-only templates/deployment.yaml | grep -A1 -E "PROMETHEUS_SERVER_ENDPOINT|COLLECTOR_DATA_SOURCE_ENABLED"
```

期待（本工作階段以 `--set` 等價參數實測）：
- `PROMETHEUS_SERVER_ENDPOINT` = `http://kube-prometheus-stack-prometheus.monitoring.svc.cluster.local:9090`
- `COLLECTOR_DATA_SOURCE_ENABLED` 不再出現（關閉時 chart 不渲染此 env；OpenCost 預設即停用 collector）
- 共 6 個物件（serviceAccount 因 `create:false` 不渲染），無其他資源變化

### 2.3 套用叢集（叢集恢復後）

```bash
export KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml
# 叢集現況為 helm release 管理（AZ 安裝），直接 upgrade：
helm upgrade opencost opencost/opencost --version 2.5.36 -n opencost \
  -f hwyuan-gitops/platform/opencost/values.yaml
kubectl rollout status deploy/opencost -n opencost --timeout=120s
```

注意雙軌管理（BG 記錄）：叢集＝helm release、repo＝kustomize manifests。套用後須同步重渲染 repo manifests 並 commit（屬後續工作包）：

```bash
helm template opencost opencost/opencost --version 2.5.36 -n opencost \
  -f hwyuan-gitops/platform/opencost/values.yaml \
  > hwyuan-gitops/platform/opencost/manifests.yaml
```

### 2.4 驗證

```bash
kubectl logs -n opencost deploy/opencost -c opencost --tail=50   # 無 FTL、無 data source 錯誤
kubectl port-forward -n opencost svc/opencost 9003:9003 &
curl -s "localhost:9003/allocation?window=1h" | python3 -c "import json,sys; d=json.load(sys.stdin)['data'][0]; print(len(d))"
# 期待：>0（CH 於 collector 模式實測 159 筆／28 ns；切換後數量級應相近，【不確定】：待實測）
curl -s "localhost:9003/model/prometheusMetadata" | head -c 300   # 確認 Prometheus 中繼正常
```

若 `/allocation` 變空或筆數大幅減少→§5 故障排除。

### 2.5 Rollback

values 改回 `collectorDataSource.enabled: true`＋`prometheus.internal.enabled: false`，再 `helm upgrade` 一次即可（AZ 有 REVISION history，`helm history opencost -n opencost` 可查）。

## §3 啟用 cloudCost（CUR→Athena；需真實帳號／權限，本 lab 不可行）

官方依據：`www.opencost.io/docs/configuration/aws`（2026-12-16 擷取）。OpenCost 的 AWS cloudCost＝**CUR 經 Athena 查詢**（不是 Cost Explorer API；repo `namespace.yaml` 的 `ce:*` 假設需更正）。

### 3.1 前置條件鏈（全滿足才能跑）

1. **CUR 2.0 投遞到 S3**（建議 2.0；legacy 1.0 亦支援）：Billing and Cost Management→Data Exports 建立，含 resource IDs 與 resource_tags（無 tags 則只有 AmazonEKS 層級、無法按 k8s 標籤歸因）。需要 billing 層權限；**voclabs 子帳號能否建立【不確定】**。
2. **Athena database／table**：CUR 投遞可經 CloudFormation 順建；或手建 external table 指向 CUR bucket。
3. **查詢結果 bucket**：`aws-athena-query-results-<account>-<region>`（Athena 自動建立或預建）。
4. **IAM role**（如 `hwyuan-opencost`）：附 Cloud Costs policy（§3.3）。
5. **IRSA 注入**（authorizer `AWSServiceAccount`，官方建議）：任務 1.2a 鏈條——RKE2 SA 簽名金鑰的 OIDC discovery＋JWKS 放 S3、IAM OIDC provider、部署 pod-identity-webhook、SA annotation `eks.amazonaws.com/role-arn`（repo `namespace.yaml` 已留 placeholder 註釋位）。**注意 RKE2 非 EKS**：`eksctl utils associate-iam-oidc-provider` 不適用，需手建 OIDC provider 與信任策略（issuer 為自建 discovery URL）。

### 3.2 步驟（真實帳號版）

```text
① 建 CUR 2.0（含 resource IDs＋resource_tags）→ S3 bucket
② 建 Athena database／table（或讓 CUR 的 CloudFormation 順建）
③ IAM role：Cloud Costs policy（§3.3）＋信任自建 OIDC provider
④ 任務 1.2a：S3 OIDC discovery／JWKS＋IAM OIDC provider＋pod-identity-webhook
⑤ SA annotation：eks.amazonaws.com/role-arn: arn:aws:iam::<ACCOUNT_ID>:role/hwyuan-opencost
⑥ 建 secret cloud-costs（cloud-integration.json，格式見 §3.4）
⑦ values：opencost.cloudIntegrationSecret: cloud-costs（或 cloudIntegrationJSON 內聯）
        ＋ opencost.cloudCost.enabled: true
⑧ helm upgrade → 驗證（§3.5）
```

金鑰紀律：authorizer 用 `AWSServiceAccount`（IRSA），**不使用** `AWSAccessKey` 靜態金鑰（與 repo 安全設計矛盾；values 註釋明示 access key 永不填入）。

### 3.3 Cloud Costs IAM policy（官方文件原文要點）

```text
athena: StartQueryExecution, GetQueryExecution, GetQueryResults, StopQueryExecution, GetWorkGroup
glue:   GetDatabase, GetDatabases, GetTable, GetTables, GetPartitions   ← 必要：缺 Glue 則完全無成本資料
        （OpenCost 用 information_schema.columns 偵測 CUR 版本）
s3:     GetBucketLocation, ListBucket, GetObject, PutObject
        （查詢結果 bucket 讀寫＋CUR bucket 讀）
```

### 3.4 cloud-integration.json 兩種格式（【不確定】：1.121.5 接受哪種，實作時以日誌驗證）

- chart 2.5.36 內建註釋（legacy，含靜態金鑰欄位，不採納）：

```json
{ "aws": [ { "athenaBucketName": "...", "athenaRegion": "...", "athenaDatabase": "...",
             "athenaTable": "...", "projectID": "", "serviceKeyName": "", "serviceKeySecret": "" } ] }
```

- 官網現行格式（authorizer 四種；IRSA 用 `AWSServiceAccount`）：

```json
{ "aws": { "athena": [ { "bucket": "...", "region": "us-east-1", "database": "...",
                         "table": "...", "workgroup": "primary", "account": "...",
                         "authorizer": { "authorizerType": "AWSServiceAccount" } } ] } }
```

### 3.5 驗證

```bash
kubectl logs -n opencost deploy/opencost -c opencost | grep -i "AthenaIntegration"
# 期待：AthenaIntegration[<id>]: GetCloudCost:（官方文件的成功標誌）
kubectl port-forward -n opencost svc/opencost 9003:9003 &
curl -s "localhost:9003/model/cloudCost" | head -c 500     # 期待有成本資料
curl -s "localhost:9003/allocation?window=1h"              # PV／網路等成本項應出現（repo DoD）
```

注意：帳單資料延遲數小時～24 小時；`cloudCost.refreshRateHours`（預設 4）控制查詢頻率。

### 3.6 本 lab 為何不可行（證據見 WORKPKG-CS.md）

1. 憑證遭 `voc-cancel-cred` explicit deny（iam／ce 全滅，CreateRole／CreateOIDCProvider 無法測）。
2. 帳號無 IAM OIDC provider（實測空列表）。
3. 叢集無 pod-identity-webhook（任務 1.2a 未做）→ 無 IRSA token 注入。
4. CUR／Athena 需 billing＋IAM 寫入權限，voclabs 子帳號【不確定】能否；且唯一免 IRSA 路徑（靜態金鑰）違反安全設計。

## §4 計價正確性替代方案（免憑證；改善 CH 記錄的 −24%／−59% 偏差）

OpenCost 自動讀 `node.spec.providerID` 判斷 CSP 與 region，再從**公開 Price List API**（`https://pricing.us-east-1.amazonaws.com`，可用 `AWS_PRICING_URL` 覆寫）取 AWS 隨選費率——**不需要任何 AWS 憑證**。本叢集 RKE2 節點 providerID／標籤缺 AWS region 與 instance-type→落回預設費率（AZ 日誌：`Failed to read default region from labels`、`Found a SUSE Rancher node default, defaulting and skipping math`）。

候選修法（【不確定】：OpenCost 讀取的確切標籤名，實作前對照 1.121.5 原始碼或實測）：

```bash
kubectl label nodes <node> topology.kubernetes.io/region=us-west-2
kubectl label nodes <node> topology.kubernetes.io/zone=us-west-2<letter>
kubectl label nodes <node> node.kubernetes.io/instance-type=t3.large   # 候選鍵名之一
# 另一候選：beta.kubernetes.io/instance-type（舊鍵名）
```

打標後觀察 `/allocation` 的 cpuCost／ramCost 單價是否從預設值移向 t3.large 實價（us-west-2 t3.large 隨選 $0.0832/hr）。注意：此法只修**節點計算**計價；RDS、EBS 根磁碟、IPv4、雜項仍需 cloudCost（CH §2.1 已列）。

## §5 故障排除

| 症狀 | 排查 |
|---|---|
| cost-model `FTL Failed to create Prometheus data source` | endpoint 不通或名稱錯（AZ 首裝即因 chart 預設 `prometheus-server.prometheus-system` 不存在而 CrashLoop）；核對 §2.1 三參數 |
| 切換後 `/allocation` 變空 | Prometheus 缺 OpenCost 所需指標（`container_cpu_usage_seconds_total`、`container_memory_working_set_bytes`、`kube_pod_container_resource_requests/limits`）；查 Prometheus targets（kubelet×12 應 up，含 cAdvisor 路徑）；對照官方 `extraScrapeConfigs.yaml`；controller-manager／scheduler／etcd 三 targets down 為 RKE2 已知限制（BL 記錄），不影響 OpenCost |
| cloudCost 啟用但 `/model/cloudCost` 空 | 先查 Glue 權限（官方：缺 Glue 則完全無資料）；再查 Athena table 名稱／region／workgroup；看日誌有無 Athena 錯誤 |
| 成本有但無法按 namespace 歸因 | CUR 未含 resource_tags（官方：只有 AmazonEKS 層級）→重建 CUR 加 tags |
| 成本資料不更新 | 帳單延遲數小時～24h 屬正常；查 `cloudCost.refreshRateHours` 與 Athena 查詢是否報錯 |
| helm upgrade 後 repo manifests 漂移 | 雙軌管理（BG）：upgrade 後重渲染 manifests.yaml 並 commit（後續工作包） |

## §6 相關檔案

- `docs/WORKPKG-CS.md` — 本評估完整結論／證據／未解決事項
- `docs/WORKPKG-AZ.md` — OpenCost helm 實裝與 collectorDataSource 修正（REVISION 3）
- `docs/WORKPKG-BG.md` — repo 對齊（values／manifests／kustomization）；未解決事項之 cloudCost 與 prometheus.internal 兩條即本包評估對象
- `hwyuan-gitops/docs/WORKPKG-BL.md`、`lab/MONITORING.md` — 監控堆疊部署與操作
- `lab/OPENCOST-BILL-COMPARE.md`（WORKPKG-CH）— 成本比對與對帳前置
- `hwyuan-gitops/platform/opencost/` — values.yaml／namespace.yaml（IRSA placeholder）／manifests.yaml／kustomization.yaml
- `plan/docs/tasks.md` — 任務 1.2a（自建 IRSA，DoD 含 S3 OIDC discovery＋JWKS、OIDC provider、pod-identity-webhook）、1.44、1.45
