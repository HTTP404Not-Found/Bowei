# 工作包 CS：1.44 OpenCost cloudCost／資料源接線評估

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

- 執行日期：2026-12-16（CST）
- 執行環境：RKE2 4 節點（`v1.37.3+rke2r1`）；`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；helm（`$HOME/.local/bin`，opencost repo 已存在並 update 成功）；aws-cli 1.46.1
- 前置報告：WORKPKG-AZ（opencost helm 實裝＋collectorDataSource 修正）、WORKPKG-BG（repo 對齊）、WORKPKG-BL（監控堆疊，於 `hwyuan-gitops/docs/`）、WORKPKG-CH（`lab/OPENCOST-BILL-COMPARE.md` 成本比對）
- 目的：評估 1.44 兩個缺口能否補齊——① cloudCost（AWS 帳單資料接入）② 資料源由內建 collector 切回外部 Prometheus（監控堆疊已就緒）
- 範圍限制：只新增 `docs/WORKPKG-CS.md` 與 `lab/OPENCOST-CLOUDCOST.md` 兩檔；**未改 repo、未改叢集、未刪除/搬移任何檔案、未寫入任何金鑰**；同一步驟失敗 3 次即停手（kubectl 連線、AWS 呼叫各累計 3 次後停止）

## 結論摘要

| 項 | 結果 |
|---|---|
| cloudCost 啟用 | **目前不可行**——4 個獨立阻斷（見下），任一即足以擋死 |
| IRSA role（`hwyuan-opencost`） | **不可建**：lab AWS 憑證會中遭 `voc-cancel-cred` explicit deny（iam 全滅、寫入權限無法測）；帳號無 IAM OIDC provider（實測空列表）；叢集無 pod-identity-webhook（任務 1.2a【待實測】未做） |
| repo 權限假設更正 | `namespace.yaml` 假設 `ce:GetCostAndUsage` 等（Cost Explorer 路徑）；**官方文件：OpenCost AWS cloudCost＝CUR→Athena**（需 athena／glue／s3 權限），假設與官方路徑不符，建議後續修正 |
| Prometheus 資料源切換 | **配置可行、渲染已驗證；實測未做**——監控堆疊已就緒（BL）；chart 2.5.36 以建議 values 渲染出正確 endpoint；叢集 API server 本工作階段後段不通（3 次），無法上叢集驗證 |
| 附帶發現 | 節點計算成本可走 **AWS 公開 Price List API（免憑證）**取得真實費率——只缺 region／instance-type 偵測；不依賴 cloudCost，可改善 CH 記錄的預設費率偏差（CPU −24%／RAM −59%） |

### cloudCost 的 4 個阻斷點

1. **Lab 憑證遭撤銷**：aws-cli 身分為 voclabs 教學 lab 臨時憑證（帳號 175827184138，assumed-role `voclabs/<lab-user>`）。工作階段前半段讀取成功（iam list-roles 28 個、ce 查詢、ec2 describe 4 台），其後**所有 AWS 呼叫轉為 AccessDenied**：`explicit deny in an identity-based policy: arn:aws:iam::175827184138:policy/voc-cancel-cred`（憑證撤銷政策；三次量測一致）。`iam:CreateRole`／`iam:CreateOIDCProvider` 因此無法測試→**IRSA role 不可建**。
2. **無 IAM OIDC provider**：實測（撤銷前）`aws iam list-open-id-connect-providers` → 空列表。RKE2 自架 IRSA 鏈（任務 1.2a：S3 OIDC discovery＋JWKS、IAM OIDC provider、pod-identity-webhook）完全未建。
3. **叢集無 pod-identity-webhook**：全 namespace pod 掃描無任何 identity／IRSA webhook 元件（僅 external-secrets webhook 與 kyverno 清理 job）；WORKPKG-BL 與 `platform/loki/values.yaml` 亦記載「本 Cluster 無 pod-identity-webhook／IRSA」。即使 role 建成，無機制把 web identity token 注入 Pod。
4. **CUR／Athena 基礎設施與權限**：官方路徑需 CUR 投遞到 S3（billing 層權限；voclabs 子帳號能否建 CUR【不確定】）＋Athena database／table＋查詢結果 bucket＋athena／glue／s3 IAM 權限。全部需要 IAM／billing 寫入權限，目前遭 deny。

唯一不需 IRSA 的 authorizer `AWSAccessKey`（靜態金鑰）與本 repo 安全設計直接矛盾（`values.yaml` 明示 access key 保持空白、永不填入），不採納。

### Prometheus 資料源切換評估（可做、待叢集恢復實測）

- 監控堆疊已就緒（WORKPKG-BL）：ns `monitoring`、svc `kube-prometheus-stack-prometheus:9090`（本工作階段實查 ClusterIP 10.43.162.61、9090/8080）；26/29 targets up（kubelet×12、kube-state-metrics、node-exporter×4、apiserver、coredns 等）。
- 切換方式（chart 2.5.36 values；**本機 `helm template` 渲染已驗證**，步驟見 `lab/OPENCOST-CLOUDCOST.md` §2）：
  - `opencost.exporter.collectorDataSource.enabled: false`
  - `opencost.prometheus.internal.enabled: true`＋`serviceName: kube-prometheus-stack-prometheus`＋`namespaceName: monitoring`＋`port: 9090`
  - 維持 `serviceAccount.create: false`（SA 由 namespace.yaml 提供）
- 渲染結果：`PROMETHEUS_SERVER_ENDPOINT=http://kube-prometheus-stack-prometheus.monitoring.svc.cluster.local:9090`；`COLLECTOR_DATA_SOURCE_ENABLED` env 不再渲染；共 6 個物件、無額外資源產生。
- 效益：collector 為 in-memory 模式（`/var/configs` 權限不足回落，重啟丟歷史；AZ／CH 記錄）→ 切回 Prometheus 後改用其 20Gi gp3 PVC、5 天 retention，**丟歷史問題一併消除**。
- **實測未做**：叢集 API server（44.251.163.29:6443）本工作階段後段連續 3 次 timeout（工作階段前段可達：opencost 2/2 Running、monitoring svc 存在）；原因【不確定】——與憑證撤銷同時發生，疑似 lab 工作階段結束導致執行個體停止，惟憑證既遭 deny 無法向 AWS 證實。
- 指標覆蓋：OpenCost Prometheus 模式需 `container_cpu_usage_seconds_total`、`container_memory_working_set_bytes`、`kube_pod_container_resource_requests/limits` 等；監控堆疊已 scrape kubelet（cAdvisor）與 kube-state-metrics，預期覆蓋足夠【不確定：待實測】；若切換後 `/allocation` 退化，對照 OpenCost 官方 `extraScrapeConfigs.yaml`（docs 的 Prometheus 安裝頁有引用）。
- 注意：collector 與 Prometheus 在 cost-model 內實際互斥（collector 啟用時 endpoint env 被忽略——AZ 實裝時 endpoint 指向不存在的 prometheus-system 仍正常運行即為證），故切換必須「關 collector＋指 Prometheus」兩步都做。

