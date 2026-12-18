# WORKPKG-QF2 探測 — QE3 失敗後現狀盤點（唯讀，2026-12-18 ~22:10 +08）

## 結論
- QE3 留低：`stack_deploy.py` 的 env/command 渲染改動（mtime 21:29；portal 目錄**不是 git repo**，无 commit 可查）＋ gitops `c90d301`（backend digest → qe3-20261218）。
- backend 已跑 qe3 映像且健康；ECR `qe3-20261218` 存在（digest `c7f367f7…`，pushed 21:30 +08）。
- **my-stack-db 仍 CrashLoopBackOff（12 restarts）** — QE3「修好 CrashLoop」宣稱未端到端成立。

## 證據
- gitops：working tree 乾淨；`c90d301` 只改 `platform/portal/backend.yaml` digest；chart 無新 env 行（env 支援早已在 `_helpers.tpl:285-293`／`values.schema.json:348-369`，deployment.yaml 本身不含 env）。
- `stack_deploy.py:158-160`：`run_options["env"]`／`["command"]` 渲染已落盤（WORKPKG-QE3 註解在）。
- kubectl：backend pod Running（image digest `c7f367f7…e93`）；`my-stack-db-0` CrashLoopBackOff 12 restarts，log：`Database is uninitialized and password option is not specified`。
- STS env = `[{name: MARIADB_ROOT_PASSWORD}]`（**無 value**）；last-applied annotation 係 `value:""`。
- ArgoCD app parameters 含 `env[0].value=${DB_PASSWORD}`（**字面未解析嘅 compose 變數**）；tenant ns 內無任何 DB_PASSWORD secret。

## 未解決事項
- app spec 有 `${DB_PASSWORD}` 但 live STS 無 value、且 status 仍 Synced【不確定】— 可能 spec 更新未被套用／渲染快取滯後；要强制 sync 先驗證到（属寫操作，唯讀範圍内不做）。
- compose `${VAR}` 插值／secret 注入未實裝 — db env 值為空嘅真正残余缺口（QE3 只修咗 env 传递，無修值来源）。
- QE3 部分輸出被丟；改動範圍只能靠 mtime＋gitops commit 推斷。