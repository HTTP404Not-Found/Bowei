# WORKPKG-QE2 probe：my-stack 現況＋/compose「設定」入口＋/apps 結構（唯讀）

日期：2026-12-18｜KUBECONFIG=lab/kubeconfig.yaml（SSM tunnel 需先 `lab/ssm-k8s-tunnel.sh start`）｜DB：hwyuan-portal/backend pod /data/app.db

## 結論
1. **db 仍 CrashLoopBackOff**（44 restarts）：definition JSON **有** env（`MARIADB_ROOT_PASSWORD=*** 但 db StatefulSet `env=None`——`stack_deploy.build_spec` 不渲染 service env（印證 QY1 L24-26 已知限制）。
2. **/compose 沒有「設定」入口**：堆疊列只有 編輯／匯出／刪除；無 env 編輯 UI、無服務詳情、無 /compose/[id] 頁。
3. **my-stack 放不进 /apps**：/apps 只吃 `GET /v1/apps`（apps 表），無 stacks 聯集（QA2 已證）。

## 證據
1. Pods（ns t-c8818350d02170d02680）：web Running(1r)/cache Running(0r)/**db-0 CrashLoopBackOff(44r)**；另有 my-stack-app/redis Running（舊 stack 7b7177c3 殘留，該列 status=error）。
2. DB：最新 stack `65b5268c`（running，updated 2026-12-18 10:12:15），definition db 服務 `env={'MARIADB_ROOT_PASSWORD': '***'`；`kubectl get sts …my-stack-db -o json` → `env: None, envFrom: None`。db 容器 log：`Database is uninitialized and password option is not specified`。
3. stack_deployments：最新 `7ba44928`（10:10→10:12）**succeeded**——因使用者編輯後 db `container_ports=[]`，健康門檻無 port 可等；前一次 09:30 deployment failed（`部署健康等待逾時（240s）`，當時 db 有 ports [3306]）。「running/succeeded」≠ db 真的健康。
4. `frontend/app/compose/page.tsx`（957 行）：「我的堆疊」表 L854-895，操作欄 L879-888 只有 編輯／匯出／刪除；編輯器 L486-490 為原始 JSON `{services, volumes}`，型別 `StackUpdatePayload.services[].env` 存在（lib/api.ts L1106）→ 理論上手改 JSON 可帶 env，但無專屬 UI，且改了也不会被 build_spec 渲染。`ls frontend/app/compose` 只有 page.tsx（無 [id]）。
5. `frontend/app/apps/page.tsx`（200 行）：欄位 應用／狀態／網址／副本／每個副本／本月費用（L154-160）；每列 Link `/apps/{id}`（L167）；全頁無 stacks 引用（grep 'stack' 僅 CSS class）。

## 未解決
- 要让 env 生效：需改 `stack_deploy.py` build_spec 渲染 env（QY1 範圍），否則 UI 加「設定」也只是寫進 definition 無效。
- 要把 stack 放 /apps：需後端 /v1/apps 聯集 stacks（或獨立路由）＋前端改頁；console.hwyuan.uk/apps 的 subdomain 網址_stack 定義無此欄位，需另行規劃。
- 舊 stack 7b7177c3（status=error 未刪除）的 my-stack-app/redis pods 仍在跑，佔資源。