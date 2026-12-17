# WORKPKG-X3 — docs/DEMO-WALKTHROUGH.md 更新至 2026-12-17 最新實況（真登入真部署真操作）

日期：2026-12-17（完成約 09:45 CST）
範圍：**只動文件** — 改寫 `docs/DEMO-WALKTHROUGH.md`（旧 159 行 → 新 338 行）＋新增本檔。
紅線遵守：不改任何 CODE／gitops／集群資源；不改 `STATUS-MATRIX.md`；文件中無任何金鑰、憑據、token 內容（grep 掃描 CLEAN）。

---

## 1. 做了什麼

1. **讀**：旧版 `docs/DEMO-WALKTHROUGH.md`（159 行，SW 12-16 05:23 初版，全文讀齊）＋工作包 V1b／V4／V5／V3／UC／UB／TB／W1／W3／SC／RI／RH1／RO／FQ／FINAL-URLS／FRONTEND-ROUTES。
2. **Live 驗證**（12-17 08:24–09:45 CST，curl／kubectl／backend 日志／live JS chunk／真 token SRP）：
   - **公網入口矩陣**：console `/`・`/login`・`/deploy`・`/apps`・`/billing`→200；`/api/health`→200（`/api/healthz`・`/openapi.json`→404）；`admin.hwyuan.uk`→302→operators Hosted UI；`console/admin*`→403（設計性：ALB W1＋Traefik `console-admin-deny` middleware 双保险）；`cloud.hwyuan.uk` HTTPS→**404**（憑證 `CN=TRAEIK DEFAULT CERT`）／HTTP→200；`whoami.apps.hwyuan.uk`→200（真 LE 憑證）。
   - **後端真接線**：deploy env 六項全真（`ARGOCD_BACKEND=direct`、`K8S_EXEC_BACKEND=kubernetes`、`K8S_APP_OPS_BACKEND=kubectl`、`K8S_LOG_BACKEND=kubectl`、`COGNITO_ADMIN_BACKEND=boto3`、`NODE_SYNC_ENABLED=true`）；images backend `sha256:7ef5ebe5…`（v3-20261217-r4，含 `k8s_exec_real.py`）／frontend `sha256:0b95203a…`（Next 15.1.6）。
   - **真 token 链路**：`srp_test.py` 重新核發（SRP OK、sub `28e123b0-…`）→ `GET https://console.hwyuan.uk/v1/apps`→**200**（租戶內 1 筆殘留 `rz-pvc-check`）；無 token→401 `{"detail":"缺少bearer token"}`。
   - **WS 決定性實測**：真 token 經 console 網域 Upgrade `/v1/apps/…/logs` → backend 日志 `"WebSocket …" [accepted]`＋`connection open`＋curl 收到 0x81（FIN＋text）首幀 → **瀏覽器 logs／terminal WS 路徑可用**；先前全 403 根因＝**token 過期**（`_authorize` 在 `accept()` 前 close→Starlette HTTP 403，`streams.py:122` docstring 一致）；`next.config.mjs`「rewrites 不代理 WS」註解對 `/v1/*` 直達路徑不適用（已过时）。
   - **源码契约**：`streams.py` `_bearer_from_websocket`:92–112（header 優先、`?token=*** query 次之，明载给前端 `wsUrl()`；query token 可能落入存取 log 之安全註解）、`app_logs`:201–253（`hello`→`log`×N→`stream_end` 幀契約、`tail`≤5000、`follow`）、`app_attach`:403（audit `app.attach`、非 interactive→400、mock→501）。
   - **Live chunks**：詳情頁 `page-3ba20099293c0076.js`＝33,818 B（重啟×5／run-job×1／`:restart`×1／`:run-job`×1／terminal×3／logs×9／attach×21／刪除×3／預覽×3→控件全接線）；admin overview chunk 固定示意文字原文（UA10-B5「不得作為營運決策依據…以 kubectl get nodes 為準」）＋錯誤態 catch 行為；nodes chunk 四端點。
   - **集群**：5 節點全 Ready（RKE2 v1.37.3+rke2r1）；`t-test/ecr-pull` 已於 2026-12-16T19:58:14Z 重建；3 個 `jobrun-*` pod Completed；`demo-nginx` 本輪 label 選不到 pod（先前 CrashLoopBackOff）。
   - **09:2x–09:3x 短暂 Lab 擾動**：SSM tunnel process 死亡（`TargetNotConnected`）＋公网 ALB 502/504/000 → `awslab-sync`（creds 续至 13:30 CST）＋`ssm-k8s-tunnel.sh restart` → 公网复测 **200/200/200**、5 節點 Ready、無數據丟失 → 已寫入手册 §0.3 作為復发处置指引。
3. **改寫 `docs/DEMO-WALKTHROUGH.md`**（159→338 行）：
   - §0 環境狀態：公開入口表／後端六項真接線／Lab 維護口径／Demo 前檢查清單。
   - §1 路徑 A 瀏覽器主流程 **A1–A11**：登入（PKCE）→租戶建立→`/apps`→`/deploy` 選方案→等 pod→URL→logs WS→terminal WS→重啟→run-job→縮放/預覽/metrics/刪除；每步含預期畫面／HTTP code／常見錯誤。
   - §2 路徑 B API 流程：token 取得（含 `srp_test.py` 落地警告）＋**20 條步驟表**（12-17 實測 code）＋錯誤速查（401/403/404/405/422/WS 403/500）。
   - §3 admin 5 頁（真路由真 API 矩陣）＋invites 真 Cognito＋W3 缺口誠實標注。
   - §4 cloud.hwyuan.uk（HTTPS 404 現況）與 `*.apps` 真 LE 憑證＋URL 速查表。
   - §5 **14 條已知限制**（Demo 話術）；§6 路徑 C helm 保底（降級為异常時使用）；附 Demo 日快速清單。

## 2. 关键修正（旧手册 → 12-17 實測）

| 項目 | 旧手册 | 實測修正 |
|---|---|---|
| 部署 | FAIL-1「只建檔、不部署」 | V1b E2E 真部署端到端（POST 201→pod Running→URL 200→logs→DELETE 204；pytest 781） |
| `:restart` | 「只遞增 restart_count、不真重建」 | 真 rollout restart（V4：pod UID 變更；`rz-pvc-check` restart_count=4） |
| `:run-job` | 未接線 | 真 Job（V4：`jobrun-*` Succeeded；詳情頁 chunk `:run-job` 接線实证） |
| terminal | 「echo 骨架」 | 真 exec（V4 hello `exec=kubernetes`；env `K8S_EXEC_BACKEND=kubernetes`；r4 image 含 `k8s_exec_real.py`） |
| logs／terminal WS | 「瀏覽器 WS 403 未解」（FQ 列未解決） | 真 token 經 console `[accepted]`＋`connection open`＋0x81 首幀实測；403＝token 過期鉴权拒绝（非 transport 缺陷） |
| attach | 501 | 源码＋image＋env 已證接線（kubernetes→真 exec）；本輪未以真 token live 復驗→手册诚实标注 |
| 重啟按鈕 | 「尚未支援、佔位」 | 詳情頁 chunk 實測接線（重啟×5） |
| 健康檢查 | `/api/healthz` 200 | `healthz`→404；用 `/api/health`（200）；`openapi.json`→404 |
| admin 入口 | （经 console） | `console/admin*`→403 設計性阻擋；只走 `admin.hwyuan.uk`（302→operators Hosted UI） |
| token 腳本 | 「不寫下明文」 | `srp_test.py` 实际寫 `token_test.json`（0600、不印出）＋重設 test 密碼（隨機不可 recovery）→修正＋Demo 後刪檔提醒 |
| cloud.hwyuan.uk | HTTPS 200（RI 旧记录） | HTTPS **404**（`CN=TRAEIK DEFAULT CERT`）／HTTP 200 |
| demo-nginx URL | 200 | 本輪 CrashLoopBackOff→label 選不到 pod；改用 `whoami.apps`（200）與新部署作示例 |
| `docker-run/parse` | （未详） | body 必含 `command` 欄位；只送 image→**422** 实測 |
| `subdomains/check` | `?name=` query 形式 | 路徑參數 `/check/{name}`（公開 200；query 形式→404） |
| W3 端點 | （假設已部署） | `control-plane`／`nodes/{id}/pods`／`autoscaling/groups`→**404**（三度復驗）→admin 佔位／錯誤態诚实标注 |
| Lab 稳定性 | （未記） | 09:2x–09:3x SSM＋ALB 短暂擾動→tunnel restart 恢复 200/200/200→§0.3 处置指引 |

## 3. 改了哪些檔

- `docs/DEMO-WALKTHROUGH.md` — 改寫（159 行→**338 行**，27.5 KB，mtime 12-17 09:41+）。
- `docs/WORKPKG-X3.md` — 新增（本檔）。
- 其他零改动：无 CODE／gitops／集群资源变更；`STATUS-MATRIX.md` 未动。

## 4. 是否通過驗證

**PASS（本輪實測支撑）**：
- 公網入口矩陣（console 5 頁 200／health 200／admin 302／console admin 403／cloud HTTP 200＋HTTPS 404／whoami.apps 200）— curl。
- 後端六項真接線 env — kubectl deploy env。
- 真 token→`GET /v1/apps` 200；無 token 401 — curl（SRP 链路）。
- **WS 經 console 真 token→`[accepted]`＋`connection open`＋0x81 首幀** — backend 日志＋curl 字节。
- `streams.py` 双 token 来源／logs 幀契約／attach 契約 — 源码 read。
- 詳情頁／admin 页 live chunk 控件與文案 — chunk fetch＋grep。
- `t-test/ecr-pull` 12-16 重建；`jobrun-*` Completed；5 節點 Ready — kubectl。
- 文件紅線：無金鑰／憑據／token 內容 — grep 掃描 **CLEAN**。
- 扰動後恢复：公网 200/200/200 — curl（09:4x）。

**FAIL／未驗（誠實標注，手册已对应标注）**：
- attach 真 token live 復驗未做（源码＋image＋env 已證；V4 E2E terminal 已 PASS）→手册 §5.4 標注。
- 经 console `/api/v1/*` 前缀端點矩陣 code 两轮输出被 pruned（未取得可引用 code）→手册示例改用已实证之 `/v1/*` 路径，`/api/v1/*` 仅写已证者。
- WS `log`／`stream_end` 幀內容未逐幀取回（握手＋hello 已证；V4 E2E 已证幀契約）。
- cloud.hwyuan.uk HTTPS 404 待挂 LE 憑證（修复未做，范围外）。
- W3 三端點 404（alembic `b7d2e9f4a1c6` 未進 image，范围外）。
- V1b 三檔修復未 rebuild 進 image（DELETE 後同名重建仍 500，范围外）。
- `demo-nginx` pod 现况待确认（本輪 label 選不到）。
- test 帳號密碼已被 `srp_test.py` 重設（隨機）→瀏覽器登入 Demo 需整合者先重設已知密碼（手册 §1 警告）。

## 5. 給整合者的建議

1. Demo 前若要瀏覽器登入：`aws cognito-idp admin-set-user-password` 把 test 帳號设为已知密碼（线下的、勿入文件；**切勿动使用者本人帳號**）。
2. 重 build backend image 纳入 V1b 三檔修復（避免 DELETE 後同名重建 500）。
3. cloud.hwyuan.uk websecure 挂 LE 憑證（修 HTTPS 404）。
4. 部署 W3（control-plane／nodes pods／autoscaling）消除 admin 错误態。
5. 清理 `t-test` 殘留（`rz-pvc-check` creating 记录、`demo-nginx`）避免 Demo 混淆。
6. Demo 後刪 `~/.hermes/profiles/mian/cache/scratch/sw/token_test.json`。
7. id token 效期短→Demo 中途過期（API 401／WS 403）就重新登入或重跑 `srp_test.py`。
8. Lab 09:2x 型短暂扰動（SSM 断＋ALB 502）会复发→照手册 §0.3 处置（awslab-sync＋tunnel restart）即可恢复。

## 6. 参考数据

- 测试数演进：674（UC）→704（V5）→751（V4）→768（W3）→**781（V1b，最新）**。
- Demo 帳號：`test@example.com`（sub `28e123b0-30c1-70c4-4a31-5ce4291e0ace`、tenant `56b7e7f0885d40f0ba95e94e6f2afbc1`、ns `t-test`、quota 5）。
- 租戶池：`us-west-2_XAPWZNwj1`／client `43imsqu445q9202lagpnidgnu1`（code＋PKCE S256）；operators 池：`hwyuan-operators`／`us-west-2_zc4kk53iw`／群組 `ops-admin`／client `78pnhqbog7fsfcla5aqpkcou9p`。
- 已验证部署映像：`…docker-hub/library-nginx@sha256:fce2b71d84902b403d4049ba71a7d04131a6f22e9d3229bca6bbd9e9bb367b3e`（ECR 内为 OCI single manifest，以 digest 引用）。
- LE 憑證：`*.apps.hwyuan.uk` 至 2027-03-16；5 節點；RKE2 v1.37.3+rke2r1；account `175827184138`／us-west-2。
