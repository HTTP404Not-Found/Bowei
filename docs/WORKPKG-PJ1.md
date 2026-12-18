# WORKPKG-PJ1：商店「部署」連結帶錯 image（template.id 而非 template.image）→ 修正＋部署＋驗證

日期：2026-12-18｜執行：Hermes subagent（PJ1）｜KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`｜AWS_PROFILE：hwyuan

## 結論（TL;DR）

商店範本卡片的「部署／詳情」連結與詳情Dialog的「用這個範本部署」按鈕，href 帶的是 `template.id`（如 `n8n`），而非範本的真實映像（`n8nio/n8n:latest`）。部署精靈收到 `image=n8n` 後正規化為 `docker.io/library/n8n:latest` → Docker Hub 401（该 repo 實際在 `n8nio/` org 下）。

已修 4 個檔案（含 1 處必要的資料流補丁 `toViewTemplate`），`tsc --noEmit` 通過，經 `scripts/build-frontend.sh pj1-20261218` 建映像推送 ECR、`kubectl set image` 部署、rollout 成功。線上驗證：商店卡片 href 已帶 `n8nio%2Fn8n%3Alatest`；`/deploy?image=n8nio%2Fn8n%3Alatest&step=2` 的映像欄為 `n8nio/n8n:latest`。

## 根因

- `GET /v1/catalog/templates` 回傳的每个範本都有 `image` 欄（nginx→`nginx:latest`、apache→`httpd:latest`、n8n→`n8nio/n8n:latest`；實測 36 個範本）。
- 前端 `AppTemplate` 檢視模型（`lib/types.ts`）根本沒有 `image` 欄，`toViewTemplate()` 也未映射 → 連結只能拿 `id` 充數。
- `id` 是範本識別碼（無 org 前綴、無 tag），與映像引用不同格式 → 部署端正規化誤判為官方 library 映像 → 401。

## 修改清單（4 檔）

| 檔案 | 修改 |
|---|---|
| `frontend/lib/types.ts` | `AppTemplate` 新增 `image?: string;`（含註解） |
| `frontend/app/page.tsx` L67 | **`toViewTemplate()` 回傳值補 `image: t.image`** —— 必要資料流補丁：不加則 `template.image` 永遠 undefined、`?? id` 全部退化回舊行為，本次修復無效 |
| `frontend/app/page.tsx` L477 | 「用這個範本部署」：`encodeURIComponent(detail.id)` → `encodeURIComponent(detail.image ?? detail.id)` |
| `frontend/components/TemplateCard.tsx` L29/L35 | 兩個 Link（部署／詳情 fallback）：`template.id` → `encodeURIComponent(template.image ?? template.id)` |

grep 確認無其他把 `template.id` 當 image 的地方：其餘 `image=${...}` 均為正確用途（`page.tsx` L223 使用者輸入、L385 搜尋結果 repo、`builds/page.tsx` L54 build 映像 ref）。`npx tsc --noEmit` exit 0。

## 部署（含任務前提修正）

任務假設「gitops 有 pin frontend digest（hwyuan-gitops/platform/portal/…）→ 改 digest → ArgoCD sync」。**實查：此前提不成立。**

- ArgoCD app `platform-portal`（repo `hwyuan-gitops`、path `platform/portal`、selfHeal+prune）的 `status.resources` 只含 backend 資源（Namespace/PVC backend-data/Service+SA+Deployment backend/RBAC）——**frontend Deployment 不在任何 ArgoCD app 內**（全部 46 個 app 掃過）。
- `hwyuan-gitops/platform/portal/` 只有 `namespace/rbac/backend.yaml`，無 frontend manifest；全 repo grep `hwyuan-portal-frontend` 零匹配。
- frontend 的既定部署路徑（WORKPKG-CE1/BZ4 慣例＋build script 自身提示）：`build-frontend.sh` → `kubectl set image` → 同步 `hwyuan-portal/deploy/lab-override/frontend.yaml`。

實際執行：

1. `AWS_PROFILE=hwyuan ./scripts/build-frontend.sh pj1-20261218`（含 3 個 NEXT_PUBLIC_COGNITO_* build-arg；linux/amd64，QEMU 模擬約 15 分鐘）→ 推送 ECR。
   - 映像：`175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend:pj1-20261218`
   - manifest list digest：`sha256:13f0886427ebba36d590d977b181d206514947549521ef941c04404c78f580b2`
2. `kubectl -n hwyuan-portal set image deploy/frontend frontend=…:pj1-20261218` → rollout 成功，live image 已確認為 pj1-20261218。
3. `hwyuan-portal/deploy/lab-override/frontend.yaml` image 行同步為 `:pj1-20261218`（附 digest 註解）——BZ4 教訓：檔内舊 image 落後 live 時，任何人 apply 會造成非預期回滚。（`hwyuan-portal` 非 git repo，無 commit/push 步驟。）

## 驗證（全數通過）

| 項目 | 結果 |
|---|---|
| Catalog API（公開） | `nginx→nginx:latest`、`apache→httpd:latest`、`n8n→n8nio/n8n:latest`（36 筆）✓ |
| Cognito build-arg | `curl /login \| grep -c '尚未設定 Cognito'` = **0** ✓ |
| 商店卡片 href（36 張） | Nginx→`/deploy?image=nginx%3Alatest&step=2`、Apache→`httpd%3Alatest`、**n8n→`/deploy?image=n8nio%2Fn8n%3Alatest&step=2`** ✓ |
| n8n 詳情 Dialog「用這個範本部署」 | href=`/deploy?image=n8nio%2Fn8n%3Alatest&step=2`（對話框映像欄亦顯示 `n8nio/n8n:latest`）✓ |
| `https://console.hwyuan.uk/deploy?image=n8nio%2Fn8n%3Alatest&step=2` | HTTP 200；部署精靈映像欄值＝`n8nio/n8n:latest`（浏览器實測 input value 與摘要 KV 皆是）✓ |

## 備註／後續

- 部署精靈本身邏輯未動：`?image=` 带正確引用時，`/v1/images/inspect` 解析 `n8nio/n8n:latest` 即為正常路徑（PK1 調查已確認 n8n Deployment 走 ECR mirror 可成功）。本包只修「連結帶值」這一段。
- 若日後要把 frontend 納入 ArgoCD（selfHeal 保護），需先在 `platform/portal/` 新增 frontend manifest 並評估與 `lab-override/` 的同步關係；現行兩軌（gitops 管 backend、kubectl 管 frontend）維持現狀。
- `toViewTemplate` 的 `image` 映射是型別可選欄位（`image?: string`），向後相容：任何未提供 image 的範本來源仍退化用 id（與舊行為同），不會爆型。