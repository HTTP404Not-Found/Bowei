# 工作包 CP：frontend 新映像重建／推送 ECR／部署更新／console.hwyuan.uk 驗證（2026-12-16）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 任務：把 hwyuan-portal/frontend 最新程式碼（含 WORKPKG-BI／AF 的 compose、Cognito 登入、SSE、日誌／終端等改動）重建映像、push ECR、更新 hwyuan-portal 叢集 deployment，並驗證 console.hwyuan.uk 新頁。
> 範圍：只 build/push 映像、改 deployment image、重建 ecr-pull secret、寫本檔與 `hwyuan/lab/FRONTEND-REDEPLOY.md`。**未改任何 frontend 原始碼**（唯讀）。
> 環境：docker buildx（本機 aarch64，`--platform linux/amd64` 交叉建置）、AWS_PROFILE=hwyuan（STS，voclabs role）、KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml。
> 全域規則：繁體中文臺灣用字；不寫金鑰；同一步驟失敗 3 次即停手；不刪除或搬移檔案。

## 一、結論

- ✅ 新映像 `hwyuan-portal-frontend:lab-amd64-v3`（manifest digest `sha256:3ce528d5…8e75d5`）已建置並推送 ECR；build 內含 BI／AF 全部改動（最後原始碼改動 14:47，build 於 15:01 開始，其間無新改動）。
- ✅ deployment `frontend`（ns `hwyuan-portal`）已更新為新 digest，rollout 成功；新 pod `frontend-666c7f8c7-t8hbw` **Running 1/1**，imageID 與推送 digest 一致。
- ✅ console.hwyuan.uk 驗證：`/`、`/compose`、`/billing`、`/login`、`/apps`、`/admin` 全部 **HTTPS 200**；部署前 `/compose`、`/login` 為 404（舊映像無此頁），部署後變 200，且 `/compose` 頁面內容含 compose 相關字串。
- ⚠️ 過程中三個障礙均已排除（見二、2.3～2.5）：ECR push 首次 403（过期货证，重新 login 後成功）、`kubectl set image` 首次被 Kyverno webhook 擋（瞬時性，pod 重啟瞬間無 endpoints，稍後重試成功）、新 pod **ErrImagePull**（根因：`ecr-pull` secret 內 STS 憑證被 IAM 政策 `voc-cancel-cred` 显式 deny；以新憑證重建 secret 後 pull 成功）。
- ⚠️ 未刪除任何檔案；4 個 8h 前舊 `frontend-66665967d6-*` pod 維持 `Completed` 狀態残留（與 WORKPKG-CN 所述 backend 舊 pod 同现象），未清理（遵守「不得刪除」規則），不影響服務（舊 RS desired=0）。

## 二、證據

### 2.1 起始狀態（14:58 檢查）

| 項目 | 值 |
|---|---|
| 原 deployment image | `…hwyuan-portal-frontend@sha256:9ad6ce46…53f7f`（= ECR tag `lab-amd64`，约 11h 前推送） |
| ECR 既有 tags | `latest`、`lab-amd64`、`lab-slim`（無 v2/v3） |
| 執行中 pod | `frontend-66665967d6-65vpg`（111m，旧映像） |
| frontend 原始碼最后改動 | 14:47（`app/apps/[id]/page.tsx`）；本機 `.next/BUILD_ID` 14:48（BI／AF 已跑過 build） |
| 部署前外部狀態 | `/` 200、`/billing` 200、`/apps` 200、**`/compose` 404、`/login` 404** |
| 節點架構 | 4 節點全 amd64；本機 aarch64 → buildx `--platform linux/amd64` 交叉建置 |

### 2.2 建置與推送

