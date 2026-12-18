# WORKPKG-DC1：app.image_unavailable（buildkit 鏡像失敗）完整錯誤、根因、修復與驗證

日期：2026-12-18（Asia/Taipei）
範圍：build-system/ecr-push-auth secret、buildkitd、hwyuan-portal backend（唯讀診斷）、audit_logs／build_jobs
環境：KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml、AWS_PROFILE=hwyuan、ECR `175827184138.dkr.ecr.us-west-2.amazonaws.com`（us-west-2）

## 1. 事件與完整錯誤（UI 看到的是被截斷的開頭，真正死因在結尾）

使用者事件（2026-12-17 19:42–19:44 UTC，tenant `9d7f21a063c648f791541c4bb8ea541e`）：

| UTC 時間 | app | audit action |
|---|---|---|
| 19:42:54 → 19:43:02 | nextcloud（`6d3ed84a8532…`，subdomain `…-3`） | app.create → app.update → **app.image_unavailable** |
| 19:43:52 → 19:44:14 | nginx（`be3ab7083695…`，subdomain `…-5`） | app.create → app.update → **app.image_unavailable** |
| 19:46:25 → 19:46:48 | ubuntu2（`4d1d7587fc4c…`） | app.create → app.update → **app.image_unavailable** |

三筆 audit detail 都是 **376 字元**、內容相同結構（以 nextcloud 為例，完整存檔文字）：

```
{"error": "buildkit 鏡像失敗（rc=1）：#1 [internal] load build definition from Dockerfile
#1 transferring dockerfile: 153B done
#1 DONE 0.0s

#2 [internal] load metadata for registry-1.docker.io/library/nextcloud@sha256:b36d9b6662ca6fe7b813b0e557787e5c080e8ab2c910f6352b1f27fd055b4639
#2 DONE 0.8s

#3 [internal] load .dockerignore
#3 tra
```

**UI 截斷點**：`backend/app/services/image_mirror.py:165`

```python
f"buildkit 鏡像失敗（rc={rc}）：{(err or out).strip()[:300]}"
```

buildkit 的輸出是「前置 load 步驟在前、真正失敗在結尾」，`[:300]` 只留到 `#3 [internal] load .dockerignore` 的中間——**真正的 push 錯誤完全沒進 DB／UI**。這是本次「錯誤看不懂」的直接原因（可觀測性缺陷，见 §5）。

**完整錯誤**在 buildkitd pod logs（`kubectl logs -n build-system buildkitd-58f5f59d89-4lgvp`），19:43–19:49Z 共 **53 筆** `denied`：

```
time="2026-12-17T19:43:02Z" level=error msg="/moby.buildkit.v1.Control/Solve returned error:
rpc error: code = Unknown desc = failed to push
175827184138.dkr.ecr.us-west-2.amazonaws.com/docker-hub/library-nextcloud:latest:
denied: Your authorization token has expired. Reauthenticate and try again."
```

nginx（`docker-hub/library-nginx:latest`，19:44:14Z）、ubuntu（`docker-hub/library-ubuntu:latest`，19:49:10Z 起）同型錯誤。

## 2. 根因鏈

### 直接根因：buildkitd 的 ECR push 憑證過期

- buildkitd 推送認證＝pod 挂载的 `DOCKER_CONFIG=/docker-config` ← secret **`build-system/ecr-push-auth`**（`kubernetes.io/dockerconfigjson`）。
- 该 secret `creationTimestamp: 2026-12-17T04:03:59Z`，managedFields 顯示最後一次 `kubectl-patch` 更新 token 在 **`2026-12-17T07:31:49Z`**。
- ECR `get-login-password` token 效期 **12 小時** → 07:31:49Z + 12h = **19:31:49Z 過期**。
- 第一個过期後的 push 失敗正好是 **19:43:02Z**（nextcloud）。時序完全吻合。
- 「之前有成功過」也吻合：18:04Z 的 build job 仍成功（digest `sha256:2b62b88e…`），因為還在效期內。

### 系統性根因：沒有任何機制自動刷新 ecr-push-auth

- `hwyuan-portal/ecr-secret-refresh` cronjob（`0 */6 * * *`，ArgoCD `platform-ecr-secret-refresh` 管理）**只刷新 `hwyuan-portal/ecr-pull`**（脚本內 `NS=hwyuan-portal`、PATCH `${NS}/secrets/ecr-pull`）。
- 全集群**沒有任何 cronjob／controller 刷新 `build-system/ecr-push-auth`**（只有手動 pod `ecr-refresh-cb1-manual-xfw6v` 與本次人工修）。
- `buildkit_executor.py` 文件字串宣稱「推送认证由 … ecr-push-auth secret，**ecr-secret-refresh cronjob 持續刷新**」——**與事實不符**（文件-vs-realidade 缺口）。
- 結論：buildkit push 憑證只能靠手動刷新；每 >12 小時必然復發一次 `image_unavailable`，與官方映像無關。

### 已排除的可能性

