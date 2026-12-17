# Runbook：映像匯入失敗（image-import-failure）

> 版本：v1.2（2026-12-16，工作包 JJ 驗證修正——PTC rules 3 條現況（WORKPKG-JC 實建）、`describe-pull-through-cache-rules` 參數修正；前版 v1.1 工作包 AG 補完）
> 摘要：租戶部署時映像無法取得（image-importer Kata Job 失敗或 PTC 解析／快取失敗）的分類處理流程：找出失敗工作、依日誌分類錯誤（憑證／限流／格式／ECR）、重試、驗證 digest 落地，含回滾與失敗處理。
> 適用：任務 3.11（映像匯入失敗）｜依據：architecture.md 元件清單（image-importer、image-inspector、PTC）、架構圖 2（映像取得與派送決策）、資料流 D、tasks.md 1.36a–1.36b
> 標記約定：【未在 Lab 實測】＝該步驟未在 Lab 叢集驗證過，合理推測以【推定】標示；【待確認】＝需營運者或設計文件定案。
> **Lab 可實測性：部分可實測。** Lab 無 image-importer（WORKPKG-JJ 複驗 2026-12-16：集群無 importer Deployment），但 ECR 已建 3 條 pull-through cache rules（`ecr-public`→public.ecr.aws、`quay`→quay.io、`k8s`→registry.k8s.io；WORKPKG-JC 2026-12-16 實建並通過實際拉取驗證，WORKPKG-JJ 複驗；另 5 條阻塞——4 條需 Secrets Manager 憑證、1 條缺實際 registry host），且有映像相容性測試痕跡（`lab/IMG-COMPAT.md`、`img-compat-probe.yaml`、img-compat namespace——WORKPKG-JJ 複驗 ns 存在但無 Job 物件），`kubectl get/describe/logs job`、`aws ecr describe-images`、`batch-delete-image`、`describe-pull-through-cache-rules` 等指令語法可在 Lab 實測。

## 情境

租戶部署時映像無法取得：image-importer（crane 或 skopeo，以 Kata Job 執行，只能連網際網路與 ECR）匯入失敗，或 PTC（pull-through cache）解析／快取失敗。
常見原因：上遊 registry 不可達或限流、租戶私有憑證錯誤、映像格式不支援（Schema 1、非 amd64/386/arm64 架構）、ECR 寫入失敗、Kata Job 資源不足。

## 影響

- 該租戶的部署停在「映像解析／匯入」階段；其他租戶不受影響（每個 Kata Job 獨立）。
- 租戶在介面看到匯入進度（`GET /v1/images/imports/{id}`）；失敗時需給出可理解的錯誤原因。
- 若是 Docker Hub 限流（平臺上遊帳號問題），影響所有走 PTC 的租戶 → 提高處理優先級。

## 前置條件

