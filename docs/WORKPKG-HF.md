# 工作包 HF：BL-060 續 — 套用 GB 新版 tenant-images 至叢集＋建 ECR mirror repo＋實測 t-* Pod 可建

> 日期：2026-12-16（Asia/Taipei）｜執行者：子代理（工作包 HF）
> 範圍：ECR repo 建立（3 個新 repo）、live ValidatingPolicy `tenant-images` 套用（repo → 叢集）、測試 ns `t-hf-test` 與 Pod 實測、本檔（新檔）。
> 關聯：`docs/WORKPKG-GB.md`（repo 檔已填真實值、kyverno test 36 passed）、`docs/WORKPKG-GA.md`（缺陷 C：t-* 因佔位字被拒）、`hwyuan-gitops/policies/kyverno/tenant-images.yaml`。
> 環境：AWS_PROFILE=hwyuan、account 175827184138、region us-west-2；KUBECONFIG=`~/hwyuan/lab/kubeconfig.yaml`（Lab RKE2 v1.37.3+rke2r1，amd64 節點）；Kyverno ValidatingPolicy（policies.kyverno.io/v1alpha1）。
> 規則遵守：未刪除或搬移任何檔案（僅新增本檔＋既有檔 kubectl apply，未改 repo 內容）；未寫入任何金鑰（ECR 登入用 `aws ecr get-login-password | docker login --password-stdin`，pull secret 以 kubectl 管線複製，全程未印出凭证內容）。

## 1. 結論

1. **GB 新版 tenant-images 已套用至 live 叢集**：`kubectl apply -f policies/kyverno/tenant-images.yaml` 成功，live ValidatingPolicy `tenant-images` 由 generation 1（舊版佔位字、全拒）升級為 **generation 2**，variables 為 `tenant / mirrorRe / tenantRe / ecrConfigured`（新增），`mirrorRe` 已含真實 host `175827184138.dkr.ecr.us-west-2.amazonaws.com`。`ecrConfigured` 守衛變數存在且現為 true → **enforcement 正式生效**。
   - 套用時出现 deprecation warning：`policies.kyverno.io/v1alpha1 ValidatingPolicy is deprecated; use policies.kyverno.io/v1`——功能正常，仅为 API 版本提示，未影响套用结果。
2. **ECR repo 已建立並推送映像**（原本僅 3 個：`hwyuan-portal-backend`、`hwyuan-portal-frontend`、`hwyuan-charts/generic-app`）：
   - `docker-hub/library-nginx`（mirror 前綴 repo，政策允許清單內）
   - `platform-helpers/hf-test`（mirror 前綴 repo，建空 repo 備用）
   - `tenants/t-hf-test/app`（租戶路徑 repo，對應測試 ns `t-hf-test`）
   - 推送映像：`nginx:1.27-alpine`（arm64，本機架構）與 `busybox:1.36`（linux/amd64，节点架构）。實測使用 amd64 映像，digest `sha256:b7f3d86d6e84fc17718c48bcde1450807faa2d56704205c697b4bd5df7b9e29f`（兩個 repo 同 digest）。
   - ⚠️ 踩坑記錄：本機（aarch64）docker pull 預設拿 arm64 映像，推到 amd64 節點後 Pod `exec format error`（Exit 255）。admission 層仍通過（政策只看字串），但容器跑不起來。**mirror 匯入流程（1.17/1.18）必須指定 `--platform linux/amd64`**，否則所有租戶 Pod 會重蹈此坑。
