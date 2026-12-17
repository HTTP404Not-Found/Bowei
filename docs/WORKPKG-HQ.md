# WORKPKG-HQ — 1.10 收尾：Loki 按 namespace 查詢實測＋後端存儲確認

- **日期**：2026-12-16（CST）
- **範圍**：只新增本檔（`docs/WORKPKG-HQ.md`）。未刪除或搬移任何檔案；未寫入任何金鑰。
- **環境**：KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；ns `logging`；loki-gateway 经 `kubectl port-forward svc/loki-gateway 18080:80` 實測。
- **上游文件**：WORKPKG-E（manifests）、WORKPKG-BL（部署與 filesystem 偏差決策）、WORKPKG-EP／FS（gateway 修復）、WORKPKG-GW（1.10 未升理由）。

## 一、結論

1. **「可依 namespace 查日誌」已實測通過（查詢鏈路端到端成立）**：经 loki-gateway（port 80→8080）push 帶 `namespace` 標籤的測試日誌（4 個 namespace 各 3 行，HTTP 204），再用 `query_range` 逐 namespace 查詢，全部回 `status=success` 且命中正確行數；租戶隔離同時驗證（無 `X-Scope-OrgID` → 401；其他 tenant → 空結果）。
2. **後端存儲確認為 filesystem（非 S3）**：`schema_config` 為 `store: tsdb`＋`object_store: filesystem`、schema v13；資料落在 PVC `storage-loki-0`（5Gi gp3，EBS `vol-081ed3b49dc1d773e`）。AWS 帳號內**不存在** loki bucket（僅 `hwyuan-lab-artifacts-*`、`hwyuan-velero-*`）；terraform `enable_loki_bucket` 雖 default=true，但 bucket 實際未建立。此為 WORKPKG-BL 已記錄的**刻意偏差**（values.yaml 註明：無 IRSA／無 S3 log bucket → 改 filesystem）。
3. **irsa-loki 確認不存在**：ns `logging` 只有 SA `loki`（annotations 為空、無 IRSA role ARN）；IAM 無任何名称含 loki／irsa 的 role。DoD 要求的 `irsa-loki` 未交付。
4. **收集代理未部署**：全叢集無 promtail／fluent-bit 等 DaemonSet（`kubectl get ds -A` 與 pod 掃描僅見 loki 自身）；本次探測資料係直接打 gateway push API 產生。DoD「收集代理（不在租戶專屬節點上執行）」未達。
5. **1.10 升等裁決建議：維持「部分」**。DoD 三要件（irsa-loki／S3 後端／收集代理）均未達；僅「依 namespace 查日誌」一項補上實測證據。不建議升「完成」。

## 二、證據

### 2.1 按 namespace 查詢實測（经 loki-gateway，多租戶 header）

元件版本：`docker.io/grafana/loki:3.6.11`（chart 7.7.0，SingleBinary，loki-0 2/2 Running）；gateway `nginxinc/nginx-unprivileged:1.29-alpine`，endpoints `10.42.2.13:8080`。`auth_enabled: true`，所有請求須帶 `X-Scope-OrgID`（實測用 `tenant-1`）。

**Push（4 namespace × 3 行，labels：namespace／pod／job=hq-probe）→ HTTP 204**

**label API**：
```
GET /loki/api/v1/label/namespace/values  (X-Scope-OrgID: tenant-1)
→ {"status":"success","data":["default","kube-system","logging","monitoring"]}
GET /loki/api/v1/labels
→ {"status":"success","data":["job","namespace","pod","service_name"]}
```

**query_range 逐 namespace（start=前 10 分鐘、limit=10、direction=backward）**：
```
QUERY kube-system: status=success streams=1 lines=3
QUERY logging:     status=success streams=1 lines=3
QUERY default:     status=success streams=1 lines=3
QUERY monitoring:  status=success streams=1 lines=3
```

**實際回傳樣本（`{namespace="logging"}`）**：
```json
[{"stream":{"detected_level":"unknown","job":"hq-probe","namespace":"logging",
  "pod":"loki-0","service_name":"hq-probe"},
  "values":[["1797409691309900288","HQ-probe logging line 0"],
            ["1797409690309900288","HQ-probe logging line 1"],
            ["1797409689309900288","HQ-probe logging line 2"]]}]
stats: totalLinesProcessed=3, totalEntriesReturned=3, execTime=0.013272
```

**租戶隔離**：
```
無 X-Scope-OrgID        → 401 "no org id"
X-Scope-OrgID: tenant-2 → 200，result=[]（空）
X-Scope-OrgID: tenant-1 → 200，命中上述 3 行
```

### 2.2 後端存儲（filesystem，非 S3）

