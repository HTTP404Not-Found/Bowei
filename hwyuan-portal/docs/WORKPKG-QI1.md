# WORKPKG-QI1｜部署精靈：映像不可以直接當應用名稱（appName 不由 image 預填）

日期：2026-12-18（Asia/Taipei）
映像：`hwyuan-portal-frontend:qi1-20261218`（build-frontend.sh，3 個 Cognito build-arg）

## 使用者回報

「部署應用的時候，映像不要直接套用在應用名稱。」

現狀：URL 帶 `?image=…`（商店搜尋結果／範本卡片導來）進入 `/deploy` 時，
`appName` 直接等於映像字串（例如 `nginx`、`ollama/ollama:latest`），
名稱欄被塞進不合法也無意義的映像引用。

## 根因（`frontend/app/deploy/DeployWizard.tsx`）

1. `const [appName, setAppName] = useState(initialImage);` —— 名稱預填＝映像字串。
2. `name: appName || rawImage`（送 createApp）—— 冇填名稱時 fallback 用映像。
3. 確認頁 `['應用名稱', appName || currentImage]` —— 同上 fallback。
4. step 2「下一步」只看 `hasImage`、部署鈕只看 `deployImage` 等 —— **冇檢查 appName**，
   空名稱（或映像代稱）可以一路送到後端。

## 修改（DeployWizard.tsx）

1. **永不預填名稱**：`useState(initialImage)` → `useState('')`。
   `initialImage` 只剩映像用途（`imageRefInput`、inspect/check effect）。
   名稱欄加 `placeholder="例如 my-app"`（只示例格式，不从映像推算）。
2. **移除所有 image fallback**：
   - 送後端：`name: appName || rawImage` → `name: appName.trim()`。
   - 確認頁：`appName || currentImage` → `appName.trim()`；空時顯示
     「未填寫，請回步驟 2 輸入」（不再拿映像充數）。
3. **gating（名稱必填）**：
   - 步驟 2「下一步」：`disabled` 加 `(step === 2 && !appName.trim())`。
   - 部署鈕：`disabled` 加 `|| !appName.trim()`。
   - 名稱欄下方原有 hint「請輸入名稱，只能用小寫英文、數字和連字號。」
     （`!appName.trim()` 時顯示）——現在欄位預設為空，hint 自然可見。
4. **保留 docker run `--name` 回填**：`handleParse` 內
   `if (!result.error && result.name) setAppName(result.name)` 不动——
   `parseDockerRun` 的 `result.name` **僅**來自指令中明確的 `--name`
   （`lib/docker-run.ts` L208-210），屬使用者明確指定，合理保留。

未動：側欄「部署後的網址」預覽的 `appName || 'app'`（純預覽佔位，非名稱來源、
不送後端）；`page.tsx`（QH1 範圍）。

## 驗證

- `npx tsc --noEmit`：通過（exit 0）。
- `npm test`：28/28 通過（lib/*.test.ts）。
- 建置：`scripts/build-frontend.sh qi1-20261218`。
- 部署：`kubectl -n hwyuan-portal set image deploy/frontend frontend=…:qi1-20261218`＋rollout。
- 線上驗證：`curl https://console.hwyuan.uk/deploy?image=nginx` HTML chunk grep——
  舊代碼 `useState(initialImage)` 預填模式消失、名稱 fallback 消失。

（實際結果見下方「執行結果」）

## 執行結果（2026-12-18 13:5x）

### 通過

1. **tsc**：`npx tsc --noEmit` exit 0。
2. **測試**：`npm test` 28/28 通過。
3. **建置＋推送**：`scripts/build-frontend.sh qi1-20261218` 成功，
   manifest `sha256:9663239…895f` 推上 ECR（3 個 Cognito build-arg 由腳本固化帶入；
   `https://console.hwyuan.uk/login` 無「尚未設定 Cognito」，grep count＝0）。
4. **部署**：`kubectl -n hwyuan-portal set image deploy/frontend frontend=…:qi1-20261218`
   ＋ `rollout status` 成功；deploy image 已是 `qi1-20261218`。
   （build 前檢查：無其他 build-frontend/buildx 進程、page.tsx 未被 QH1 改動。）
5. **線上 chunk 驗證**（`https://console.hwyuan.uk/deploy?image=nginx` HTML →
   `app/deploy/page-8614e0a54665dc35.js`）：
   - appName 初始化：minified `[J,Q]=(0,l.useState)("")` —— 空字串，
     **不再是 `useState(K)`（K＝`get("image")` 映像變數）**；舊預填模式消失。
   - createApp payload：`name:J.trim(),image:a` —— 無 `name:…||rawImage` fallback。
   - 「下一步」gating：`disabled:1===V&&!et||2===V&&!J.trim()`（step 2 空名稱 disabled）。
   - 部署鈕 gating：`disabled:!eT||tF||null==tg||t1||!eB.trim()||!J.trim()`（含名稱檢查）。
   - 新字串在 bundle：`例如 my-app`（placeholder）、`未填寫，請回步驟 2 輸入`
     （確認頁）；原有 hint `請輸入名稱…` 保留（欄位預設空，故可見）。
6. **docker run `--name` 回填保留**：`handleParse` 的 `setAppName(result.name)` 不动
   （`result.name` 僅來自明確 `--name`，lib/docker-run.ts L208-210）。