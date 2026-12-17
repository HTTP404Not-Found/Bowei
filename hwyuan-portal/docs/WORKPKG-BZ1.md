# WORKPKG-BZ1：Next.js 升級（CVE-2025-66478）＋帳單 topup UI 移除＋Dockerfile build-arg fail-fast＋dev CSP

日期：2026-12-17
狀態：已完成並通過線上驗證（frontend 映像 `bz1-20261217`，rollout 完成，2026-12-17）
來源：review（repo `0ccc3b9`）P0 包

## 問題（review 發現）

1. **Next.js 15.1.6 含 CVE-2025-66478（critical）**：官方修補版為 15.5.31（2026-12-15 發布）。
   舊版同時帶著 postcss ≤8.5.22（high，4 則 advisory：XSS／sourceMappingURL 任意檔案讀取／
   path traversal）與 sharp（high，libvips/libheif/librsvg  inherits）等傳遞依賴漏洞。
2. **帳單頁儲值 UI 與 A14 拍板矛盾**：`frontend/app/billing/page.tsx` 有儲值輸入框＋按鈕
   （呼叫 `POST /v1/billing/topup`），但 A14 已拍板（2026-12-17，`docs/DECISIONS-DEMO.md`）：
   **Demo 不做付款流程，畫面標示「尚未開發」**。
3. **Dockerfile 缺 Cognito build-arg 不報錯**：`NEXT_PUBLIC_COGNITO_*` 是 build-time 內嵌變數，
   漏帶 `--build-arg` 時 build 照常成功，但 `/login` 退回「尚未設定 Cognito」開發模式
   （線上曾因此出包，`scripts/build-frontend.sh` 因此存在；唯直接 `docker build` 仍會漏）。
4. **CSP 無 dev 模式例外**：`middleware.ts` 的 `script-src 'self' 'nonce-…'` 在
   `next dev` 下會封鎖 HMR／dev-overlay 所需的 eval（開發模式需要 `'unsafe-eval'`；
   production 不需要，維持無 eval 最小权限）。

## 修法

### 1. Next.js／React 升級（`frontend/package.json`＋`package-lock.json`）

| 套件 | 舊 | 新 |
|---|---|---|
| next | 15.1.6 | **15.5.31**（官方 2026-12-15 修補版） |
| react | 19.0.0 | **19.3.1**（next 15.5.31 peer `^19.0.0` 相容；2026-10-14 穩定版） |
| react-dom | 19.0.0 | **19.3.1** |

- **postcss override**：next 15.5.31 仍 pins `postcss 8.4.31`（audit 顯示 high 未消，
  npm 建議的解法是 next@16.5.3＝breaking major，超出本包範圍）。改加
  `"overrides": { "postcss": "^8.5.35" }` 強制傳遞依賴到已修版本；
  `npm audit` → **0 vulnerabilities**，local build 通過（postcss 8.4→8.5 同 major、
  CSS pipeline 相容，實測無影響）。
- 驗證：`npm run typecheck`（tsc --noEmit）✓、`npm run build` ✓（16 路由全數編譯成功）。
- 執行個體確認：rollout 後 `kubectl exec deploy/frontend` 內
  `node_modules/next/package.json` version = **15.5.31** ✓。

### 2. 帳單頁儲值 UI 移除（`frontend/app/billing/page.tsx`）

- 移除：`topupBalance` import、`topupDollars`／`topupBusy`／`topupMsg` state、
  `handleTopup()`、儲值金額輸入框＋「儲值」按鈕＋結果訊息（原 L249-257 區塊）。
- 取代為「尚未開發」說明區塊（A14 口徑）：
  「尚未開發：A14 拍板（2026-12-17）Demo 不做付款流程，儲值 UI 已移除
  （不再呼叫 POST /v1/billing/topup）；金流服務商待營運主體決定後另行評估。」
- 頁首 doc comment 同步：儲值自「已接後端」清單移至「後端無端點（尚未開發）」清單。
- `lib/api.ts` 的 `topupBalance()` export **保留未動**（後端端點仍存在；避免與其他
  并行包衝突；前端已無任何呼叫點）。
- 線上驗證：`/billing` HTML 無 `type="number"` 儲值輸入框、無儲值按鈕；
  「尚未開發」文案存在 ✓。

### 3. Dockerfile fail-fast（`frontend/Dockerfile`）

build stage 在重建 node_modules 的 `npm ci` **之前**加入檢查：

