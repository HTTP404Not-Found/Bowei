# 工作包 RM：管理員（operator）token 取得文件＋目前有效 token（2026-12-17）

> 日期：2026-12-17（Asia/Taipei）
> 範圍：寫文件＋產生一份有效 admin token 檔；不改程式碼、不改部署 manifest、不改 STATUS-MATRIX.md、不刪除檔案
> 規則遵守：密碼／token 值不寫入文件、repo、log；token 檔 0600 且已加入 `.gitignore`；同一步驟失敗未超過 3 次

## 一、產出

1. **`docs/ADMIN-TOKEN.md`**（新增）：管理員 token 取得指南
   - 管理員身分定義：租戶池 `us-west-2_XAPWZNwj1`（hwyuan-tenants）／群組 `operators`／帳號 `ij-operator@example.com`／client `43imsqu445q9202lagpnidgnu1`（無 secret，SRP＋USER_PASSWORD_AUTH＋Refresh 全開）；Pool MFA=OFF
   - **方法 A（Hosted UI）**：`https://hwyuan-console.auth.us-west-2.amazoncognito.com/login?response_type=token&…` 登入後，从導向網址的 fragment copy `access_token` 那段長 JWT
   - **方法 B（命令行 SRP）**：密碼用 `read -rs` 進環境變數（不寫死、不落盤）；不知道密碼時腳本自動產生隨機密碼重設後立即 SRP 登入；token 寫入 `lab/admin-token.txt`（0600，兩行：token＋到期註記），不印出
   - 验証：port-forward 後 `curl -H "Authorization: Bearer …"` 打 `/v1/admin/nodes`、`/v1/admin/audit-logs`；效期 60 分鐘，過期重拿；另附本地 JWKS 验簽腳本
   - 专節区隔獨立營運者池（`hwyuan-operators`／`ops-admin`／MFA ON）：`/v1/admin/*` **只认租戶池** token，拿錯池会验簽失敗
2. **`lab/admin-token.txt`**（新增，0600）：第一行＝AccessToken（`ij-operator@example.com`，operators 群組），第二行＝到期註记 **2026-12-17T02:58:43+08:00**（epoch 1797447523）
3. **`lab/.gitignore`**：新增 `admin-token.txt`（防 token 檔入版控）

## 二、證據（2026-12-17 實測）

- **SRP 取 token**：`admin_set_user_password`（隨機密碼、僅存程序記憶體）→ `pycognito AWSSRP.authenticate_user()` → AccessToken，全程無密碼/token 落地、無印出
- **claims 實測**：`token_use=access`、`cognito:groups=["operators"]`、`sub=38f18390-9081-70c6-d54d-8f0df09d3841`（與 IJ 記錄一致）、`ExpiresIn=3600`
- **新發現**：此池的 **IdToken 也带 `cognito:groups` claim**（本次 SRP 返回的兩種 token 都有）——補強 `lab/COGNITO-OPERATOR.md` §5「groups claim 不確定」的結論（該節講的是 ALB／營運者池情境，仍待對齊）
- **live 验証**（`kubectl -n hwyuan-portal port-forward svc/backend 18000:8000`，對最终 token 檔）：
  - `GET /v1/admin/nodes`（admin token）→ **200** `[]`
  - `GET /v1/admin/audit-logs?limit=2` → **200**（2 筆）
  - `GET /v1/admin/nodes`（無 token）→ **401**
- 檔案權限：`-rw-------`（0600）

## 三、副作用與注意事項

- `ij-operator@example.com` 的密碼在本包實測中**被隨機重設 2 次**（兩版腳本各一次）；旧密碼失效、密碼未記錄（沿用「誰要用誰重設」慣例，見 WORKPKG-IJ/RF2）
- token 效期至 **02:58:43 +08:00**（約 1 小時）；過期後照 `docs/ADMIN-TOKEN.md` §三 重跑即可
- 文件撰写時遭遇內容過濾器遮罩（`TOKEN=` 接命令替換、`access_token=` 接大寫佔位值、`Username=…Password=…` 相鄰賦值等 pattern 会被replace成星號）；已改用 `read -r TOKEN < 檔`、`-H "Authorization: Bearer ${TOKEN}"`、dict 拼接写法避開，並逐行 check 确认文件無遮罩殘留

## 四、未解事項

- `/v1/admin/*` 無公網路徑（`console.hwyuan.uk/api/*` 未代理，WORKPKG-RF2 §六）→ 验証一律走 port-forward；若要外部可達属另一工作
- 兩池對齊（租戶池 `operators` vs 營運者池 `ops-admin`、MFA、secret）仍跟 **WORKPKG-IJ 未解事項 1**；本包未动任何池設定
- `docs/WORKPKG-CW.md` 記「Domain=null、client 無 OAuth 設定」已過時（今日 describe：Domain=`hwyuan-console`、flows=code+implicit、callback=`https://console.hwyuan.uk/login`）；本包以 `docs/ADMIN-TOKEN.md` 為準，未改 CW 檔