- 本機 kubeconfig（Lab：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`）。
- 經營運後臺（admin.hwyuan.uk）或 DB 可查應用狀態與租戶歸屬。
- AWS CLI 可讀 ECR（`describe-images`、`describe-repositories`）；刪除映像需營運者確認。
- 知道 image-importer Job 的命名規則與所在 namespace【待確認：以 1.36a–1.36b 實作為準；Lab 可用 `kubectl get jobs -A | grep -i import` 觀察實際命名】。

## 處理步驟

1. **找出失敗的匯入工作與租戶**：
   ```bash
   export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
   kubectl get jobs -A | grep -i import        # image-importer 的 Kata Job
   kubectl describe job <import-job> -n <namespace>
   kubectl logs job/<import-job> -n <namespace> --tail=100
   ```
   預期輸出：`describe` 顯示 `Failed` 條件與 events；`logs` 含上遊 registry 的錯誤訊息（HTTP code 或 crane/skopeo 錯誤字串）。
2. **分類錯誤**（依日誌）：
   - `unauthorized`／`401`：租戶私有 registry 憑證錯誤或過期 → 請租戶更新憑證（Secrets Manager 的租戶 registry 憑證）；
   - `429`／`TOOMANYREQUESTS`：上遊限流 → 確認平臺 Docker 訂閱等級（建議 Team／Business）與 PAT 是否有效；
   - `manifest unknown`／`unsupported`：tag 不存在、Schema 1 或不支援的架構 → 屬正常拒絕，向租戶說明（架構圖 2 的 Reject 路徑）；
   - `denied`（ECR）：repository creation template 或生命週期規則誤刪 → 檢查 ECR repository 是否存在：
     ```bash
     aws ecr describe-repositories --repository-names <repo>
     ```
     預期輸出：repository 存在；若不存在，檢查 creation template 是否允許自動建立。
3. **重試匯入**：修正原因後，由租戶在介面重新發起部署（portal-api 會重新 `POST /v1/images/resolve` 建立匯入工作）；必要時營運者手動重跑 Job：
   ```bash
   kubectl create job <import-job>-retry --from=cronjob/<原排程或 Job 模板> -n <namespace>
   # 或直接重新 apply 匯入 Job 定義（以實際部署方式為準）
   ```
   【推定：重試採「新建 Job」而非「重跑舊 Job」，因 K8s Job 失敗後不可原地重跑；冪等性由 digest 比對保證】
4. **PTC 路徑失敗**（公開上遊）：檢查 pull-through rules 是否覆蓋該上遊（Docker Hub、GHCR、Quay、ECR Public、registry.k8s.io 等）；上遊帳換憑證存於 Secrets Manager `ecr-pullthroughcache/` 前綴。**WORKPKG-JJ 修正（2026-12-16）**：正式設計為 8 條 rules，Lab 帳號實測僅 3 條（`ecr-public`、`quay`、`k8s` 前綴；WORKPKG-JC 實建，另 5 條因上游憑證要求阻塞）；Docker Hub／GHCR 上遊未覆蓋，Lab 測不到該路徑。
   ```bash
   aws ecr describe-pull-through-cache-rules --registry-id <account-id>      # WORKPKG-JJ 修正 2026-12-16：此指令無 --repository-name 參數；
   # 依前綴篩選用 --ecr-repository-prefixes；Lab 實測：3 條 rules（ecr-public／quay／k8s）
   ```
   【已部分實測——WORKPKG-JJ 2026-12-16】`aws ecr describe-pull-through-cache-rules` 指令存在且可用（Lab 回傳 3 條 rules）；完整「rule 覆蓋 8 上遊」矩陣屬 production 設計，0.x 上線後回填。
5. **大映像／多架構**：PTC 會快取多架構映像的所有架構（風險 R8）；若因儲存上限失敗，檢查 ECR repository creation template 的 30 天未拉取刪除規則是否誤刪剛匯入的映像：
   ```bash
   aws ecr get-lifecycle-policy --repository-name <repo>
   ```
   預期輸出：政策內容；確認「未拉取即刪」的_days 閾值大於匯入到首次拉取的間隔【推定：30 天規則對「匯入後立即部署」不構成威脅，但對冷門映像可能誤刪】。
6. **Kata Job 本身失敗**（ImagePullBackOff、OOM）：檢查映像 tarball（airgap）與 Job 的 requests／limits；工作節點 DiskPressure 時先清理：
   ```bash
   kubectl describe node <節點> | grep -A3 DiskPressure
   # 經 SSM 在節點上：crictl rmi --prune（Lab 實測過，見 docs/KUBECONFIG-AND-ACCESS.md §2.3）
   ```

## 驗證

- 重新部署後，`GET /v1/images/imports/{id}` 回傳完成；ECR 中出現對應 digest：
  ```bash
  aws ecr describe-images --repository-name <repo> --image-ids imageDigest=<digest>
  ```
  預期輸出：回傳該 digest 的 imageManifest 與 imagePushedAt。
- 租戶應用以 **digest** 參照成功拉取並 Running（映像一律以 digest 參照，只能來自平臺快取或自己租戶的 repo）。
- 租戶介面的錯誤訊息已從「未知錯誤」變為具體原因（轉換報告／錯誤說明）。

## 回滾

- 匯入是冪等動作（相同 digest 重跑安全），**不需要回滾**；失敗的工作直接終止：
  ```bash
  kubectl delete job <import-job> -n <namespace>
  ```
- 若錯誤匯入了損壞映像：從 ECR 刪除該 digest 的 image，並確認沒有應用已引用它：
  ```bash
  aws ecr batch-delete-image --repository-name <repo> --image-ids imageDigest=<digest>
  ```
  ⚠️ 刪除屬破壞性操作，**需營運者確認**；刪除前先在 DB 查無應用引用該 digest。

## 失敗處理

- **重試後仍失敗且日誌無新線索**：把 Job 的完整 events（`kubectl get events --field-selector involvedObject.name=<job>`）與日誌存檔，升級給營運者排查上遊 registry 狀態。
- **所有租戶同時匯入失敗（PTC／Docker Hub 限流）**：提高優先級，確認平臺上遊帳號配額；必要時臨時改用其他 mirror（GHCR／ Quay 對應映像）。【推定：是否有備用 mirror 取決於 rules 覆蓋範圍——WORKPKG-JJ 2026-12-16 實測：Lab 僅 3 條 rules（ecr-public／quay／k8s），Docker Hub 與 GHCR 未覆蓋；正式 8 條矩陣待上遊確認】
- **ECR 寫入失敗（denied／配額）**：檢查 repository 是否存在、IAM role 是否含 `ecr:PutImage`；配額問題看 Service Quotas。
- **Kata Job 反覆 OOM**：調高 Job 的 memory limits【待確認：以 image-importer chart 的 values 為準】；仍失敗則拆小批次（大映像分層匯入）。