## 證據（指令＋輸出，按時間序）

1. 工作階段前段（叢集可達）：`kubectl get pods -n opencost` → `opencost-7455db55d9-hh7gd 2/2 Running AGE 58m`；`kubectl get svc -n monitoring` → `kube-prometheus-stack-prometheus ClusterIP 10.43.162.61 9090/TCP,8080/TCP`（另 grafana／alertmanager／operator／kube-state-metrics／node-exporter 皆在）。
2. IRSA 元件掃描：`kubectl get pods -A | grep -iE "identity|irsa|webhook"` → 僅 `external-secrets-webhook-...`（1/1 Running）與 `kyverno-rm-webhooks-...`（Completed job）。無 pod-identity-webhook。
3. AWS 身分（前段，成功）：`aws sts get-caller-identity` → Account `175827184138`、`assumed-role/voclabs/<lab-user>`（voclabs 教學 lab 臨時憑證）。
4. `aws iam list-roles` → 28 個 role（前段成功）。
5. `aws iam list-open-id-connect-providers` → `{"OpenIDConnectProviderList": []}`（**空**，前段）。
6. `aws ce get-cost-and-usage`（2026-12-01→02、DAILY、UnblendedCost）→ Total Amount `"0"`、`Estimated: true`（前段）。解讀：即使憑證未撤銷，CE 對這帳號回 $0／estimated——CE 未啟用或成本歸併上層帳號【不確定】；且官方 cloudCost 路徑不走 CE，此觀察僅供參考。
7. `aws ec2 describe-instances`（us-west-2）→ 4 個 Reservations（與 4 節點叢集一致，前段）。
8. `aws cur describe-reports` → CLI `Invalid choice` 錯誤（此 aws-cli 1.46.1 建置可能未含 cur client【不確定】；不關鍵：OpenCost 不直接呼叫 CUR API，CUR 由 AWS Billing 投遞到 S3）。
9. 憑證撤銷（後段，三次一致）：`aws iam list-roles`、`aws ce get-cost-and-usage` → AccessDenied，`explicit deny in an identity-based policy: arn:aws:iam::175827184138:policy/voc-cancel-cred`。
10. 叢集不可達（三次）：`kubectl get pods/ns`、`kubectl get --raw /.well-known/openid-configuration` → `context deadline exceeded`／`i/o timeout`（44.251.163.29:6443）。
11. Chart schema 與渲染驗證（本機、不依賴叢集）：`helm show values opencost/opencost --version 2.5.36` → `opencost.prometheus.internal.{enabled,serviceName,namespaceName,port,path}`、`external.{enabled,url}`、`exporter.collectorDataSource.{enabled,scrapeInterval,...}`、`cloudCost.{enabled,refreshRateHours,runWindowDays,monthToDateInterval,queryWindowDays}`、`cloudIntegrationSecret`／`cloudIntegrationJSON`（其內建註解範例為 legacy Athena 格式）；`helm template` 帶建議 values → endpoint 正確、collector env 消失（詳見結論摘要）。
12. 官方文件（2026-12-16 擷取，`www.opencost.io/docs/configuration/aws`）：AWS cloudCost＝**CUR（2.0 建議／1.0 legacy）經 Athena**；`cloud-integration.json` 的 `aws.athena[]` 需 bucket／region／database／table／account／authorizer；authorizer 四種：`AWSAccessKey`（靜態金鑰）、`AWSServiceAccount`（IRSA／Pod Identity／instance profile，**官方建議**）、`AWSAssumeRole`、`AWSWebIdentity`；Cloud Costs IAM policy 需 `athena:StartQueryExecution,GetQueryExecution,GetQueryResults,StopQueryExecution,GetWorkGroup`＋`glue:GetDatabase(s),GetTable(s),GetPartitions`（**缺 Glue 則完全無成本資料**，用於 information_schema.columns 版本偵測）＋s3（查詢結果 bucket 讀寫、CUR bucket 讀）；驗證＝日誌 `AthenaIntegration[...]: GetCloudCost:`＋`/model/cloudCost` 有資料；帳單資料延遲數小時～24 小時。
13. 格式落差：chart 2.5.36 內建註解為 legacy 格式（`aws:[{athenaBucketName,...,serviceKeyName,serviceKeySecret}]`）；官網現行格式為 `aws:{athena:[{bucket,region,database,table,workgroup,account,authorizer}]}`。1.121.5 實際接受哪種【不確定】，實作時以日誌／`/model/cloudCost` 驗證。