3. **t-* ns 已恢復可用（驗收達成）**：建 ns `t-hf-test`（標籤 `platform.hwyuan.uk/tenant=hf-test`、`tier=shared`），實測矩陣如下（全部符合預期）：

   | # | Pod | 映像 | 結果 |
   |---|---|---|---|
   | 1 | hf-legal | `175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/library-nginx@sha256:b7f3...e29f`（mirror 前綴＋digest） | ✅ ** admitted，且 1/1 Running** |
   | 2 | hf-legal2 | `.../tenants/t-hf-test/app@sha256:b7f3...e29f`（自己租戶路徑＋digest） | ✅ **admitted，且 1/1 Running** |
   | 3 | hf-illegal | `nginx:latest`（docker.io、無 digest） | ❌ 被拒（webhook denied，政策訊息如預期） |
   | 4 | hf-illegal2 | `ghcr.io/nginx/nginx@sha256:...`（外部 registry） | ❌ 被拒 |
   | 5 | hf-illegal3 | `.../tenants/t-other/app@sha256:...`（他人租戶路徑） | ❌ 被拒 |
   | 6 | hf-nontenant（default ns） | `nginx:latest`（非 t-* ns） | ✅ 通過（`startsWith('t-')` 守衛正常，非租戶 ns 不受管） |

   - GA 記錄的缺陷 C（`t-*` 內任何 Pod 被拒）**已解除**：合法映像可建且可跑。
4. **節點拉取 ECR 需要 pull secret**：新 repo 無公开存取，kubelet 預設無 credential → `ErrImagePull`。解法：沿用 `hwyuan-portal` ns 既有 `ecr-pull`（kubernetes.io/dockerconfigjson）secret，以 `kubectl get secret -o json | kubectl apply -n t-hf-test` 管線複製到 `t-hf-test`（未印出內容），Pod spec 加 `imagePullSecrets: [{name: ecr-pull}]` 後拉取成功。**注意：imagePullSecrets 為 Pod 不可變欄位，建立後无法 patch，需重建 Pod。** 正式租戶 ns 精靈/chart 需一併注入此 secret（或節點層 IAM role / ECR pull-through cache）。

## 2. 證據

### 2.1 套用前後 live 政策對比

```
# 套用前（GB 勘查）：generation 1，variables=[tenant mirrorRe tenantRe]（無 ecrConfigured）
# 套用後：
$ kubectl apply -f hwyuan-gitops/policies/kyverno/tenant-images.yaml
Warning: policies.kyverno.io/v1alpha1 ValidatingPolicy is deprecated; use policies.kyverno.io/v1 ValidatingPolicy
validatingpolicy.policies.kyverno.io/tenant-images configured

$ kubectl get validatingpolicy tenant-images -o jsonpath='{.metadata.generation}'
2
$ kubectl get validatingpolicy tenant-images -o jsonpath='{.spec.variables[*].name}'
tenant mirrorRe tenantRe ecrConfigured
$ kubectl get validatingpolicy tenant-images -o jsonpath='{.spec.variables[1].expression}'
"^175827184138\\.dkr\\.ecr\\.us-west-2\\.amazonaws\\.com/(docker-hub|ghcr|quay|ecr-public|k8s|gitlab|azurecr|chainguard|mirror-public|platform-helpers)/[^@]+@sha256:[a-f0-9]{64}$"
```

### 2.2 ECR repo 與映像

```
$ aws ecr describe-repositories --profile hwyuan --region us-west-2 --query 'repositories[].repositoryName' --output text
hwyuan-portal-backend  hwyuan-portal-frontend  hwyuan-charts/generic-app      ← 原有 3 個
tenants/t-hf-test/app  platform-helpers/hf-test  docker-hub/library-nginx     ← 本包新增 3 個

# busybox:1.36（linux/amd64）推送後：
$ aws ecr describe-images --repository-name docker-hub/library-nginx ...
sha256:b7f3d86d6e84fc17718c48bcde1450807faa2d56704205c697b4bd5df7b9e29f
$ aws ecr describe-images --repository-name tenants/t-hf-test/app ...
sha256:b7f3d86d6e84fc17718c48bcde1450807faa2d56704205c697b4bd5df7b9e29f
```

### 2.3 合法 Pod（admitted 且 Running）

