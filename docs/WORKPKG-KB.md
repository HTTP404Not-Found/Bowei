# 工作包 KB：1.18 tenant-images live enforcement 実測（合法放／非法拒）

> 日期：2026-12-16（Asia/Taipei）｜執行者：子代理（工作包 KB）
> 範圍：live 集群實測（合法映像放行／非法映像拒擋／非租戶 ns 守衛）、本檔（新檔）
> 關聯：`docs/WORKPKG-GB.md`（repo 填真實 ECR 值）、`docs/WORKPKG-HF.md`（HF 已 apply 政策＋建 ECR repo＋初步實測）、`hwyuan-gitops/policies/kyverno/tenant-images.yaml`
> 環境：KUBECONFIG=`~/hwyuan/lab/kubeconfig.yaml`（RKE2 v1.37.3+rke2r1）；Kyverno `policies.kyverno.io/v1alpha1` ValidatingPolicy `tenant-images`；AWS profile hwyuan／account 175827184138／us-west-2。
> 規則遵守：未刪除或搬移任何檔案（僅新增本檔）；未寫入任何金鑰（ECR 登入用 `aws ecr get-login-password | docker login --password-stdin`；pull secret 以 kubectl 管線複製，全程未印出內容）。

## 1. 結論

1. **新版政策已由 HF 套用至 live 集群，本包獨立複驗確認 enforcement 生效**：
   - live ValidatingPolicy `tenant-images` 為 **generation 2**、`READY=true`，variables 為 `tenant／mirrorRe／tenantRe／ecrConfigured`，`mirrorRe` 含真實 host `175827184138.dkr.ecr.us-west-2.amazonaws.com`，`ecrConfigured` 守衛變數存在且為 true。
   - 本包未再 apply 任何政策（HF 已套用，重 apply 無必要且會 bump generation）；以独立測試 ns `t-kb-test` 實測驗證 live enforcement。
2. **實測矩陣（6 案例全部符合預期）**——建 ns `t-kb-test`（標籤 `platform.hwyuan.uk/tenant=kb-test`、`tier=shared`）、建 ECR repo `tenants/t-kb-test/app`、推送 `busybox:1.36`（`--platform linux/amd64`，digest `sha256:b7f3d86d6e84fc17718c48bcde1450807faa2d56704205c697b4bd5df7b9e29f`，與 HF 推送的同影像同 digest）：

   | # | Pod | 映像 | 結果 |
   |---|---|---|---|
   | 1 | kb-legal（t-kb-test） | `…/docker-hub/library-nginx@sha256:b7f3…e29f`（mirror 前綴＋digest） | ✅ admitted，**1/1 Running** |
   | 2 | kb-legal2（t-kb-test） | `…/tenants/t-kb-test/app@sha256:b7f3…e29f`（自己租戶路徑＋digest） | ✅ admitted，**1/1 Running** |
   | 3 | kb-illegal1 | `nginx:latest`（docker.io、無 digest） | ❌ **denied**（webhook 拒擋，政策訊息如預期） |
   | 4 | kb-illegal2 | `ghcr.io/nginx/nginx@sha256:…`（外部 registry） | ❌ **denied** |
   | 5 | kb-illegal3 | `…/tenants/t-hf-test/app@sha256:…`（他人租戶路徑） | ❌ **denied** |
   | 6 | kb-nontenant（default ns） | `nginx:latest`（非 t-* ns） | ✅ 通過（`startsWith('t-')` 守衛正常） |

3. **1.18 DoD 達成**：非允許前綴（#4 外部 registry）、無 digest（#3）、他人租戶路徑（#5）均被拒；合法映像（#1 mirror 前綴、#2 自己租戶路徑）放行且可跑。
4. **踩坑記錄（補強 HF）**：
   - `imagePullSecrets` 為 Pod 不可變欄位：先建 Pod 後 patch 加 secret 會失败；且 live 集群另有 VAP `tenant-runtimeclass-and-nodes` 會拒擋含 `nodeName` 的 patch（`租戶 Pod 不得設定 nodeName`）。**正解：建 Pod 時就在 overrides 裡放 `imagePullSecrets`**，本包 kb-legal2 即以此重建後 Running。
   - arm64/amd64 架構坑（HF 已記）：本包推送一律 `docker pull --platform linux/amd64`，Pod 直接 Running，未重蹈。

### 資源變更明細

| 項 | 變更 |
|---|---|
| `docs/WORKPKG-KB.md` | 新增本檔 |
| ECR | 新增 repo `tenants/t-kb-test/app`；推送 busybox:1.36（amd64，digest `b7f3d86d…e29f`） |
| 叢集 ns | 新增 `t-kb-test`（tenant=kb-test, tier=shared）＋ secret `ecr-pull`（自 hwyuan-portal 複製，未印出內容）＋ Pod `kb-legal`／`kb-legal2`（Running，保留作為持續證據） |
| 未動 | repo 所有檔案、live 政策（HF 已套用，未改）、既有 ns／Pod／ECR repo |