- ConfigMap `loki`（ns logging）`schema_config`：
  ```yaml
  configs:
  - from: "2024-04-01"
    index: {period: 24h, prefix: loki_index_}
    object_store: filesystem
    schema: v13
    store: tsdb
  ```
  `common.replication_factor: 1`、`auth_enabled: true`、compactor `retention_enabled: true`、`delete_request_store: filesystem`。
- 儲存體：PVC `storage-loki-0` Bound（5Gi，gp3）→ PV `pvc-aff7a1b6-…`，CSI `ebs.csi.aws.com`、volumeHandle `vol-081ed3b49dc1d773e`； mounts `/var/loki`。
- loki-0 日誌每分鐘 `table_manager … index-store=tsdb-2024-04-01 msg="uploading tables"`（filesystem 物件寫入正常运作）。
- AWS 侧（account 175827184138）：`aws s3 ls` 僅見 `hwyuan-lab-artifacts-175827184138`、`hwyuan-velero-175827184138`，**無 loki bucket**；terraform `lab/main.tf` 的 `module "s3_loki"`（`enable_loki_bucket` default=true）未實際建成 bucket。
- 決策出處：`hwyuan-gitops/platform/loki/values.yaml` 註解「WORKPKG-BL 調整：本 Cluster 無 pod-identity-webhook/IRSA、無 S3 log bucket → storage 改 filesystem（PVC gp3），S3/IRSA 留待有 bucket + role ARN 再切換」。

### 2.3 irsa-loki 確認

- `kubectl get sa -n logging` → 僅 `default`、`loki`；SA `loki` annotations 為 `{}`（無 `eks.amazonaws.com/role-arn`）。
- `aws iam list-roles`（含 loki／irsa 关键字）→ 無結果。
- StatefulSet `loki` 使用 `serviceAccountName: loki`，無任何 S3 相關 env／volume。
- 結論：`irsa-loki` 在本集群與 IAM 均不存在，與 filesystem 偏差一致。

### 2.4 收集代理盤點

- `kubectl get ds -A`：僅 ebs-csi、efs-csi、kata-deploy、rke2-canal、rke2-traefik、node-exporter、nvidia-device-plugin、velero node-agent —— **無 promtail／fluent-bit／任何日誌代理**。
- `kubectl get pods -A | grep -iE "promtail|fluent|log"`：僅 loki-0、loki-gateway。
- values.yaml 註明「日誌收集代理不得排到租戶專屬節點——於租戶層 policy 限制；本目錄只交付 Loki 本體（SingleBinary）」→ 代理交付被刻意留白，屬 DoD 缺口。

### 2.5 DoD 對照（plan/docs/tasks.md 1.10）

| DoD 要件 | 現況 | 判定 |
|---|---|---|
| 使用 `irsa-loki` | SA `loki` 無 IRSA annotation；IAM 無 role | ❌ 未達 |
| Loki（S3 後端） | filesystem＋tsdb（gp3 PVC），無 S3 bucket | ❌ 未達（BL 已記錄之刻意偏差） |
| 收集代理（不在租戶專屬節點執行） | 未部署任何代理 | ❌ 未達 |
| 可依 namespace 查日誌 | gateway push＋query_range 實測通過（含租戶隔離） | ✅ 已達（本包補上） |

## 三、未解決事項

1. **收集代理交付**：需部署 promtail（或 equivalent）DaemonSet，並以 nodeAffinity／租戶層 policy 排除租戶專屬節點；此為 1.10 升等必要條件。代理上線後，本包的 `hq-probe` 探測資料僅為查询鏈路證明，非真实日誌流。
2. **S3 後端＋irsa-loki 切換**：需先建立 loki bucket（terraform `s3_loki` module 未實建）、建 IRSA role 並挂到 SA（建议改名或新增 `irsa-loki`）、再改 `loki.storage.type: s3` 重渲染；BL 已預留切換路徑。是否在本 Lab Cluster 執行屬 owner 決策。
3. **探測資料殘留**：`tenant-1` 下 12 行 `job=hq-probe` 測試日誌留存於 filesystem 後端；本包未刪除（遵循「不得刪除或搬移檔案」之外推保守處理）。如需清理可用 Loki deletes API（compactor retention 已啟用）或等保留期過期。
4. **多租戶 org ID 策略未定**：gateway 現行要求任意 `X-Scope-OrgID`（未對接租戶名單）；正式租户（t-*）查日誌時 org ID 與租戶身份如何綁定，屬后续設計缺口。
5. **STATUS-MATRIX 第 73 行（1.10）補註**：本包範圍限於只寫本檔，矩陣補註（「依 namespace 查日誌已實測； irsa-loki／S3／代理未達」）留主 agent 决定。
6. **gateway svc port 命名**：`loki-gateway` svc 僅定義 `http-metrics`（80→8080）一個 port 名称，功能正常但命名易誤導（實測即走此 port）；属低優先清理項。