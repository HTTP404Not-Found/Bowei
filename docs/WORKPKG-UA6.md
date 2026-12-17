# WORKPKG-UA6：hwyuan-operators 8 項補缺口

- **日期**：2026-12-17
- **範圍**：STATUS-MATRIX.md（v12）8 列——0.28、1.26、1.27、1.27a、1.36a、1.37、1.57、2.1a
- **規則遵守**：只動 `hwyuan-operators/**`（本文件除外，任務明示）；不刪不搬檔；未改 STATUS-MATRIX.md；未寫入任何金鑰；同一失敗未超過 3 次即標「待處理」
- **環境**：`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`、`AWS_PROFILE=hwyuan`、region us-west-2

## ⚠️ 重大環境事件：Lab session 遭撤銷

2026-12-17 執行期間，AWS Learner Lab 工作階段被撤銷：所有 AWS 操作
（ec2／s3／ecr／ssm／iam）被 identity-based policy
`arn:aws:iam::175827184138:policy/voc-cancel-cred` **顯式拒絕**（ explicit deny）。
`awslab-sync` 重同步後仍拒絕；kube API 經 SSM tunnel（`lab/ssm-k8s-tunnel.sh`）
亦無法建立（`ssm:StartSession` denied）。與 `lab/UA5-EDGE-CHANGES.md` 記錄的
撤銷事件一致。**恢复需經 AWS Academy 入口手動重啟 Lab session**（無法自動化、
不猜凭據）。撤銷前完成的實測結果（下表標「✅ 撤銷前實測」）仍然有效；
撤銷後无法執行的項目依規則標「**待處理**」。

## 總覽

| 任務 | 結果 | 備註 |
|---|---|---|
| 1.27 真 SSM 端到端 | ✅ 完成（撤銷前實測） | token.py 兩處真缺陷修正＋E2E 全通 |
| 1.36a registry 覆蓋 | ✅ 公開 registry 4/4 PASS；私有兩個待處理 | 自簽 CA 已由 smoke 覆蓋 |
| 1.57↔1.36 聯動 | ✅ 完成（撤銷前實測） | 真 digest＋真 pull（248MB） |
| 1.37 派送決策引擎（G4） | ✅ 完成（程式層） | 新增 quota_bridge.py，13 新測試，73 passed |
| 2.1a 備份下載 E2E | ✅ 完成（撤銷前實測） | RESULT: PASS＋RBAC 已 apply |
| 0.28 manifest apply | ⏸ 待處理 | Lab 撤銷；且 static pod 需先建 image（無 func main） |
| 1.26 真實 boto3 部署 | ⏸ 待處理（部分證據保留） | RunInstances/CreateSG/CreateTags 權限已驗證；IAM 建角 implicitDeny |
| 1.27a 登錄表持久化部署 | ⏸ 待處理 | S3 denied；`registry.py` 僅記憶體版 |

## 1.27：真 SSM 端到端（✅ 撤銷前實測）

**修正 `node-broker/node_broker/token.py`（`deliver()` 的 SSM commands，兩處真缺陷）：**

1. **dash 語法**：`AWS-RunShellScript` 在 Ubuntu 節點以 `/bin/sh`（dash）執行，
   原写法 `<<<` here-string 是 bash 語法 → 實測拋
   `Syntax error: redirection unexpected`，token 从未寫入（E2E v1 失敗軌跡：
   節上只剩 `['active']`）。改用 POSIX 相容
   `printf '%s\n' '<secret>' > /etc/rke2/token-file && chmod 600 …`。
2. **目錄不存在**：實測 Worker 節點上 `/etc/rke2` 不存在（RKE2 組態在
   `/etc/rancher/rke2`），直接寫檔拋
   `cannot create /etc/rke2/token-file: Directory nonexistent`（E2E v3）。
   前置 `mkdir -p /etc/rke2 &&`。

**E2E v4 全通輸出（instance `i-0e7dea754142475b3`，worker-3）：**

