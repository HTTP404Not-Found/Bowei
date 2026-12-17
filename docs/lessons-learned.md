# Lessons Learned — 多子代理建置回顧（2026-12-16）

> 來源：`docs/kyverno-lab-notes.md`、`docs/REVIEW-2026-12-16.md`、`docs/QA-FIXES.md`、`docs/GITIGNORE-NOTE.md`、`docs/LINK-CHECK.md`、`docs/TEST-RUN-2026-12-16.md`、`docs/known-issues.md`、`lab/*.md`（APPLY_STATE／IMG-COMPAT／CLUSTER-STATUS／SITE-STATE／DEPLOY_STATE／RDS-STATE／AWS_RESOURCES 等）。
> 格式：每條＝坑 → 影響 → 修法／建議。分三類：Lab 坑、工具坑、流程坑。
> 本檔僅記錄，不含任何金鑰或凭据。

## 一、Lab 坑（AWS Learner Lab／RKE2 環境）

### 1. 節點根碟只有 ~7–8GB，跑不動多 workload
- **坑**：4 節點根碟僅 ~7.2GB，kubelet `evictionHard 5%` 持續觸發；平行 workload 同時寫入，可用量在 130MB–1.7GB 間抖動。
- **影響**：DiskPressure 風暴——Evicted pod 三分鐘內從 887 成長到 1270；mongo:7 解壓失敗（no space left）；隔離測試 T1–T3 全 BLOCKED。
- **修法／建議**：根碟擴至 ≥20GB，或先 SSM 清 apt cache／舊映像／journal；把 `kubectl describe node | grep DiskPressure` 與 Evicted 計數加入定時健康檢查；新 workload 部署前先確認磁碟水位。

### 2. Kyverno failurePolicy=Fail 在 controller 死掉時鎖死全叢集（最致命）
- **坑**：Kyverno 3 副本全被 Evicted，但 `mutate/validate.kyverno.svc-fail` webhook 註冊還在且 failurePolicy=Fail、無 endpoints。
- **影響**：fail-closed——所有 create/patch/delete 回 InternalError；連「清理 Evicted pod」這個救援操作本身也被擋，形成死鎖；653+ 殘骸與 namespace 無法清除，NodePort 入口（rke2-traefik）全 Evicted。
- **修法／建議**：Lab 一律用 failurePolicy=Ignore 或單副本＋Ignore 組合；**安裝前**先寫好救援 Runbook（直接刪 webhookconfiguration 物件繞過 admission，見 kyverno-lab-notes §4d）；先證後裝（磁碟水位＋webhook 健康 endpoints）。

### 3. 小規格節點上開 HA 多副本只是放大問題
- **坑**：Lab 無 HA 需求，Kyverno 卻以 3 副本部署。
- **影響**：磁碟與資源壓力 ×3，加速 DiskPressure 與驅逐連鎖。
- **修法／建議**：Lab 環境 `replicas=1`＋resources 設小（如 cpu 100m／mem 256Mi）；省略反親和。

### 4. RKE2 `node-external-ip` 導致 ClusterIP 不通、CNI 起不來
- **坑**：config.yaml 設 `node-external-ip` 後，kube-proxy 把 `10.43.0.1:443` endpoint 指向公網 IP:6443，節點自身 hairpin 不通。
- **影響**：canal install-cni init 逾时 → Canal CNI 起不來 → 全部 node NotReady。
- **修法／建議**：此環境**不要設** `node-external-ip`；只保留 `tls-san`（公網 IP 供本機 kubectl）；出問題時移除該欄位＋restart rke2-server，先救 control-plane 再等 worker endpoint 刷新。

### 5. userdata 階段 IMDS 回空 → rke2-server 啟動卡死
- **坑**：開機指令拿 IMDS 中繼資料回空，config.yaml 的 node-external-ip 成了空字串，rke2-server 卡在 `invalid node-external-ip: invalid ip format ''`。
- **影響**：control-plane 起不來，整叢集初始化停滯。
- **修法／建議**： userdata 不要依賴開機當下的 IMDS；失敗後用 SSM 直接改写 config.yaml 修復；啟動後立即看 rke2 日誌確認綁定位址。

