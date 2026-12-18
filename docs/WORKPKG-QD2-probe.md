# WORKPKG-QD2 probe（唯讀）：/deploy step1 可否直接揀已建置映像？

## 結論
- **DeployWizard step 1 映像欄位是純 `<input>` 自由輸入**，無下拉、無「選現有映像」清單（`frontend/app/deploy/DeployWizard.tsx:746-761`；input id=`image`，Enter/按鈕觸發 `runImageInspect`+`runImageCheck`）。映像來源僅 `?image=` query param（:99-114）＋手动輸入。
- **唯一現成重用路徑：builds 頁「以此映像部署」**（`frontend/app/builds/page.tsx:51-55, 333-336`）：`status==='succeeded'` 的 build 連到 `/deploy?image=<image_uri||image_name>`。即已建置映像可重用，但要繞經 /builds，不能在 /deploy 內揀。
- **後端無「列映像」endpoint**：`routers/images.py` 只有 `POST /v1/images/inspect`（:38）；`/v1/builds` 有 list（`routers/builds.py:95-96`，`GET /v1/builds`）。`image_registry.py` 無 boto3 `list_images`/`describe_images`（grep 0 筆）——ECR 列映像能力後端目前沒有，`BuildOut.image_uri`（schemas.py:711-727，CU1）由 builds service 組出完整 ECR digest 引用。
- DB：`build_jobs` 表（`models.py:503-537`：tenant_id/repo_url/image_name/status/image_digest/image_uri 欄位齊）。
- 實況數量（唯讀查）：build_jobs 共 20 筆（SUCCEEDED 約 7、FAILED 8+）；ECR（175827184138/us-west-2）35 repos、267 張映像（含 platform/docker-hub mirror 等非 tenant 映像；tenant 自建約 15 repos、20+ tags）。

## 若要「step1 直接揀」的最小改法方向（供後續工作包參考，未做）
- 後端：加 `GET /v1/images/mine`（包 build_jobs list 或 ECR list_images tenants/<ns>/*）＋ boto3 list_images（IRSA 權限已驗證可用，本次 probe 實測成功）。
- 前端：step1 input 加 datalist/下拉，選中即填 `imageRefInput` 並觸發既有 inspect/check。

## 未解決
- 【不確定】ECR 267 張中多少屬「可部署的 tenant 映像」——list_images 含 untagged manifest，未逐一 classify。
- 本機 AWS CLI token 過期、無 kubectl context；實況數據經 lab kubeconfig（`~/hwyuan/lab/kubeconfig.yaml`）＋ backend pod IRSA 取得。