## 2. 證據

### 2.1 live 政策狀態（唯讀複驗）

```
$ kubectl get validatingpolicy tenant-images -o jsonpath='{.metadata.generation}'
2
$ kubectl get validatingpolicy tenant-images
NAME            AGE   READY
tenant-images   11h   true
$ kubectl get validatingpolicy tenant-images -o jsonpath='{.spec.variables[*].name}'
tenant mirrorRe tenantRe ecrConfigured
$ kubectl get validatingpolicy tenant-images -o jsonpath='{.spec.variables[3].expression}'
!variables.mirrorRe.contains('REPLACE_ACCOUNT') && !variables.mirrorRe.contains('REPLACE_REGION')
（mirrorRe 含真實 host；ecrConfigured 為 true → enforcement 生效）
```

### 2.2 ECR repo 與映像

```
$ aws ecr create-repository … --repository-name tenants/t-kb-test/app
175827184138.dkr.ecr.us-west-2.amazonaws.com/tenants/t-kb-test/app
$ docker pull --platform linux/amd64 busybox:1.36 && docker push …/tenants/t-kb-test/app:1.36
sha256:b7f3d86d6e84fc17718c48bcde1450807faa2d56704205c697b4bd5df7b9e29f
$ aws ecr describe-images … --repository-name tenants/t-kb-test/app
sha256:b7f3d86d6e84fc17718c48bcde1450807faa2d56704205c697b4bd5df7b9e29f
```

### 2.3 合法 Pod（admitted 且 Running）

```
$ kubectl -n t-kb-test get pods -o wide
NAME        READY   STATUS    RESTARTS   AGE   IP           NODE
kb-legal    1/1     Running   0          104s  10.42.2.155  ip-172-31-6-23
kb-legal2   1/1     Running   0          21s   10.42.2.157  ip-172-31-6-23
```

### 2.4 非法 Pod（全部被拒，訊息一致）

```
$ kubectl -n t-kb-test run kb-illegal1 --image=nginx:latest --dry-run=server
Error from server: admission webhook "vpol.validate.kyverno.svc-fail" denied the request:
Policy tenant-images failed: 映像必須來自平台快取 ECR 前綴或自己租戶的 tenants/<tenant>/ repo， 且以 digest（@sha256:...）參照
（kb-illegal2 外部 registry ghcr.io、kb-illegal3 他人租戶路徑 tenants/t-hf-test/：同样被拒）
```

### 2.5 非租戶 ns 守衛

```
$ kubectl -n default run kb-nontenant --image=nginx:latest --dry-run=server
（回傳完整 Pod JSON，未遭拒 → 非 t-* ns 不受政策管轄）
```

### 2.6 imagePullSecrets 不可變＋VAP nodeName 拒擋（踩坑取證）

```
$ kubectl -n t-kb-test patch pod kb-legal2 -p '{"spec":{"imagePullSecrets":[{"name":"ecr-pull"}]}}'
The pods "kb-legal2" is invalid: ValidatingAdmissionPolicy 'tenant-runtimeclass-and-nodes' … denied request: 租戶 Pod 不得設定 nodeName
→ 解法：delete 后以 overrides（含 imagePullSecrets）重建 → 1/1 Running
```

## 3. 未解決事項

1. **VAP `tenant-image-source` 參數仍為佔位字**（GB #3／HF #1 延续）：`kube-system/tenant-image-source-params` 仍是 `REPLACE_ACCOUNT.dkr.ecr.REPLACE_REGION.amazonaws.com`，VAP 軌守衛放行。雙軌一致需另包更新 VAP 參數為真實 host。
2. **pull secret 散播**：`ecr-pull` 現存於 `hwyuan-portal`、`t-hf-test`、`t-kb-test`。正式租戶 provision 流程需自動建立等價 secret，或改採節點 IAM role／ECR pull-through cache。
3. **mirror 前綴 repo 未齊備**（HF #4 延续）：政策允許 10 個 mirror 前綴，目前僅 `docker-hub/library-nginx` 存在；1.17 批量匯入清單尚未執行，匯入腳本需固定 `--platform linux/amd64`（本包再證）。
4. **v1alpha1 API deprecation**：live 政策仍為 `policies.kyverno.io/v1alpha1`；功能正常，建議另包遷移 `v1`。
5. **測試殘留**：`t-kb-test` 內 `kb-legal`／`kb-legal2`（Running）與 `t-hf-test` 內 `hf-legal`／`hf-legal2` 保留作為持續證據；如需清理請另行刪除。
6. **legacy kyverno.io 政策未 enforced**：集群查詢顯示 `dedicated-mutate`／`dedicated-validate`／`shared-pool-mutate`／`shared-pool-validate` 等 ClusterPolicy 因 legacy API 已被拒（`policy is not enforced: legacy kyverno.io policies are no longer supported`）——與本包 tenant-images（新 VAP 軌）無關，但屬 1.x 平台政策面的后续缺口。