```
72 passed in 0.41s                                    # node-broker 回歸
[1] deliver command_id: d4f9a3a7-61a4-45c1-b89f-9c54a43858b1
[2] deliver 狀態: Success
[3] 節上驗證: Success ['kubernetes-the-safe-word.0002', '600', 'active']
[4] PASS: token-file==secret、perm 600、rke2-agent active
[5] 撤銷後交付被拒: TokenExpiredError
[6] 清理: CLEANED（token-file 已刪）
[7] tags 還原: ['project', 'Name', 'role']（實測前加標 tenant=t-ua6-probe，測後還原）
```

DoD 對照：`rke2 token create --ttl 15m` 语义（900s 上限 client-side 強制）、
經 SSM Run Command 交付、Node 出現後立即撤銷、過期拒交付——**全部真環境驗證**。

## 1.36a：registry 覆蓋（✅ 公開部分 PASS）

新增 `image-importer/scripts/registry_coverage_e2e.py`（真 gcrane v0.20.7，無 mock）：

```
docker.io          digest=sha256:8c1bdbe92e92…；pull OK
mcr.microsoft.com  digest=sha256:92c7f9c92844…；pull OK
ghcr.io            digest=sha256:a9650a150602…；pull OK
nvcr.io            digest=sha256:72d016011185…；只解析 digest（映像過大不下載）
私有 Docker Hub     待處理：需要租戶提供 PAT
私有 GHCR          待處理：需要租戶提供 PAT
自架 registry＋自簽 CA  已由 selfsigned_registry_smoke.py 覆蓋（PASS）
公開 registry 成功解析：4/4 → RESULT: PASS
```

- **MCR**：KH 工作包已覆蓋＋本腳本再次真 pull OK。
- **自簽 CA＋自架 registry**：`scripts/selfsigned_registry_smoke.py` 實測
  `WITH CA → ok=True rc=0`／`NO CA → ok=False x509=True`（需 `crane`；
  以 `~/.hermes/profiles/mian/cache/scratch/ua6bin/crane` shim 指向 gcrane，
  僅本機 scratch、未改 repo）。
- **私有 Docker Hub／私有 GHCR**：無凭據（ECR 13 repo 全為公開 mirror／租戶路徑；
  集群無相關 pull secret）→ **待處理**（不猜密码）。
- **Kata Job 內執行 crane**：先前 Lab 中斷，本輪 Lab 已撤銷 → **待處理**。

## 1.57↔1.36：聯動真測（✅ 撤銷前實測）

新增 `image-importer/scripts/linkage_real_e2e.py`：
demo-stack.json（1.57 fixture）→ 真 digest 解析 → `ImportPlanner.plan_many()`
→ `CraneExecutor` 真執行 pull：

```
[1] demo-stack.json 抽出映像：['nginx:1.27', 'postgres:16']
[2] 真 digest 解析：nginx:1.27 → sha256:6784fb0834aa…；postgres:16 → sha256:a58e0deb74f7…
[3] ImportPlanner 規劃：2 條命令、去重跳过 0 筆
[4] [OK] rc=0 nginx   (72,402,432 bytes)
    [OK] rc=0 postgres (175,475,200 bytes)
RESULT: PASS
```

1.57 列「1.36 解析匯入聯動實測未做」缺口已補（真 digest、真 SSRF 守衛路徑、
真 pull 產物验证）。

## 1.37：派送決策引擎 G4（✅ 程式層完成）

WORKPKG-ND 判定「G4 ResourceQuota 未接入 bridge 屬后续工程項」。
本輪以**僅新增檔案**方式補上（不改 engine.py／matrix.py／cluster_bridge.py／既有測試）：

- **新增 `dispatch-engine/quota_bridge.py`**：
  - `check_plan()`：用 `matrix.check_resources()`／`image_over_plan_limit()`
    檢查 starter／standard／pro 配額，違規 fail-closed；映像超限只標記不封鎖
    （架構規則：超限→專屬節點，engine 已路由）。
  - `namespace_quota()`：可注入 runner 讀取命名空间实际 ResourceQuota
    （subprocess kubectl 路徑，免 kubernetes 函式庫，与 cluster_bridge 一致）。
  - `dispatch_with_quota()`：包装 `cluster_bridge.dispatch`，配額違規時
    `blocked=True` 且**不呼叫**底層派送；通過時委派並附 `quota` 欄位。
