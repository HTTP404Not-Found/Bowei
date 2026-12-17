# 工作包 CN：後端映像重建／推送 ECR／部署更新／新路由煙霧測試（2026-12-16）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 任務：把 hwyuan-portal/backend 最新程式碼（含 WORKPKG-V／Z／AK 新增路由）重建映像、push ECR、更新 hwyuan-portal 叢集 deployment，並煙霧測試新端點。
> 範圍：只 build/push 映像、改 deployment image、寫本檔與 `hwyuan/lab/BACKEND-REDEPLOY.md`。**未改任何 backend 原始碼**（唯讀）。
> 環境：docker（buildx，linux/amd64）、AWS_PROFILE=hwyuan（STS 有效，voclabs role）、KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml。
> 全域規則：繁體中文臺灣用字；不寫金鑰。

## 一、結論

- ✅ 新映像 `hwyuan-portal-backend:lab-amd64-v3`（digest `sha256:95bac715…323f`）已建置並推送 ECR。
- ✅ deployment `backend`（ns `hwyuan-portal`）已更新為新 digest，rollout 成功；新 pod `backend-8b45d945f-cg5tx` **Running 1/1**。
- ✅ 煙霧測試：`/health` 回 200 `{"status":"ok","version":"0.1.0"}`；WORKPKG-V／Z／AK 新路由全數註冊（openapi.json 可見），未帶 token 時回 401 `缺少bearer token`（預期的授權行為，非 404，證明路由存在）。
- ⚠️ 前置檢查：`backend/app/routers/` 最後改動為 13:19（streams.py），建置時（14:55 起）已靜止約 1.5 小時，近 20 分鐘內無 backend 檔改動，判定 AL 子代理編輯已結束，才開始 build。

## 二、證據

### 2.1 起始狀態
| 項目 | 值 |
|---|---|
| 原 deployment image | `…hwyuan-portal-backend@sha256:0de471fa…7223`（= ECR tag `lab-amd64`，11h 前） |
| ECR 既有 tags | `lab-amd64`、`lab-amd64-v2`、`latest`（v2 digest `eba77273…` 未部署過） |
| imagePullSecret | `ecr-pull`（108 分鐘前重建，WORKPKG-AB 修過，未過期，本次未重建） |
| 節點架構 | 4 節點全 amd64；本機 aarch64 → 用 buildx `--platform linux/amd64` 交叉建置 |

### 2.2 建置與推送
- 指令：`docker buildx build --platform linux/amd64 -t 175827184138.dkr.ecr.us-west-2.amazonaws.com/hwyuan-portal-backend:lab-amd64-v3 --load .`（backend/ 目錄，Dockerfile 為 python:3.12-slim）。
- pip layer 命中快取（requirements.txt 未變）；`COPY app ./app` 等 layer 重建，含 13:19 前的所有路由改動。
- push 成功：`lab-amd64-v3: digest: sha256:95bac7157f8526dbd636808b4774fddd0560c6d72ff02557f5c7d21e5d4a323f size: 856`。
- ECR login 以 `aws ecr get-login-password --region us-west-2 | docker login` 即時重建，未落地任何密碼。

### 2.3 部署
- `kubectl set image deploy/backend backend=…@sha256:95bac715… -n hwyuan-portal` → `deployment "backend" successfully rolled out`（--timeout=180s 內完成）。
- 新 pod：`backend-8b45d945f-cg5tx`，Running 1/1，image 為新 digest，节点 ip-172-31-0-41。

### 2.4 煙霧測試（port-forward svc/backend 18000:8000）
| 端點 | HTTP | 回應摘要 | 對應工作包 |
|---|---|---|---|
| `/health` | 200 | `{"status":"ok","version":"0.1.0"}` | — |
| `/v1/usage/summary` | 401 | `缺少bearer token` | V（用量） |
| `/v1/apps/{app_id}/domains`（含 POST／`:verify`／DELETE） | 401 | `缺少bearer token` | V（自訂域名） |
| `/v1/quotas/limits`、`/v1/quotas/check` | 401 | `缺少bearer token` | V（配額） |
| `/v1/builds`、`/v1/builds/{job_id}`、`:cancel` | 401 | `缺少bearer token` | — |
| `/v1/stacks`、`:convert`、`:validate`、`:diff`、`:update`、`compose.yaml` | 401 | `缺少bearer token` | — |
| `/v1/apps/{app_id}/logs`、`/v1/apps/{app_id}/attach` | 401 | `缺少bearer token` | AK（1.40） |
| `/v1/account/verification/phone/start`、`/verify` | 401 | `缺少bearer token` | Z（手機驗證） |
| `/v1/catalog/search`、`/templates` | 401 | `缺少bearer token` | AK（1.34） |

openapi.json 路徑清單已核對，上述新路由全部存在；401（而非 404）證明 router 已掛載且 auth dependency 生效。測試後已關閉 port-forward。

## 三、未解決事項

1. **未做带 token 的端到端測試**：401 只證明路由存在與 auth 攔截；實際业务逻辑（建域名、配額計算、logs 串流等）需有效 JWT＋租戶資料才能驗收，不在本包範圍。
2. **舊 ReplicaSet 殘留 pod 狀態異常**：`kubectl get pods` 显示 7 個舊 `backend-887c84957-*` pod 為 `Completed`（0/1，8h／108m 前）。Deployment 正常收斂（新 RS `8b45d945f` 只有 1 個 Running pod），不影響服務，但舊 pod 以 Completed 而非被清除的状态残留【不確定】原因（可能與先前 ecr-pull／image 問題實驗有關），建議主代理留意。
3. **`lab-amd64-v2` tag 从未部署**：ECR 有 v2 digest `eba77273…` 但原 deployment 指向 `lab-amd64`（0de471fa）。本次直接以 v3 覆盖，v2 内容差异【不確定】（无 git repo，无法 diff）。
4. backend 目錄**不是 git repo**（`git status` 失敗），映像无法对应 commit SHA；以时间戳＋tag 序（v3）追踪。
5. frontend deployment 未动（仍 11h 前旧映像）；本包范围仅 backend。