- 指令：`docker buildx build --platform linux/amd64 -t 175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend:lab-amd64-v3 --load .`（frontend/ 目錄；Dockerfile 為 node:22-alpine 多階段，含 `rm -rf node_modules && npm ci` 防宿主機 node_modules 混入）。
- 時程：15:01 開始 → build 階段 `npm ci` 259s／runtime `npm ci --omit=dev` 264s／`npm run build` ✓ Compiled successfully、10/10 靜態頁全過（含新 `/compose`、`/login`）。
- push：首次 `docker push` 回 403（HEAD blob Forbidden，STS 凭證已过期）→ 重新 `aws ecr get-login-password | docker login` 後 push 成功：`lab-amd64-v3: digest: sha256:3ce528d5490a5d2395855420679ebc4dc8f94f669e001bac10f67308da8e75d5 size: 856`。
- ECR login 以即時 get-login-password 重建，未落地任何密碼。

### 2.3 部署（第一次嘗試被 webhook 擋）

- `kubectl set image deploy/frontend frontend=…@sha256:3ce528d5…` 首次失败：Kyverno `vpol.validate.kyverno.svc-fail` webhook `no endpoints available for service "kyverno-svc"`（admission-controller pod 当时正在重启，瞬时性）。稍后确认 endpoints 恢复（10.42.4.4、10.42.3.219:9443），**重试成功**：`deployment.apps/frontend image updated`。

### 2.4 部署（ErrImagePull 與 ecr-pull 重建）

- 新 pod `frontend-666c7f8c7-2rqb9` ErrImagePull：ECR 回 `403 … assumed-role/voclabs/… is not authorized to perform: ecr:BatchGetImage … with an explicit deny in an identity-based policy: …:policy/voc-cancel-cred` → `ecr-pull` secret 内嵌的 STS 凭證已被撤销（voclabs 凭證轮替机制）。
- 处理：以新 `aws ecr get-login-password` 重建 `ecr-pull`（`kubectl create secret docker-registry … --dry-run=client -o yaml | kubectl apply`，密码僅存在命令替換與 secret 內，未写入任何檔案），删除失败 pod 触发重拉。
- 结果：`rollout status` → `deployment "frontend" successfully rolled out`；新 pod `frontend-666c7f8c7-t8hbw` Running 1/1（節點 ip-172-31-0-41），`imageID` = `…frontend@sha256:3ce528d5…8e75d5`，與推送 digest 一致。

### 2.5 console.hwyuan.uk 驗證（15:26，ALB → NodePort 30090 → svc/frontend）

| 路徑 | 部署前 | 部署後 |
|---|---|---|
| `/` | 200 | **200** |
| `/compose` | **404** | **200**（HTML 含 Compose 相关字串 13 处） |
| `/billing` | 200 | **200** |
| `/login` | **404** | **200** |
| `/apps` | 200 | **200** |
| `/admin` | 200 | **200** |

- RS 收斂：旧 RS `66665967d6`／`6d75c54b5f`／`c8c9cbb74` desired=0；新 RS `666c7f8c7` 1/1 ready。
- SSE／日誌／終端為執行期功能（需登入 token＋WebSocket），本次僅驗證頁面與 build 产物含新路由（compose／login 頁從 404→200 证明新映像生效）；带 token 的端到端测试不在本包范围。

## 三、未解決事項

1. **未做带 token 端到端测试**：SSE 串流、日誌 WS、terminal WS 的实际行为需有效 JWT（Cognito 或开发模式）才能验收；本次以「新页面从 404→200＋digest 一致」证明新映像已上线。
2. **`ecr-pull` 凭證会随 voclabs 轮替失效**：本次因 `voc-cancel-cred` explicit deny 导致 ErrImagePull，重建 secret 后解决；**后续任何 pod 重排／新节点拉取都可能再遇到**，建议主代理考虑改用 IRSA／长效凭證或把「重建 ecr-pull」纳入 standard runbook（参见 `lab/FRONTEND-REDEPLOY.md`）。
3. **旧 Completed pod 残留**：4 个 `frontend-66665967d6-*`（8h 前）以 `Completed` 状态残留（与 backend 同现象），依「不得删除」规则未清理；不影響服務，原因【不確定】。
4. frontend 目录**不是 git repo**，映像无法对应 commit SHA；以时间戳＋tag 序（lab-amd64-v3）追踪。
5. ECR 上 `lab-amd64`／`lab-slim`／`latest` 旧 tag 未动（未删除，遵守规则）。