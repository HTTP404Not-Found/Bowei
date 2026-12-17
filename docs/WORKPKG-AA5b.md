# WORKPKG-AA5b：2.7 BuildKit 最小實作（buildkitd→真 build→推 ECR→digest）

> 日期：2026-12-17｜包 AA5b（AA5 因 repetition loop 失敗後的小範圍重派）
> 範圍：確認 buildkitd 工作負載→用其跑一次真 build（FROM busybox；echo hi → /out.txt）→推 ECR→返回 digest→內容驗證。
> 環境：KUBECONFIG=`lab/kubeconfig.yaml`；AWS_PROFILE=hwyuan（Lab session 13:26 到期前完成，未遇 ExpiredToken）。
> 限制遵守：不改 STATUS-MATRIX.md；仅新增本檔＋集群側資源。

## 一、集群_survey（做之前）

| 檢查項 | 結果 |
|---|---|
| buildkit 相關工作負載 | ✅ **已存在**（AA5 前一轮所建，label `part-of: aa5-buildkit`）：ns `build-system`，Deployment `buildkitd`（1/1 Running）＋Service `buildkitd`（ClusterIP 10.43.164.248:1234） |
| Pod 規格 | `moby/buildkit:v0.35.2`，`buildkitd --addr=tcp://0.0.0.0:1234`，**`runtimeClassName: kata`**（符合 2.7 DoD「BuildKit 在 Kata 內建置」）、`privileged: true`、nodeSelector `ip-172-31-6-23`、memory 256Mi–1Gi |
| Registry 憑據 | Secret `ecr-push-auth`（build-system ns）以 `DOCKER_CONFIG=/docker-config` 掛入（read-only），內含 `175827184138.dkr.ecr.us-west-2.amazonaws.com` 的 username/password/auth；建立時間 2026-12-17T04:03:59Z（ECR token 12h 有效，本輪推送時仍有效） |
| buildctl | Pod 內 `/usr/bin/buildctl` v0.35.2 可用；`/run/buildkit` socket 存在 |
| ECR 倉庫 | 已有 `hwyuan-portal-backend`、`hwyuan-charts/generic-app`、`tenants/t-hf-test/app`；**無** 2.7 測試用倉庫→本包新建 `aa5-buildkit-test` |

**結論：无需另起 buildkitd**（任務步驟 1 的「沒有就起一個」條件不成立）；直接沿用既有 deployment 驗證。

## 二、build_runner.py 現況（步驟 2  surveyed）

`hwyuan-portal/backend/app/services/build_runner.py`（72 行，WORKPKG-NZ 產出）為 **runner 骨架＋注入 seam**：

- `BuildExecutor` Protocol：`__call__(job) -> str`，回傳必須為 `sha256:<hex>`，無效即失敗（不偽造 digest）。
- `make_build_runner(executor)`：BUILDING→PUSHING→SUCCEEDED 狀態推進＋`image_digest`／`finished_at` 寫入；executor 未接線時 fail-loud `RuntimeError`。
- `image_repo_path(job, tenant_namespace, registry)`：組 `<registry>/tenants/<tenant>/<image>` 路徑（DoD 的 `tenants/<租戶>/` 慣例）。
- 設計邊界：不寫任何憑據；registry 認證由集群側（imagePullSecrets／IRSA）處理。

**接入評估**：骨架本身完備，缺口只在「真正的 executor 實作」。本包以集群側實證補上該實作的可行路徑（见下），**未改 backend 程式碼**（避免在無測試環境下動線上的 portal；executor 程式碼留給下一個整合包，設計草案見§五）。

## 三、真 build→推 ECR→digest（核心驗證，全過）

### 3.1 Build＋Push（kubectl exec 进 buildkitd pod）

```sh
# pod 內
printf 'FROM busybox\nRUN echo hi > /out.txt\n' > /tmp/ctx/Dockerfile
buildctl --addr tcp://127.0.0.1:1234 build \
  --frontend dockerfile.v0 \
  --local context=/tmp/ctx --local dockerfile=/tmp/ctx \
  --output type=image,name=175827184138.dkr.ecr.us-west-2.amazonaws.com/aa5-buildkit-test:aa5b-1,push=true \
  --metadata-file=/tmp/meta.json
```

結果（實測輸出摘要）：