- **新增 `dispatch-engine/test_quota_bridge.py`**：13 個測試（配額違規／通過／
  超限標記／未知方案 KeyError／namespace quota 解析／fail-closed 斷言／
  gap 传递／to_dict roundtrip）。

**實測**：`python3 -m pytest -q` → **73 passed**（原 60＋新 13，零回归）。
真集群 apply 验证需等 Lab 恢复（quota_bridge 為純邏輯＋注入式，單測已覆蓋）。

## 2.1a：備份下載 E2E（✅ 撤銷前實測）

- **RBAC manifest 已 apply**（撤銷前）：`tenant-backup-rbac.yaml` →
  SA／Role／RoleBinding created（ns `velero`）；`kubectl auth can-i --as
  system:serviceaccount:velero:tenant-backup-api` 五項 yes。
- **新增 3 檔**（僅新增，未改 `download.py`／既有測試）：
  - `tenant-backup-api/tenant_backup_api/presign_boto.py`（真 boto3 presign）
  - `tenant-backup-api/tests/test_presign_boto.py`
  - `tenant-backup-api/scripts/download_e2e.py`
- **真 E2E 輸出**：

```
[1] list hwyuan-velero-175827184138/backups/bs-demo-backup/ -> 3 keys
[2] presign 3 grants (ttl=300s, one_time=True)
[3] GET …itemoperations.json.gz -> HTTP 200, 27 bytes    OK
[3] GET …logs.gz               -> HTTP 200, 9326 bytes  OK
[3] GET …podvolumebackups.json.gz -> HTTP 200, 29 bytes OK
[4] 越 prefix 鍵拒绝 OK: 'secrets/other-tenant.json'
RESULT: PASS
```

- 剩餘：計費依賴 1.44 OpenCost（未開始）→ 待處理（非本包範圍）。

## 0.28：node-attestor manifest apply（⏸ 待處理）

- **阻塞 1（環境）**：Lab session 撤銷（`voc-cancel-cred` explicit deny），
  SSM tunnel 无法建立 → kubectl 不通。嘗試 3 次（apply、tunnel start、
  awslab-sync 後重測）均失败 → 依規則標待處理。
- **阻塞 2（代码，即使 Lab 恢復仍存在）**：
  - `manifests/node-attestor.yaml` L59 image 為佔位符
    `<ECRRegistry>/hwyuan/node-attestor:<tag>`，需先建 image 並 push ECR
    （ECR 亦 denied）；`AWS_REGION=ap-northeast-1` 与 Lab（us-west-2）不符。
  - `node-attestor/` **無 `func main`**（僅 attestor.go／aws_client.go 與測試），
    无 Dockerfile → 无從建像。
  - us-west-2 **0 個 ASG** → `pool=control` 的 ASG／LT／AMI 比對必然
    「不符→保留 taint＋告警」。
- **Lab 恢復後可執行**（指令已備妥）：
  RBAC 三件（ServiceAccount／ClusterRole／ClusterRoleBinding）可先单独 apply：
  `python3 -c "import yaml,subprocess; docs=list(yaml.safe_load_all(open('manifests/node-attestor.yaml'))); rbac=[d for d in docs if d and d.get('kind') in ('ServiceAccount','ClusterRole','ClusterRoleBinding')]; subprocess.run(['kubectl','apply','-f','-'],input=yaml.safe_dump_all(rbac))"`
  （本輪已 actually 実行過此切割邏輯，物件清单正確：
  `['ServiceAccount','ClusterRole','ClusterRoleBinding','Pod']`，仅因 tunnel
  不通而 apply 失败。）static pod 部分需先補 `func main`＋Dockerfile＋真 image。

