# WORKPKG-GJ：BL-073 — ecr-pull 重建 runbook 納入 docs/runbooks 並掛 INDEX

> 日期：2026-12-16（臺北時間）
> 範圍：`docs/runbooks/ecr-pull-rebuild.md`（新增）、`docs/INDEX.md`（runbooks 區與 WORKPKG 區補列）、`docs/WORKPKG-GJ.md`（本檔）。
> 限制遵守：未刪除或搬移任何檔案；未寫入任何金鑰；同一步驟失敗未達 3 次。

## 一、結論

- 已檢查 `docs/runbooks/`：既有 9 份 runbook 均無 `ecr-pull` 重建或 frontend 映像重新部署流程 → 新增正式 runbook `docs/runbooks/ecr-pull-rebuild.md`（v1.0）。
- runbook 整合 WORKPKG-DZ（secret 重建＋`ecr-secret-refresh` CronJob＋ImagePullBackOff 修復）、WORKPKG-CP（frontend 建置／推送／部署／console.hwyuan.uk 驗證）與 `lab/FRONTEND-REDEPLOY.md` 的重建步驟，含診斷、指令、驗證、回滾、已知坑與失敗處理。
- `docs/INDEX.md` 已掛上新 runbook；另補列同樣漏列的 `runbooks/staging-env.md`，runbooks 區計數更新為 10 份；WORKPKG 區新增本檔列。
- 驗收：runbook 存在且可讀；INDEX 可查到；本檔存在。

## 二、證據

1. **新增前檢查**：`docs/runbooks/` 共 9 檔：`abuse-handling.md`、`attestor-reject-node.md`、`control-node-replacement.md`、`etcd-restore.md`、`image-import-failure.md`、`rke2-upgrade.md`、`staging-env.md`、`tenant-suspension.md`、`windows-node-failure.md`；無 ecr-pull／frontend redeploy 主題。
2. **新增檔案**：`docs/runbooks/ecr-pull-rebuild.md`，內容含：
   - 情境與影響（含 403 `voc-cancel-cred` 根因判讀、frontend／backend 共用 secret）；
   - 前置條件（KUBECONFIG、AWS_PROFILE、buildx `linux/amd64`、確認 `imagePullSecrets`）；
   - 處理步驟 A：診斷、以 `/v2/` 探測 token、重建 `ecr-pull`（`--dry-run=client -o yaml | kubectl apply`）、rolling restart、驗證；
   - 處理步驟 B：`ecr-secret-refresh` CronJob 套用／檢查／手動測試／失敗排查；
   - 處理步驟 C：frontend 建置→推送 ECR→digest 釘選部署→rollout→console 路由驗證；
   - 已知坑、回滾、失敗處理、2026-12-16 Lab 實測附錄。
3. **`docs/INDEX.md` 變更**：
   - runbooks 區標題份數 8→10，表格新增 `runbooks/ecr-pull-rebuild.md`（ECR pull secret 重建與 frontend 映像重新部署）與補列既有 `runbooks/staging-env.md`。
   - WORKPKG 區新增 `WORKPKG-GJ.md` 列。
4. **來源依據**：`docs/WORKPKG-DZ.md`（403 explicit deny `voc-cancel-cred`、secret 重建、CronJob 實測 log `OK: ecr-pull secret refreshed (http 200) at 2026-12-16T07:33:05Z`）、`docs/WORKPKG-CP.md`（`lab-amd64-v3` digest `sha256:3ce528d5…8e75d5`、console 路徑 `/compose`／`/login` 由 404→200）、`lab/FRONTEND-REDEPLOY.md`（標準流程與已知坑）、`lab/BACKEND-REDEPLOY.md`（backend 共用 `ecr-pull`）、`hwyuan-gitops/platform/ecr-secret-refresh/cronjob.yaml`（每 6 小時 CronJob 與 LabRole 憑證來源）。
5. **金鑰檢查**：runbook 僅以命令替換 `$(aws ecr get-login-password …)` 表示，未寫入任何 token／密碼。

## 三、未解決事項

1. **IRSA／長效憑證未實作**：BL-073 另一解法（改 IRSA／長效憑證）未納入本包；本包僅完成 runbook 化。Lab 的 IAM 限制（無法建 role、policy 不可讀）仍在。
2. **Lab 憑證輪替風險仍在**：CronJob 以節點 LabRole（IMDS）每 6 小時刷新，但 Learner Lab session 結束時 instance role 是否同步失效【不確定】；若失效仍須依本 runbook 手動重建 secret。
3. **CronJob 映像未釘版**：`amazon/aws-cli:latest` 為 Docker Hub 公開 tag，理論上有 tag 漂移／限流風險【推定】，本包未改動 `cronjob.yaml`（不在範圍）。
4. **INDEX 其他計數未全面重算**：僅更新 runbooks 區與新增本檔列；WORKPKG 總份數（144 份快照）已落後現況，依 INDEX 註記由下一整合包回收。
5. **未對叢集執行變更**：本包為文件工作包，未重新實跑 runbook 指令；指令整理自已驗證的來源文件與同日實測紀錄。