- `#5 [2/2] RUN echo hi > /out.txt  DONE 0.3s` — build 成功（Kata VM 內執行）
- `#7 [auth] sharing credentials for 175827184138.dkr.ecr.us-west-2.amazonaws.com DONE` — DOCKER_CONFIG 憑據生效
- `pushing manifest ... aa5b-1@sha256:adebcd... DONE 0.2s` — push 成功
- metadata：`containerimage.digest = sha256:adebcd41dd1b4751d3e2802be98e1998e31ba1f48c8f96bdb1e6fdc3e34c87f9`（OCI manifest，amd64/linux，668 B）

### 3.2 ECR 端確認

```
aws ecr describe-images --repository-name aa5-buildkit-test --image-ids imageTag=aa5b-1
→ imageDigest: sha256:adebcd41dd1b4751d3e2802be98e1998e31ba1f48c8f96bdb1e6fdc3e34c87f9  ✅ 与 buildctl 回傳一致
```

### 3.3 映像內容驗證（echo hi → /out.txt 落地確認）

- 新建 imagePullSecret `ecr-pull-aa5b`（hwyuan-portal ns，`aws ecr get-login-password` 產生）
- Pod `aa5b-verify3`（hwyuan-portal ns）拉该映像執行 `cat /out.txt` → 輸出 **`hi`** ✅（Completed）
- 備註：第一次未帶 pull secret 的 pod 報 `no basic auth credentials`（預期行為，新倉庫無节点級憑據）；帶 secret 後正常。验证完已 delete 两个 verify pod。

## 四、改了哪些東西

**檔案**：仅新增 `docs/WORKPKG-AA5b.md`（本檔）。STATUS-MATRIX.md 未動；backend／frontend 程式碼未動。

**集群／AWS 側（新增）**：
- ECR repo `aa5-buildkit-test`（175827184138.dkr.ecr.us-west-2，含映像 `:aa5b-1`）
- Secret `ecr-pull-aa5b`（hwyuan-portal ns，docker-registry 型，ECR pull 憑據）
- 既有（AA5 前一轮建，本包未改）：`build-system/buildkitd` deployment＋service＋`ecr-push-auth` secret

**清理**：verify pods（aa5b-verify／aa5b-verify2／aa5b-verify3）已 delete。

## 五、殘留缺口與接线草案（給下一包）

2.7 DoD 尚欠「portal 內 executor 接線＋以 `tenants/<租戶>/` 路徑實建」：

1. **Executor 實作方向**（符合 build_runner seam，不动骨架）：executor 以 k8s exec（或 port-forward `build-system/buildkitd:1234`）呼叫 `buildctl build --output type=image,name=<registry>/tenants/<ns>/<image>,push=true --metadata-file=...`，讀 `containerimage.digest` 回傳。凭據走 buildkitd 已掛的 DOCKER_CONFIG（集群側），executor 不經手任何 secret（符合骨架設計邊界）。
2. **凭據續期**：`ecr-push-auth` 為 12h token，需依赖既有 `ecr-secret-refresh` cronjob（hwyuan-portal ns 已有）持续刷新，否则 push 会 401。
3. **Kata 保证**：现有 deployment 已 `runtimeClassName: kata`，满足「Kata 內建置」；若未来要 per-build 隔离，可改每 job 起 ephemeral buildkitd pod（本包未做）。
4. `tenants/<租戶>/` 路徑慣例已有 `image_repo_path()` 組路径；实际推送需确认 ECR repo 层级（`tenants/t-hf-test/app` 已存在，证明 nested repo 可行）。

## 六、验证结论

| DoD 項 | 狀態 |
|---|---|
| buildkitd 工作負載存在且可啟動 | ✅（既有，Running 1/1，Kata） |
| 真 build（FROM busybox；echo hi → /out.txt） | ✅ |
| 推 ECR | ✅（aa5-buildkit-test:aa5b-1） |
| 返回 digest | ✅ `sha256:adebcd41dd1b4751d3e2802be98e1998e31ba1f48c8f96bdb1e6fdc3e34c87f9`（buildctl metadata 與 ECR API 双向一致） |
| 內容驗證 | ✅ pod 拉映像 `cat /out.txt` → `hi` |
| build_runner executor 接入 | ⏸ 未改程式碼（骨架 seam 完備；接线草案見§五，留整合包） |

**判定：部分成功達成**（任務定义的最低标准全过；executor 程式接线为唯一残留）。
