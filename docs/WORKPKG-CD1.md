# WORKPKG-CD1 — 緊急 rollback frontend：修「Invalid client id」（bz7 r1 clientId 被遮罩成 `***`）

> 日期：2026-12-17（完成時點 21:02 +0800）。
> 環境：KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`，namespace `hwyuan-portal`。
> 任務：live frontend 為 `bz7-20261217-r1`（`sha256:31e006b3…`），其 JS chunk 內
> `clientId:"***"`（build-arg 遭命令列遮罩成字面佔位符）→ Cognito 報 Invalid client id。
> 立即 pin 回上一个-good 映像 `ca1-20261217`（UI rewrite＋正確 client id）。

## 1. 結果（一句話）

frontend 已 pin 回 `ca1-20261217` 完整 digest
`sha256:9a84127f7dcebeec6d021f7c68c2bf951d21321993593d56da529a6afb108e49`，
rollout 完成、single pod Running，**chunk clientId 驗證通過、/login 200、無「尚未設定 Cognito」**。

## 2. 時序（含與 BZ7 包的竞态）

| 時點（約） | 事件 |
|---|---|
| ~20:11 | BZ7 r1（`31e006b3…`）build/rollout——clientId 被遮罩成 `***`，登入壞 |
| ~20:2x | CA1 包 rollout `ca1-20261217`（`9a84127f…`），驗證通過（見 WORKPKG-CA1.md §4） |
| ~20:5x | 本包開工時 live spec 仍為 r1（`31e006b3…`，坏映像） |
| ~20:5x | **BZ7（經 steer）開始自救**：① `rollout undo` 回 ca1 tag（RS `frontend-65bb6fdfc4`）；② 以 `scripts/build-frontend.sh` 重建 **`bz7-20261217-r2`（`1b1e388a…`，build-arg 寫在檔內不經命令列）** 並 `set image` rollout（RS `frontend-7645477459`，pod `dpsbf`）——見 hwyuan-portal/docs/WORKPKG-BZ7.md |
| ~20:54 | **本包 CD1**：`kubectl set image` 以 ca1 **完整 digest** 下pin（RS `frontend-855b659f99` rev 42），覆盖 BZ7 r2 |
| 21:02 | 最終確認：spec/digest/pod/內容全數通過；無新 rollout 事件 |

## 3. 執行動作

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
# ca1 完整 digest 來源：先前 running pod（frontend-65bb6fdfc4-mvwts，image=:ca1-20261217 tag）
# 的 containerStatuses.imageID（節點实际拉取結果，權威）；AWS CLI 憑證已過期無法查 ECR API
kubectl -n hwyuan-portal set image deploy/frontend \
  frontend=175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-frontend@sha256:9a84127f7dcebeec6d021f7c68c2bf951d21321993593d56da529a6afb108e49
kubectl -n hwyuan-portal rollout status deploy/frontend   # → successfully rolled out
```

- 新 RS `frontend-855b659f99`（revision 42），pod `frontend-855b659f99-2cc47` 1/1 Running。
- 旧 RS（r2 `7645477459`、ca1-tag `65bb6fdfc4`、r1 `cdbdc4587`）全數 scale down。
- **未改任何原始碼／Helm／gitops 檔**；僅集群操作＋本文件。

## 4. 驗證（21:02 +0800，全數通過）

| 項目 | 結果 |
|---|---|
| deploy spec image | `…hwyuan-portal-frontend@sha256:9a84127f7dce…108e49`（digest pin，非 tag）✅ |
| active RS | `frontend-855b659f99` rev 42，replicas=1，template 同 digest ✅ |
| pod | `frontend-855b659f99-2cc47` Running 1/1，0 restarts ✅ |
| 容器內 chunk | `/app/.next/static/chunks/690-c93be8f6432520c5.js` 含 `43imsqu445q9202lagpnidgnu1`；全部 chunks **無** `clientId:"***"` ✅ |
| `https://console.hwyuan.uk/login` | HTTP **200**；`尚未設定 Cognito` 出現次數 = **0** ✅ |
| 公網實際派發 chunk | `/_next/static/chunks/690-c93be8f6432520c5.js`（8,248 bytes）：正確 clientId ×1、`***` ×0 ✅ |
| 覆盖監控 | 本包 rollout 後觀測窗口（含 45s sleep + 其後多次查詢）無其他 package 新 rollout 事件；frontend deployment 最後事件即本包之 scale up/down ✅ |

## 5. ArgoCD / 竞态確認（任務 step 2）

- ArgoCD app `platform-portal`（autoSync）資源清單**只含 backend**（Namespace/PVC/Service/SA/Deployment-backend/RBAC），
  **frontend deployment 不在其內**；gitops repo（`hwyuan-gitops`）grep 無任何 frontend image 引用
  → kubectl 直改 frontend **不會被 ArgoCD 回滚**。
- 此刻确有其他包在動 frontend：**BZ7 經 steer 已自救**（undo ca1 tag → 重建 r2 `1b1e388a…` 並 rollout），
  時序上落在本包開工前後；本包依任務指示以其後動作（ca1 digest pin）為最終狀態。
- **治理注意**：BZ7 文件稱 r2 為其「最終上線」映像；CD1 任務指示 pin ca1。兩映像 clientId 皆正確
  （BZ7 文件自證 r2 chunk `690-c93be8f6432520c5.js` 含正確 client id）。若 parent 後決定要 r2 上線
  （例如需要 ca1 build 之後的 tree 變更），需另行 re-pin——超出本包範圍。
  （frontend 源樹自 ~20:30 後未見變動，r2 與 ca1 內容應幾乎一致，僅 build metadata 異。）

## 6. 異常與遗留（不影響驗收，誠實记录）

1. **imageID 报告異常**：running pod 的 `spec.containers[0].image`、RS template、kubelet `Pulled` event
   全部為 `@sha256:9a84127f…`（ca1），但 `containerStatuses[0].imageID` 報告 `@sha256:1b1e388a…`（r2 digest）。
   节点無 crictl/ctr 可查、AWS 憑證過期無法對 ECR 核對，未能定案。
   **內容驗證（§4）顯示實際派發內容正確**，且 r2≈ca1（同源樹重建），故該異常不影響正確性；
   若需嚴格映像身分，建議後續在節點重啟／pod 重建時观察 imageID 是否收敛，或查 kubelet/containerd 版本已知 bug。
2. AWS CLI 憑證 `ExpiredToken`（`aws sts get-caller-identity` 失敗）→ 無法用 ECR API 佐證 digest；
   ca1 digest 改取自節點實際拉取結果（pod imageID），可信。
3. r1 坏映像（`31e006b3…`）已下線；ECR 中 tag 仍在，建議後續標記報廢（BZ7 文件已記錄廢回溯）。

## 7. 修改檔案清單

- 新增：`docs/WORKPKG-CD1.md`（本檔）。
- 集群：`deploy/frontend` image → ca1 完整 digest（唯一變更）。
- 無其他檔案修改；scratch 暫存（rs.json/login.html/chunk690.js 等）在
  `~/.hermes/profiles/mian/cache/scratch/`，24h 自動清理。