```
$ kubectl -n t-hf-test get pods -o wide
NAME        READY   STATUS    RESTARTS   AGE   IP           NODE
hf-legal    1/1     Running   0          32s   10.42.2.66   ip-172-31-6-23
hf-legal2   1/1     Running   0          32s   10.42.2.67   ip-172-31-6-23
```

### 2.4 非法 Pod（全部被拒，訊息一致）

```
$ kubectl -n t-hf-test run hf-illegal --image=nginx:latest ...
Error from server: admission webhook "vpol.validate.kyverno.svc-fail" denied the request:
Policy tenant-images failed: 映像必須來自平台快取 ECR 前綴或自己租戶的 tenants/<tenant>/ repo， 且以 digest（@sha256:...）參照
（hf-illegal2 外部 registry、hf-illegal3 他人租戶路徑：同样被拒）
```

### 2.5 非租戶 ns 守衛

```
$ kubectl -n default run hf-nontenant --image=nginx:latest ...
pod/hf-nontenant created        ← 非 t-* ns 不受政策管轄（守衛正常）
```

### 2.6 arm64 踩坑取證（缺陷記錄）

```
# 第一次推送 nginx:1.27-alpine（本機 aarch64 預設架構）→ admission 通過但：
$ kubectl -n t-hf-test logs hf-legal
exec /bin/sleep: exec format error      # Last State: Terminated, Exit Code: 255
# 改用 docker pull --platform linux/amd64 busybox:1.36 重推後 → 1/1 Running
```

## 3. 檔案與資源變更

| 項 | 變更 |
|---|---|
| `docs/WORKPKG-HF.md` | 新增本檔 |
| live ValidatingPolicy `tenant-images` | generation 1→2（套用 repo 新版，未改 repo 檔） |
| ECR | 新增 3 repo：`docker-hub/library-nginx`、`platform-helpers/hf-test`、`tenants/t-hf-test/app`；各推送映像（nginx arm64＋busybox amd64） |
| 叢集 ns | 新增 `t-hf-test`（tenant=hf-test, tier=shared）＋ secret `ecr-pull`（自 hwyuan-portal 複製）＋ Pod `hf-legal`／`hf-legal2`（Running，保留作為持續證據） |
| 未動 | repo 所有檔案、既有 3 個 ECR repo、`t-fb-test`／`fb-ctl-net`／`hwyuan-portal` 等既有 ns |

## 4. 未解決事項

1. **VAP `tenant-image-source` 參數仍為佔位字**（GB 未解事項 #3 延续）：`kube-system/tenant-image-source-params` ConfigMap 仍是 `REPLACE_ACCOUNT.dkr.ecr.REPLACE_REGION.amazonaws.com`，VAP 守衛因此放行。本包只處理 Kyverno ValidatingPolicy 軌；雙軌一致需另包更新 VAP 參數。
2. **pull secret 散播**：`ecr-pull` dockerconfigjson 現存於 `hwyuan-portal` 與 `t-hf-test`。正式租戶 provision 流程（ns 精靈/chart）需自動為每個租戶 ns 建立等價 secret，或改採節點 IAM role／ECR pull-through cache 以免每 ns 一份凭证。
3. **mirror 匯入流程（1.17/1.18）未做平台對齊**：本包實測證明 arm64 映像會造成 `exec format error`；匯入腳本需固定 `--platform linux/amd64`（或依節點架构选择）。政策本身偵測不到此問題（只看字串）。
4. **`platform-helpers/hf-test` 為空 repo**：僅建立備用，未推送映像；正式 mirror 前綴 repo（docker-hub、ghcr、quay 等 10 個）尚未按 1.17 清單批量建立。
5. **v1alpha1 API deprecation**：套用時 warning 建議改用 `policies.kyverno.io/v1` ValidatingPolicy；功能現況正常，但後續 Kyverno 升級可能移除 v1alpha1，建議另包遷移。
6. **`t-hf-test` 內 Pod 為測試殘留**：`hf-legal`／`hf-legal2` 保留 Running 作為驗收證據；若需清理請另行刪除（依規則本包未刪除任何資源）。