### 6. ECR `latest` 鏡像是 arm64，節點全 amd64
- **坑**：本機開發環境是 arm64，推上 ECR 的 `latest` 為 arm64；RKE2 節點全 amd64。
- **影響**：`no match for platform in manifest`，pod 拉不到鏡像。
- **修法／建議**：交叉建置 amd64 鏡像（Dockerfile 零 RUN pure cross-build；後端 pip `--platform manylinux x86_64`、前端 standalone build＋x64-musl 原生套件替換），推獨立 tag（`lab-amd64`／`lab-slim`），**不動 `latest`**。

### 7. qemu binfmt 損壞，無法在 arm64 上跑 amd64 容器
- **坑**：本機 qemu binfmt 已壞，buildx 模拟執行失敗。
- **影響**：無法用 emulation 建 amd64 鏡像。
- **修法／建議**：改純交叉建置（零 RUN Dockerfile）；不要依賴 qemu 模拟路徑。

### 8. 大鏡像「pull→disk eviction」惡性循環
- **坑**：frontend 舊鏡像壓縮 159MB、解壓 ~500MB，在 7GB 根碟上反复 pull 又立刻被驱逐。
- **影響**：4 台 DiskPressure=True，部署失敗並加重磁碟壓力。
- **修法／建議**：鏡像瘦身（Next.js `output: 'standalone'`，131.7MB→解壓 ~110MB）；`crictl rmi --prune` 清 containerd 無用鏡像（SSM RunShellScript 批次跑 4 台）。

### 9. 節點 SSH（22 port）不可達，只能走 SSM／kubelet proxy
- **坑**：Lab 節點 SSH timeout，無法直接上機看磁碟佔用。
- **影響**：無法確認 3–4GB 磁碟去向；只能靠 `kubelet /proxy/stats/summary`、`/proxy/configz`、events API 間接觀測。
- **修法／建議**：預設以 SSM RunCommand 為上機通道（文件檔名是 `AWS-RunShellScript`，**不是** AWS-RunShellCommand）；觀測面靠 kubelet proxy API。

### 10. Learner Lab 硬限制：IAM role/user 與 CloudFront 不可用
- **坑**：Lab 帳號 implicitDeny 建 IAM role/user；CloudFront 整個服務 AccessDenied。
- **影響**：0.9 GitHub OIDC、0.19 節點角色、1.2a 自架 IRSA、1.65 site（S3＋CloudFront＋ACM）全部本機不可行。
- **修法／建議**：這類任務標記「本機無法」而非硬做；程式碼保留、正式帳號執行；把限制寫進 STATUS-MATRIX 與結案報告，避免後人不踩。

### 11. 大 ConfigMap 超過 `kubectl apply` annotation 上限
- **坑**：site 站點 ConfigMap 758KB，超過 last-applied-configuration 的 256KB 上限；且 ConfigMap key 不可含 `/`。
- **影響**：一般 apply 直接失敗；巢狀目錄結構無法用 key 表達。
- **修法／建議**：改用 `kubectl apply --server-side`；key 扁平化（`assets__diagrams__xxx.svg`）＋Deployment volume `items` 映射回巢狀路徑；binary（woff2）走 `binaryData`；單一 ConfigMap 控制在 1MB 以內。

### 12. Deployment YAML env 語法錯誤讓 backend 直接 crash
- **坑**：`backend.yaml` 中 `APP_ENV` 无 value、`DATABASE_URL` 重複 value 鍵，實際值變成 `"production"`。
- **影響**：backend crash，ready 不過。
- **修法／建議**：manifest 提交前做 YAML lint／dry-run；env 用 `name/value` 成對寫法，避免重複鍵；部署後必看 pod log 與 readiness，不要只看 `kubectl get pods` 的 Running。

### 13. RDS 建立與驗證的順序坑
- **坑**：账号原本無任何 DB subnet group；`describe-orderable-db-instance-options` API 逾時。
- **影響**：不建 subnet group 就無法建 instance；查詢逾時一度誤判失敗。
- **修法／建議**：先建跨 AZ subnet group（Status=Complete）再建 instance；輪詢 status 到 available；連通驗證用 SSM 在 VPC 內做 DNS＋TCP 測試（control 節點無 psql，别假設有）；密碼用 `--manage-master-user-password` 交 AWS 管理，文件與程式不落地明文密碼。

## 二、工具坑（測試／建置／驗證環境）