## 對後續工作包的建議（依優先序）

1. **（可立即做、免 AWS）叢集恢復後切換 Prometheus 資料源**：values 與渲染／套用／rollback 步驟已寫好（`lab/OPENCOST-CLOUDCOST.md` §2），切換後驗證 `/allocation?window=1h` 持續有資料。
2. **（計價正確性、免憑證）節點加 region／zone／instance-type 標籤或修正 providerID**，讓 OpenCost 從公開 Price List API（`pricing.us-east-1.amazonaws.com`，免憑證）取真實 t3.large 費率——可改善 CH 記錄的預設費率偏差；OpenCost 讀取的確切標籤名【不確定】（候選 `beta.kubernetes.io/instance-type`／`node.kubernetes.io/instance-type`），實作前對照 1.121.5 原始碼或實測費率變化驗證。
3. **（1.45 對帳前置）丟歷史問題**：切 Prometheus（建議 1）即消除；或另啟 collector persistence（gp3 StorageClass 已就緒）。
4. **（完整 cloudCost、需真實帳號／權限）路徑已寫成 runbook**（`lab/OPENCOST-CLOUDCOST.md` §3）：CUR 2.0 → Athena → role（Cloud Costs IAM policy）→ IRSA（任務 1.2a：OIDC provider＋pod-identity-webhook）→ `cloudIntegrationSecret`＋`cloudCost.enabled: true` → 驗證。**本 lab 環境不可行**（阻斷點 1–4）。
5. **修正 repo 假設**（本包未改 repo，留待後續）：`namespace.yaml` 的 `ce:*` 權限假設應更正為官方文件的 athena／glue／s3 路徑（或加註歷史假設）；切換資料源的 values 變更與 manifests 重渲染亦屬 repo 變更，由後續工作包執行（BG 慣例：values＋`helm template` 重渲染 manifests.yaml）。