```dockerfile
RUN if [ -z "$NEXT_PUBLIC_COGNITO_DOMAIN" ] || [ -z "$NEXT_PUBLIC_COGNITO_CLIENT_ID" ]; then \
      echo "ERROR: NEXT_PUBLIC_COGNITO_DOMAIN / NEXT_PUBLIC_COGNITO_CLIENT_ID 為必填 build-arg；" >&2; \
      echo "       請改用 scripts/build-frontend.sh（已固化 3 個 Cognito build-arg）。" >&2; \
      exit 1; \
    fi
```

- 實測：`docker buildx build`（不帶 build-arg）→ **build 失敗（exit 1）**，
  錯誤訊息指向 `scripts/build-frontend.sh` ✓；帶 arg 的正常 build 不受影響
  （`bz1-20261217` 即通過此檢查建成）。
- `NEXT_PUBLIC_COGNITO_SCOPES` 有預設值（`openid email profile`），不列為必填。

### 4. middleware CSP：'unsafe-eval' 只在開發模式（`frontend/middleware.ts`）

```ts
const isDev = process.env.NODE_ENV !== 'production';
const scriptSrc = isDev
  ? `'self' 'nonce-${nonce}' 'unsafe-eval'`
  : `'self' 'nonce-${nonce}'`;
```

- 線上（production，runtime stage `ENV NODE_ENV=production`）實測 response header：
  `script-src 'self' 'nonce-A+L66xQEkrM7IrTHCi1RgA=='`——**無 'unsafe-eval'** ✓。
- ⚠️ 本檔同日被 WORKPKG-BZ9 修改（admin API 前綴回 404）；BZ1 的 CSP 變更套用在
  BZ9 版本之上，兩者並存無衝突。

### 5. 重建與部署（一律走 `scripts/build-frontend.sh`）

- `./scripts/build-frontend.sh bz1-20261217`（自動帶 3 個 Cognito build-arg、
  ECR login、buildx linux/amd64、--push）。
- 映像：`175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend:bz1-20261217`
  （digest `sha256:2c0939bb7e6d28285a11e3e0032921f95b9294ab299037bb375c873e87836dad`）。
- `kubectl -n hwyuan-portal set image deploy/frontend frontend=…:bz1-20261217`
  → `rollout status` successfully rolled out ✓。

## 驗證結果（2026-12-17，rollout 後實測）

| 項目 | 結果 |
|---|---|
| `npm audit` | **0 vulnerabilities**（升級前：1 critical＋2 high） |
| `npm run typecheck`／`npm run build` | ✓ |
| `/login` 含「尚未設定 Cognito」 | **0 次**（grep -c = 0）✓ |
| 各大頁 HTTP status | `/`、`/login`、`/billing`、`/apps`、`/usage`、`/deploy`、`/report`、`/domains`、`/registries`、`/builds`、`/compose`、`/account` 全 **200** ✓ |
| `/admin`（console 網域） | 403——**ALB 既有行為**（`server: awselb/2.0`；admin 走 `admin.hwyuan.uk` 獨立網域，非本次變更） |
| production CSP | `script-src 'self' 'nonce-…'`，無 'unsafe-eval' ✓；`connect-src` 含 Cognito domain ✓ |
| `/billing` 儲值 UI | 無輸入框／按鈕／topup 呼叫；「尚未開發」文案存在 ✓ |
| 容器內 next 版本 | 15.5.31 ✓ |
| Dockerfile fail-fast | 缺 build-arg → build 失敗（exit 1）✓ |

## 改動檔案

- `frontend/package.json`：next 15.5.31、react/react-dom 19.3.1、`overrides.postcss ^8.5.35`
- `frontend/package-lock.json`：npm install 同步
- `frontend/app/billing/page.tsx`：移除儲值 UI／state／handler／import，改「尚未開發」區塊
- `frontend/Dockerfile`：build stage 加 Cognito build-arg fail-fast 檢查
- `frontend/middleware.ts`：script-src 開發模式加 'unsafe-eval'（production 不加）
- `docs/WORKPKG-BZ1.md`：本文件

## 未做／Boundary

- 未動 UI 重構（使用者自己在改）；`lib/api.ts` `topupBalance()` 保留（無呼叫點）。
- 未升级 next 16（breaking；postcss 已用 override 处理，audit 已 0）。
- 未 push 至 git（.upload-bowei 快照同步由 OWNER 流程處理）。