### 14. operators 無 pyproject/requirements，pytest 從 repo 根跑會爆
- **坑**：`hwyuan-operators/` 原無任何 pyproject.toml／pytest.ini；元件測試依賴 cwd。
- **影響**：`pytest app-reconciler/tests` → `ModuleNotFoundError: No module named 'app_reconciler'`；測試無統一入口，QA 重驗困難。
- **修法／建議**：各元件目錄加統一 `pyproject.toml`（`[tool.pytest.ini_options] pythonpath = ["."]`，不改任何程式碼）；QA-FIXES 實測 10 元件合計 252 passed。

### 15. Agent 子環境 PYTHONPATH 污染，遮蔽測試 fixtures
- **坑**：agent 子環境 PYTHONPATH 含 `/home/ubuntu/.hermes/hermes-agent`，其 `tests/fixtures` 套件遮蔽 abuse-worker 自己的 `tests.fixtures`。
- **影響**：abuse-worker 一度 15 failed（`AttributeError: module 'tests.fixtures' has no attribute 'FINDING_CRYPTOMINING'`），差點被誤判為 repo bug。
- **修法／建議**：跑測試前清除／隔離 PYTHONPATH；先確認「環境問題 vs 程式問題」（清 PYTHONPATH 後 28 passed，程式碼未改）。

### 16. 工具不在預設 PATH、指令語法不一致
- **坑**：`go` 不在 PATH（需 `/usr/local/go/bin`）；`helm`/`kyverno`/`kubectl` 在 `~/.local/bin`；`kyverno --version` 不支援。
- **影響**：腳本與 QA 第一次執行常以 command not found 失败；版本查詢語法猜錯。
- **修法／建議**：環境註記寫進文件（TEST-RUN 已做：`export PATH=/usr/local/go/bin:$HOME/.local/bin:$PATH`）；kyverno 用 `kyverno version`；各子任務回報工具版本與路徑。

### 17. 「宣稱通過」與「可重驗」的落差
- **坑**：QA 階段本機無 `go` binary，node-attestor／compose-converter 的 Go 測試宣稱無法重驗；kyverno CLI 測試宣稱也未重驗；helm 存在但只做了 jsonschema 驗證。
- **影響**：結案可信度打折——REVIEW 只能記「無法重驗」，不能背書。
- **修法／建議**：宣稱測試通過時必附指令＋實際輸出；QA 報告區分「重跑通過」「僅核對檔案存在」「無法重驗」三級；缺工具就明確寫出來，不要模糊帶過。

### 18. Kyverno CLI 測試產物誤存成檔名 `yaml`
- **坑**：`policies/kyverno/yaml`（835 bytes、mode 600）是 CLI 測試過程誤存的產物，未被任何 kustomization 引用。
- **影響**：髒檔混入 gitops repo，git init 會誤納入。
- **修法／建議**：CLI 測試輸出指定路徑；定期掃描 repo 内無附檔名／未引用檔；QA-FIXES 已確認無引用後刪除。

## 三、流程坑（多子代理協作與文件一致性）

### 19. STATUS-MATRIX 與元件級 STATUS 互相矛盾
- **坑**：1.37 矩陣記「未開始／無 STATUS」，但 dispatch-engine/STATUS.md 存在且 30 測試通過；1.38 在 app-reconciler 記「完成 ✅」、在矩陣與 portal backend 記「未做／部分」——同一任務兩處結論相反。
- **影響**：P0 等級可信度問題；後續任務依矩陣派工，會派到已完成的工作。
- **修法／建議**：矩陣只做索引、不做事實來源；每個任務狀態Changes 要同步回矩陣並附依據路徑；跨元件任務（如 1.38）明確定義 DoD 範圍（元件邏輯 vs 含 Argo CD 接線），三處文件統一說法。

### 20. 結案報告浮誇宣稱（helm-unittest、目錄數）
- **坑**：結案報告宣稱 charts 含 helm-unittest，實際不存在（generic-app 自己的 STATUS-FOLLOWUP 承認未做）；platform/ 宣稱 10 個子目錄、實際 14 個。
- **影響**：獨立 QA 一查就破，整份報告可信度受累。
- **修法／建議**：報告交付清單逐項對照實際檔案（`find`/`ls` 計數）；沒做就寫「未做」；QA 審查（REVIEW）应设為結案前必跑關卡，而非事後補。

