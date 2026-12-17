# 工作包 SX：把 yuenhowai20050213@gmail.com 升級成 admin（加入租戶池 `operators` 群組）（2026-12-17）

> 日期：2026-12-17（Asia/Taipei）
> 範圍：只在租戶池 `hwyuan-tenants`（`us-west-2_XAPWZNwj1`）做群組 membership 變更＋記錄；不改程式碼、不改部署 manifest、不重設任何密碼
> 規則遵守：密碼／token 值不寫入任何文件；AWS_PROFILE=hwyuan（本次憑證有效，未觸發 awslab-sync）

## 一、做了什麼

1. **定位使用者**：在租戶池 `us-west-2_XAPWZNwj1` 以 `list-users --filter 'email ^= "yuenhowai20050213"'` 找到：
   - Username／sub：`a861f380-7091-7020-d60b-30439f368174`
   - email：`yuenhowai20050213@gmail.com`
   - UserStatus：**CONFIRMED**（帳號已驗證，可直接登入）
2. **確認群組**：`list-groups` 顯示池內只有 `operators` 一個群組（描述「Portal operator group (WORKPKG-IJ test)」），即後端 `OPERATOR_GROUP` 預設值、`/v1/admin/*` 守衛檢查的群組。
3. **加入群組**：`admin-add-user-to-group --username a861f380-7091-7020-d60b-30439f368174 --group-name operators` → 成功。
4. **驗証（不动密碼的路径）**：`list-users-in-group --group-name operators` 現在列出 **2 名成員**：
   - `38f18390-9081-70c6-d54d-8f0df09d3841`（`ij-operator@example.com`，WORKPKG-IJ 建立，既有）
   - `a861f380-7091-7020-d60b-30439f368174`（`yuenhowai20050213@gmail.com`，**本次新增**）

## 二、验証邊界（重要）

- 本包**未取 token、未打 API 验証**：此使用者的密碼未知，且任務規則「若密碼未知不要重設」→ 不走 SRP／不重設密碼（重設會讓本人旧密碼失效，屬於對真实用户的副作用，超出本包範圍）。
- 因此验証止於 **Cognito 側 membership 確認**（`list-users-in-group`）。`cognito:groups` claim 是**登入時**由 Cognito 組進 JWT 的：
  - 该使用者**既有的 token（若有）不會自動带上 operators**；
  - 本人**重新登入**（Hosted UI 或 SRP，见 `docs/ADMIN-TOKEN.md` §二／§三）後，新 token 的 `cognito:groups` 即含 `["operators"]`，`/v1/admin/*` 守衛（`require_operator`）就会放行。
- 若日后需要 live 验証（拿到新 token 後 `GET /v1/admin/nodes` → 200），照 `docs/ADMIN-TOKEN.md` §四 的 port-forward＋curl 流程做即可；本包未做（避免重設密码）。

## 三、改了哪些檔

| 檔案 | 變更 |
|---|---|
| `docs/WORKPKG-SX.md` | 新增（本檔） |
| `docs/ADMIN-TOKEN.md` | §一「現有帳號」表格補列 `yuenhowai20050213@gmail.com`（sub `a861f380-…`，operators，2026-12-17 WORKPKG-SX 加入） |

## 四、副作用與注意事項

- **唯一外部副作用**：Cognito 群組 membership 新增一筆（可隨時 `admin-remove-user-from-group` 回滚）。
- 未重設密碼、未產生 token、未動 `lab/admin-token.txt`。
- 该使用者现在拥有 operator 权限：可打 `/v1/admin/*`（節點維護、rebalance、稽核日誌等）。若这是预期外的升级，用 `aws cognito-idp admin-remove-user-from-group --user-pool-id us-west-2_XAPWZNwj1 --username a861f380-7091-7020-d60b-30439f368174 --group-name operators` 移除。

## 五、未解事項

- 本人重登後 `cognito:groups` 含 operators 的 **live token 验証**尚未做（需本人自己登入，或经授权重設密碼後由具管理权限者代验）。
- `operators` 群組描述仍写「WORKPKG-IJ test」；现已含真实用户，描述可考虑更新（本包未动，避免超范围）。