## 1.26：真實 boto3 部署（⏸ 待處理，部分證據保留）

**撤銷前已驗證的權限證據（真dry-run／真套用）：**
- `ec2:RunInstances --dry-run` → DryRunOperation ✅（权限可用）
- `ec2:CreateSecurityGroup --dry-run` → DryRunOperation ✅
- `ec2:CreateTags` → **真实套用成功**（worker-3 加標 `tenant=t-ua6-probe`，
  測後還原）✅
- `iam:simulate-principal-policy` → `InvalidInput: Invalid ARN`（不適用本環境）
- `iam:CreateRole` → implicitDeny ❌（無法建 `tenant-<租戶>` 角色＋permissions boundary）

**待處理原因**：真实部署（建角色→建实例→join）需 IAM 建角权限（implicitDeny）
＋ Lab session（已撤銷）。`ec2.py`／`iam.py` 為純 mock 的事實未變；
權限探測脚本可於 Lab 恢復後重跑（本輪指令備於此）。

## 1.27a：登錄表持久化（⏸ 待處理）

- `node_broker/registry.py` 僅記憶體版 `RegistrationRegistry`
  （`broker.py:87/106` 為可注入插槽——介面已就緒）。
- 真持久化需 `s3://hwyuan-node-broker/registrations.json`：bucket 不存在
  ＋ S3 現在 denied → **待處理**。Lab 恢復後：建 bucket（或确认命名）→
  写 `S3RegistrationStore`（注入式，不改既有 registry.py 介面）→ 真 round-trip。

## 驗證匯總（2026-12-17 本輪實測）

| 套件 | 結果 |
|---|---|
| node-broker | **72 passed** |
| image-importer | **109 passed** |
| dispatch-engine | **73 passed**（60 原有＋13 新 quota_bridge） |
| tenant-backup-api | 59 passed, 2 skipped（系統 python；venv 路徑本轮未復現，先前 venv 實測 69 passed） |
| Go（compose-converter／node-attestor） | **ok**（47 測試基线 maintained） |
| linkage_real_e2e.py | **RESULT: PASS**（撤銷前） |
| registry_coverage_e2e.py | **RESULT: PASS**（4/4 公開，撤銷前） |
| selfsigned_registry_smoke.py | **PASS**（撤銷前） |
| download_e2e.py（2.1a） | **RESULT: PASS**（撤銷前） |
| kubectl apply node-attestor RBAC | **失敗 3 次**（Lab 撤銷）→ 待處理 |

## 本輪改動檔案清单

**修改（1）**：
- `node-broker/node_broker/token.py`（deliver() SSM commands：mkdir -p＋printf，
  附 WORKPKG-UA6 修正注釋）

**新增（6）**：
- `image-importer/scripts/linkage_real_e2e.py`
- `image-importer/scripts/registry_coverage_e2e.py`
- `dispatch-engine/quota_bridge.py`
- `dispatch-engine/test_quota_bridge.py`
- `tenant-backup-api/tenant_backup_api/presign_boto.py`
- `tenant-backup-api/tests/test_presign_boto.py`
- `tenant-backup-api/scripts/download_e2e.py`
- `docs/WORKPKG-UA6.md`（本檔）

**未動**：STATUS-MATRIX.md、engine.py、matrix.py、cluster_bridge.py、
download.py、既有測試、backend、任何金鑰。無檔案删除／搬移。

## 待處理汇总（需 Lab session 重啟或外部条件）

1. 0.28：manifest RBAC apply＋static pod（需先補 func main／Dockerfile／真 image）
2. 1.26：IAM 建角（implicitDeny）＋真实部署
3. 1.27a：S3 登錄表持久化＋部署
4. 1.36a：私有 Docker Hub／私有 GHCR（需租戶 PAT）；Kata Job 內 crane
5. 2.1a：計費（依賴 1.44 OpenCost）
6. 1.37：G1 Argo git 源（repo 非 git，環境）；quota_bridge 真集群 apply 验证