| 假設 | 證據 | 結論 |
|---|---|---|
| buildkitd 磁碟/cache 滿 | `buildkit-state` emptyDir 57.1G 只用 31.0G（54%，剩 26.1G）；節點 `DiskPressure=False` | 排除 |
| dockerignore／FROM 拉不到 | log 顯示 `#2 load metadata … DONE 0.8s`（Docker Hub metadata 載入成功），失敗點在最後 push/export 階段 | 排除 |
| ECR repo 不存在 | 那是 CT1 已修的問題（`tenants/<ns>/<image>` push 前未預建 repo）；本次失敗 repo 是既有的 `docker-hub/library-*`，錯誤是 auth denied 而非 repo missing | 排除 |
| 官方映像本身壞掉 | 同一個 nginx digest（`sha256:8b04849d…`）修復後前後的 mirror 事件都成功 | 排除 |
| buildkitd 進程快取舊憑證 | 更新 secret 後 pod **未重啟**即 hot-mount 生效、push 立即成功 | 排除（不需要 restart） |

### 中間插曲：19:51–19:58Z 的 `400 Bad Request`（修復過程造成，已排除）

第一次更新 secret 時，`--docker-password` 的值被 agent 工具層的憑證遮罩机制替换成字面 `***`（3 字元）寫進 secret → ECR 對 HEAD blob 回 `400 Bad Request`（log 19:51:55／19:55:26／19:56:02／19:58:41Z，含一次真實 build job `da296d31…` 失败）。最終改用 **Python 行程內 temp file + `kubectl replace`**（避開命令列遮罩）寫入正確 token 後解決。教訓：更新含 token 的 secret 不可經由 shell 命令列帶入。

## 3. 修復內容（集群側，無程式碼變更）

1. **更新 `build-system/ecr-push-auth`**（~19:59 UTC）：以 fresh `aws ecr get-login-password`（2132 字元 token）經 temp file `kubectl replace` 寫入，維持 `dockerconfigjson` 類型；buildkitd pod 直接 hot-mount 生效，**無需重啟**。
2. **撤銷多餘的 rollout restart**：曾尝试 `kubectl rollout restart deploy/buildkitd`，新 pod 因 pin 节点 `ip-172-31-6-23` CPU 不足（requests 86%）卡 Pending；已 `kubectl rollout undo` 回到原 RS `buildkitd-58f5f59d89`（1/1 Running），ArgoCD `platform-buildkit` 恢复 **Synced/Healthy**（無 drift）。
3. **清理測試資源**：刪除驗證用 ECR repo `dc1-verify`（已確認 `RepositoryNotFoundException`）。

## 4. 驗證（全部通過）

1. **手動真實鏡像 build**（buildkitd pod 內 `buildctl`，走與production 完全相同的 mirror 路徑）：
   - `FROM registry-1.docker.io/library/nginx@sha256:54404a4f…` → push `…/docker-hub/library-nginx:latest`
   - **成功**，`meta.json` digest `sha256:8b04849d374c6b1e903197b509a5b04fd6d752900bbf6f0566ea8f975c95e87a`。
2. **平台自動重試成功**：`app_deploy_sync` 迴圈在 **20:00:22–24 UTC** 自動產生三筆 `app.image_mirrored`（nextcloud `sha256:9dc66912…`、nginx `sha256:8b04849d…`（與手動 push 一致）、ubuntu2 `sha256:4a7f5e87…`），`apps.image` 已回填 ECR digest 參照。
3. **stack 路徑也恢复**：20:03:46 的 `stack.create my-stack` → 三筆 `stack.image_mirrored` 成功。
4. **無新失敗**：19:50 UTC 之後 `audit_logs` 无任何 `app.image_unavailable`；buildkitd log 19:58:41Z 後無新 error。
5. 注意：三個 app 目前仍 `ERROR`＋`deploy_stalled`，但那是 **pod Pending/Unschedulable（KVM/kata 節點容量）** 的排程問題（CW1 已知、另案處理），與映像／buildkit 無關；image 階段已全數通過。

## 5. 遗留風險與建議（屬較大變更，本包未做）

1. **token 再次過期倒數**：本次寫入的 token 签发於 ~20:00 UTC，**約 2026-12-18 08:00 UTC（16:00 CST）過期**。在自動刷新補上之前，屆時 will 復發。
   建議（gitops 变更）：extend `platform/ecr-secret-refresh/cronjob.yaml` —— 脚本增加對 `build-system/ecr-push-auth` 的 PATCH/POST，並在 `build-system` ns 加對應 Role/RoleBinding（service account `ecr-secret-refresh`）；或改为 backend 端週期性以 LabRole 刷新（backend 已有 boto3/ECR 权限）。
2. **錯誤截斷**：`image_mirror.py:165` 的 `[:300]` 把死因（結尾的 push 錯誤）切掉。建議保留tail（`[-400:]`）或 grep 抽出 `failed to push`／`ERROR:` 行存入 audit detail；`apps.py:392`（`[:500]`）同理。需要 rebuild backend image，另案。
3. **文件不實**：`buildkit_executor.py` docstring 宣稱 ecr-secret-refresh cronjob 會刷新 ecr-push-auth，實情不然；修正文件或在 §5.1 實作後使文件成真。
4. buildkitd 曾在 18:25:19Z 以 exit 255/Unknown 重啟過（本次事件前、與 token 過期無關），可另行观察。

## 6. 變更清單

- **集群**：`build-system/ecr-push-auth` secret 内容更新（token 刷新）；`build-system` deploy `buildkitd` rollout undo（回到原 RS，無 drift）；刪除 ECR repo `dc1-verify`。
- **程式碼／gitops**：無修改。
- **文件**：新增 `docs/WORKPKG-DC1.md`（本檔，未 commit）。