## 未解決事項

- Lab 憑證撤銷與叢集不可達的確切原因【不確定】（疑似 voclabs 工作階段結束：`voc-cancel-cred` deny 與 API server timeout 同時出現；因憑證遭 deny 無法向 AWS 查證執行個體狀態）。
- voclabs 帳號能否建 CUR／IAM role／OIDC provider【不確定】（寫入權限測試尚未完成即遭撤銷；`simulate-principal-policy` 第一次因 assumed-role ARN 格式不適用失敗，重測已無憑證）。
- CE 回 $0（Estimated=true）是成本歸併上層帳號還是 CE 未啟用【不確定】。
- OpenCost 1.121.5 的 `cloud-integration.json` 確切格式（legacy vs `aws.athena` 巢狀）【不確定】。
- 監控堆疊指標是否完整覆蓋 OpenCost Prometheus 模式需求【不確定：待叢集恢復實測】。
- OpenCost 讀取 instance-type 的確切標籤名【不確定】。
- opencost 目前為 helm release（叢集）＋kustomize（repo）雙軌管理（BG 記錄）；切換時兩邊都要同步，Argo CD Application 註冊問題沿用 BG 未解事項。

## 驗證指令摘要（叢集恢復後可重跑）

```bash
export KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml
kubectl get pods -n opencost; kubectl get pods -n monitoring   # 元件都 Running
# 渲染驗證（免叢集）：
helm template opencost opencost/opencost --version 2.5.36 -n opencost \
  --set opencost.exporter.collectorDataSource.enabled=false \
  --set opencost.prometheus.internal.enabled=true \
  --set opencost.prometheus.internal.serviceName=kube-prometheus-stack-prometheus \
  --set opencost.prometheus.internal.namespaceName=monitoring \
  --set opencost.prometheus.internal.port=9090 \
  --show-only templates/deployment.yaml | grep -A1 PROMETHEUS_SERVER_ENDPOINT
# 期待：http://kube-prometheus-stack-prometheus.monitoring.svc.cluster.local:9090
# 切換後 API 驗證：
kubectl port-forward -n opencost svc/opencost 9003:9003 &
curl -s "localhost:9003/allocation?window=1h" | python3 -c "import json,sys; print(len(json.load(sys.stdin)['data'][0]))"
```