### 21. 根 STATUS.md 嚴重過時，誤導後續任務
- **坑**：operators 根 STATUS.md 宣稱「純 Go、無外部依賴」，且「尚未實作」清單列著 11 個已存在的 Python 元件目錄。
- **影響**：新子代理讀到舊資訊，可能重做已完成的元件。
- **修法／建議**：新增元件時同步更新根 STATUS；「尚未實作」清單每次完工勾銷；QA 用 `ls` vs STATUS 清單比對（REVIEW F3 模式）。

### 22. repo 普遍缺 .gitignore，髒檔與 secrets 有外流風險
- **坑**：6 個 repo 只有 1 個有 .gitignore；tree 内散落 `.venv/`、`__pycache__/`、`.next/`、`dev.db`、`.pytest_cache/`；kubeconfig（含 client token）等凭据类檔案若 git init 會全被納入。
- **影響**：一旦 commit，秘密與 Build 產物進版本歷史。
- **修法／建議**：每 repo 標準化 .gitignore（Terraform state、.env、kubeconfig*、*.pem、*.key、.venv、node_modules、__pycache__ 等）；GITIGNORE-NOTE 已補齊 6 repo（16–22 條有效規則）；kubeconfig 一律 chmod 600 且不入 repo。

### 23. 多子代理同時寫同一個 Lab 叢集，互相干擾
- **坑**：CLUSTER-STATUS 快照期間「另一代理在活動」，Evicted 數字三分鐘內暴增；img-compat 壓測與 site 部署、portal 部署共用 4 台小節點。
- **影響**：churn 掩蓋真實狀態；快照數據難以判讀；某代理的故障（Kyverno）封鎖了其他代理的救援路徑。
- **修法／建議**：寫入類操作（apply/delete/scale）尽量序列化或分 namespace 隔离；每个子任務声明 scope（唯讀觀察 vs 可寫）與「不得刪除任何資源」邊界；快照记录观測時間與「期間他人可能活動」註記；完工後清自己的殘骸。

### 24. 修復過程没有即時记录，事后只能重建時間線
- **坑**：RECOVERY.md 不存在；Kyverno 事故的修復指令與時間戳散在各文件，kyverno-lab-notes 的時間線靠交叉整理、非精確秒級。
- **影響**：Runbook 無法直接重放；下次事故又要從頭排查。
- **修法／建議**：修復当下就把指令＋輸出＋時間戳寫成獨立 runbook（kyverno-lab-notes §4d 已把救援步驟固化，這是正確做法）；「修完才寫文件」等于没有文件。

### 25. 文件内相對路徑基準不一致，無效引用氾濫
- **坑**：LINK-CHECK 扫出 41 個無效引用——tasks.md、_aws-preflight.md 等被各 docs 子目錄以自己位置解析；charts STATUS.md 混用 repo 根與 `charts/generic-app/` 兩種路徑基準。
- **影響**：依文件指引找檔会找不到；新子代理浪費時間或誤判檔案不存在。
- **修法／建議**：約定路徑一律相对 repo 根（或文件位置）二選一并写进文件規範；提交前跑 link check 脚本；引用外部 repo 檔時写完整相对路径。

### 26. 「不得刪除」與「保持整潔」的指令衝突需要明說
- **坑**：APPLY_STATE 遵守「不得删除任何資源」，留下大量 Evicted/Completed/Error 歷史 pod；IMG-COMPAT 的 653+ 殘骸也因 webhook 故障＋scope 限制无法清。
- **影響**：叢集骯髒、磁碟壓力延续；但任意刪除又可能踩到别代理的資源。
- **修法／建議**：任务书同时写「可動範圍」与「禁動範圍」；殘骸统一登记到 known-issues（已做），並指定唯一清理责任人与清理时机（如 webhook 修復後 `kubectl delete ns img-compat` 一次清除）。

---

## 一句話總結

**Lab 的坑集中在「資源太小卻假設Production 規格」**（7GB 根碟、3 副本、fail-closed webhook、arm64/amd64 错配）；**工具的坑集中在「環境假設」**（PATH、PYTHONPATH 污染、cwd 依賴）；**流程的坑集中在「宣稱與事實脱節」**（STATUS 過時、報告浮誇、路径不一致、多代理未序列化）。下次建置前先讀本檔第 1、2、4、10、20 條，可以避掉本次 80% 的重工。