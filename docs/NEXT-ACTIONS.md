# hwyuan 後續行動計畫（NEXT-ACTIONS）

> 產生日期：2026-12-16。依據：`docs/known-issues.md`（P0 #1–#7、P1 #8–#19）、`docs/REVIEW-2026-12-16.md`（F1–F12）、`docs/evaluations/*.md`（payment-provider、phase2-remaining、staging-env、sysbox、three-control-nodes）、`STATUS-MATRIX.md`。
> 說明：`lab/RECOVERY.md` 不存在，本檔以 `lab/CLUSTER-STATUS.md`、`lab/IMG-COMPAT.md` 為準。
> 分級：短期＝今天可做完；中期＝本週；長期＝正式上線前（含 Learner Lab 硬限制解除後）。

---

## 一、短期（今天）

### 1. 修復 Kyverno 故障 webhook，解除叢集寫入阻塞（P0 #1）
- **做什麼**：檢查 `mutate/validate.kyverno.svc-fail` 對應的 Kyverno controller pod；修不好就直接移除故障的 webhook configuration（`kubectl delete mutatingwebhookconfiguration,validatingwebhookconfiguration` 中與 Kyverno 相關者），讓 admission 不再 fail-closed。
- **指令／檔案**：`kubectl get pods -n kyverno`、`kubectl get mutatingwebhookconfigurations`、`kubectl describe validatingwebhookconfiguration`。
- **預期結果**：`kubectl create/patch/delete` 不再回 InternalError；為清理殘骸與後續部署解鎖。
- **風險**：移除 webhook 期間准入政策暫時失效（Lab 叢集可接受）；若 controller pod 只是尚未 Ready，移除後需重新安裝（見第 4 條）。

### 2. 清理 Evicted pod 殘骸與 img-compat namespace（P0 #3，依賴第 1 條）
- **做什麼**：第 1 條完成後一次清掉 653+ 個 Evicted pod 與無法刪除的 namespace。
- **指令／檔案**：`kubectl delete ns img-compat`、`kubectl get pods -A | grep Evicted`、`kubectl delete pod -A --field-selector=status.phase=Failed`（或 `kubectl get pods -A -o json | jq` 批次刪除）。
- **預期結果**：`kubectl get pods -A` 乾淨；磁碟壓力緩解，kubelet 不再持續 Evict。
- **風險**：批次刪除誤傷正常 pod——只刪 `Failed` phase，刪前先用 `--dry-run=client` 預覽。

### 3. 根碟擴容或清影像，解除 DiskPressure（P0 #2）
- **做什麼**：根碟 8 GiB 不足（image filesystem 86–93%）。清理舊影像（`crictl rmi --prune` 或節點層 prune），若仍不足則擴容磁碟（≥ 額外 2–3 GB）；之後重跑隔離測試。
- **指令／檔案**：`df -h`、`crictl images`、`docs/ISOLATION-TEST.md`（T1/T2/T3 腳本）。
- **預期結果**：全節點無 DiskPressure condition；隔離測試 T1–T3 由 BLOCKED 轉為可執行。
- **風險**：prune 可能移除仍被引用的中繼影像，需重拉；擴容涉及 Lab 額度。

### 4. 修正 STATUS-MATRIX 1.37 與 1.38 狀態矛盾（P0 #4、#5，F1/F2）
- **做什麼**：`STATUS-MATRIX.md:106`（1.37）由「未開始／無 STATUS」改「部分」並補 `hwyuan-operators/dispatch-engine/STATUS.md` 依據；裁決 1.38（app-reconciler）「完成」是否含 Argo CD 同步接線 DoD，統一 `STATUS-MATRIX.md:108`、`hwyuan-operators/app-reconciler/STATUS.md`、`hwyuan-portal/backend/STATUS.md` 三處說法。
- **指令／檔案**：`STATUS-MATRIX.md`（第 106、108 行）、上述三個 STATUS 檔；用 `grep -n "1.37\|1.38" STATUS-MATRIX.md` 定位。
- **預期結果**：矩陣與元件級 STATUS 不再互相矛盾；結案可信度恢復。
- **風險**：裁決 1.38 需使用者拍板 DoD 範圍；拍板前先在備註標「待裁決」。

### 5. 刪除 gitops 殘留檔 `policies/kyverno/yaml`（P1 #12，F4）
- **做什麼**：移除 835 bytes 無附檔名殘留檔，或移入 `tests/`。
- **指令／檔案**：`hwyuan-gitops/policies/kyverno/yaml`（確認未被任何 kustomization 引用後 `rm` 或 `git mv`）。
- **預期結果**：repo 無髒檔，git init 不會誤納入。
- **風險**：極低；刪前 `grep -r "kyverno/yaml" hwyuan-gitops/` 確認無引用即可。

---

## 二、中期（本週）

### 6. 重裝 Kyverno 並補真叢集 webhook 驗證（P1 #9）
- **做什麼**：在健康叢集重新安裝 Kyverno（1.16），把已通過 CLI 實測的 CEL 型 tenant-images 等政策部署為真 webhook 並驗證 enforcing 行為。
- **指令／檔案**：`hwyuan-gitops/policies/kyverno/`、`hwyuan-gitops/KYVERNO-CLI-TESTS.md`；`kubectl apply -k hwyuan-gitops/policies/`。
- **預期結果**：1.16/1.18 由「未開始／CLI 實測」升為「部分／叢集驗證」。
- **風險**：依賴第 1 條的修復品質；webhook 失敗會再次阻塞 admission——先在獨立 namespace 試。

### 7. 改寫 hwyuan-operators 根 STATUS.md 反映 Python 現況（P1 #8，F3/F8/F9）
- **做什麼**：補列 11 個 Python 元件目錄、修正 Go 版本敘述矛盾（go.mod 1.24 vs 宣稱 1.27.1）、替 abuse-worker 補 STATUS.md／VERIFY.md、清理各目錄散落的 `__pycache__/`。
- **指令／檔案**：`hwyuan-operators/STATUS.md`；`find hwyuan-operators -name __pycache__ -exec rm -rf {} +`。
- **預期結果**：文件與實況一致；`STATUS-MATRIX.md:123`（1.49）同步改「部分」。
- **風險**：低；純文件工作。注意不要誤刪原始碼目錄。

### 8. 補 operators 測試統一入口（P1 #11，F7）
- **做什麼**：新增根 `pyproject.toml`（或各元件 `conftest.py` sys.path 修正），讓 `pytest` 從 repo 根可跑全部元件；同步校正 Go 版本敘述。
- **指令／檔案**：hwyuan-operators/pyproject.toml（待建立）；驗證：`cd hwyuan-operators && python3 -m pytest`。
- **預期結果**：不再出現 `ModuleNotFoundError: No module named 'app_reconciler'`；一條指令跑全部測試。
- **風險**：套件佈局元件（billing-worker 等）與扁平佈局元件（dispatch-engine 等）混存，可能需要逐元件調整 packaging；本機無 go binary，Go 側（node-attestor、compose-converter）測試仍無法重驗——註記為待驗證。

### 9. 統一文件中的 platform/ 目錄數與 helm-unittest 宣稱（P1 #13、#14，F5/F6）
- **做什麼**：`hwyuan-gitops/STATUS.md:15,55` 與 `docs/結案報告-2026-12-16.md` 的「10 個子目錄」改 14（補 velero、system-upgrade-controller、external-dns、usage-dashboard）；結案報告移除 helm-unittest 宣稱，或實際補做測試檔（`hwyuan-charts/charts/generic-app/`）。
- **指令／檔案**：`ls hwyuan-gitops/platform/`、`find hwyuan-charts/charts -name '*test*'`。
- **預期結果**：QA 審查 F5/F6 關閉；結案報告無浮誇宣稱。
- **風險**：低；若選「補做 helm-unittest」需安裝 helm-unittest plugin（本週可完成）。

### 10. 補齊 repo 的 .gitignore（F10）
- **做什麼**：為 `hwyuan-operators`、`hwyuan-gitops`、`hwyuan-charts` 新增 .gitignore（排除 `__pycache__/`、`.venv/`、`.pytest_cache/`、`.next/`、`dev.db`）。
- **指令／檔案**：各 repo 根 `.gitignore`。
- **預期結果**：git init 前不會把 virtualenv 與組建產物納入版控。
- **風險**：極低。

### 11. 定案 tcp-gateway SA 例外機制（P1 #10）
- **做什麼**：決定 tcp-gateway ServiceAccount 建立 NodePort/LB Service 的例外路徑：改由 chart 產生層／AppProject 處理，或補 binding `matchConditions` 細部政策；以 CLI 測試驗證後部署（依賴第 6 條）。
- **指令／檔案**：`hwyuan-gitops/STATUS.md` 未解決 3、`lab/VAP-TEST.md` 未解決 2；`hwyuan-gitops/policies/`。
- **預期結果**：專屬池 TCP 入口不再被准入政策全拒。
- **風險**：matchConditions 粒度不足可能留下政策漏洞；需安全面覆核。

### 12. 使用者拍板待定案事項（decisions.md 批次）
- **做什麼**：把需要拍板的項目整理給使用者一次確認：1.47 金流商（建議方向見 `docs/evaluations/payment-provider.md`：在地金流為主，綠界優先、TapPay 備選）、1.38 DoD 範圍（第 4 條）、2.29 三控制節點觸發條件（`docs/evaluations/three-control-nodes.md`：有付費租戶／SLA 才做）、Compose OCI 來源白名單策略（`docs/evaluations/phase2-remaining.md`）。
- **指令／檔案**：`docs/decisions.md`、`docs/evaluations/*.md`。
- **預期結果**：解鎖 Phase 2 多項「待確認」任務的實作方向。
- **風險**：拍板延遲會使下游（portal 計費抽象層、CLI）停滯。

---

## 三、長期（上線前）

### 13. 打通 GitOps 鏈：建 GitHub repo、回填佔位符、apply root-app（P1 #15）
- **做什麼**：建立 6 個 repo 的 GitHub remote 並 push（0.7）；回填 gitops 的 REPLACE_OWNER/ACCOUNT/REGION 佔位符；建 ECR repo；apply root-app 讓 Argo CD 真正同步。
- **指令／檔案**：`hwyuan-gitops/`（kustomization、root-app）、`lab/ARGOCD-BOOTSTRAP.md`、`lab/argocd-bootstrap.sh`。
- **預期結果**：GitOps 部署鏈端到端打通；ECR/Argo CD CI 有基礎可接。
- **風險**：佔位符回填需正式帳號資訊；Learner Lab 的 GitHub OIDC（0.9）仍不可行（見第 15 條），CI 只能過渡用 token。

### 14. 用 chart 實測「需叢集實測」項目（P1 #16）
- **做什麼**：叢集健康後，以實際 chart（而非 plain manifest／lab-override）部署一輪，驗證 1.19 連通性、1.22 持久卷、1.23 dind、2.19 Windows 等項目。
- **指令／檔案**：`hwyuan-charts/charts/`（tenant/stack/generic-app）、`lab/CHART-TEST.md`。
- **預期結果**：這些任務由「部分（非 chart 產物）」升為可結案。
- **風險**：依賴第 2、3 條的叢集清理與磁碟恢復；chart 缺陷可能需回頭修 values/schema。

### 15. 正式帳號（非 Lab）執行硬限制項目（P0 #6、#7；known-issues #19）
- **做什麼**：在正式 AWS 帳號執行：GitHub OIDC 角色（0.9）、per-node IAM 節點角色（0.19）、自架 IRSA（1.2a）、CloudFront＋ACM＋S3 site 部署（1.65–1.68，含 OIDC 角色、Cloudflare CNAME、手機／桌面截圖）。Lab 內沿用 LabRole/LabInstanceProfile 並在 STATUS 記錄限制。
- **指令／檔案**：`hwyuan-infra/`、`hwyuan-site/`、`STATUS-MATRIX.md` 硬限制 1–2。
- **預期結果**：解除两大本機無法項；site 上線。
- **風險**：正式帳號成本（NAT×3、RDS multi-az、CloudFront）需先估（`docs/cost-model.md`）；DNS 委派（0.14）需 Cloudflare API token——屬對外動作，需使用者確認（0.6a PSL 同）。

### 16. portal 接真實 Cognito 與前端逐項接線（P1 #17、#18）
- **做什麼**：backend 移除 X-Test-Sub 模擬，改接 Lab 已建的 `hwyuan-tenants` 池（1.33 DoD 租戶首次登入）；前端依 backend API 就緒度逐項接：Cognito 登入頁、部署精靈步驟 4「解析」、1-D compose 部署、應用的日誌／終端／attach／重啟／刪除、CSV 匯出下載、營運總覽接 kubectl 數據。
- **指令／檔案**：`hwyuan-portal/backend/STATUS.md`、`hwyuan-portal/frontend/STATUS.md`（1.41–1.43c）、`lab/COGNITO-TEST.md`。
- **預期結果**：portal 從 mock 骨架升為可用產品；1.63 前端路徑與 CLI（第 17 條）共用同一 API。
- **風險**：Cognito client 為 no-secret（Lab 限制），正式環境需重配；前端工作量大，需排序。

### 17. 實作 compose CLI 與 Git 建置鏈（`docs/evaluations/phase2-remaining.md`，2.6/2.7）
- **做什麼**：先定 2.7（BuildKit 於 Kata 內建置、推 `tenants/<租戶>/`、digest 部署）的 API 契約，再做 `hwyuan compose up -f docker-compose.yml` CLI（Python 包，走 `/api/v1/compose/deploy`）；converter 補齊〈介面定義 17〉未涵蓋欄位（links、ulimits、os:windows）；OCI 來源初期只開「平台審核清單＋租戶 ECR」兩類。
- **指令／檔案**：`hwyuan-operators/compose-converter/`、`hwyuan-portal/backend/`、`docs/evaluations/phase2-remaining.md` §2–§3。
- **預期結果**：一般使用者可從本地 compose 檔一鍵部署到平台。
- **風險**：端到端鏈路（CLI→API→Argo CD sync→可訪問）尚未跑通過一次；`compose down` 清理語義需與 1.28 退租回收對齊。

### 18. 建 staging 環境參數化 Terraform（`docs/evaluations/staging-env.md`，2.12）
- **做什麼**：檢視現有 Terraform 的環境參數化程度，引入 `env` variable 與 `locals` 命名前綴；staging 用獨立 state、縮小資源、可整体 destroy。Phase 2 功能（Windows、EFS、resize、排程）先在 staging 驗證再上 prod。
- **指令／檔案**：`hwyuan-infra/`、`docs/evaluations/staging-env.md` §4。
- **預期結果**：prod 部署風險下降；Phase 2 驗證有安全場域。
- **風險**：Lab 額度可能不允許同時維護兩套；正式帳號才現實。

### 19. 進階濫用防護與成本告警（`docs/evaluations/phase2-remaining.md`，2.3）
- **做什麼**：實作手機 OTP 驗證（TrustLevel 聯動）、高風險映像 ConfigMap 黑名單（Kyverno/image-inspector 比對）、VPC Flow Logs 出網流量告警、CPU ≥90% 持續 30 分鐘告警；完成 abuse-worker 下游自動處理。
- **指令／檔案**：`hwyuan-gitops/policies/`、`hwyuan-operators/abuse-worker/`、`abuse-baseline.md`、`docs/ops/cost-protection.md`。
- **預期結果**：共享池挖礦／掃描／Spam 風險有實質擋線與告警。
- **風險**：OTP 供應商與費率未定（與第 12 條金流同批拍板）；digest 型映像黑名單可被繞，需取捨；DNS Firewall 在 Lab 建不了（正式帳號再做）。

### 20. 上線前收尾：控制面 HA、Scheduler 評估、法遵（2.29／2.28／0.6）
- **做什麼**：（a）有付費租戶／SLA 需求時，依 `docs/evaluations/three-control-nodes.md` §3 升級 3 台控制節點（先確認 etcd 備份可用，逐台加入，故障演練驗證）；（b）依 `docs/evaluations/sysbox.md`、LoadAwareScheduler 評估文件跑 §5 驗證計劃回填數據；（c）完成 0.6 法遵條款草稿、0.6a Public Suffix List 申請（對外動作，需使用者確認）；（d）`docs/LINK-CHECK.md` 所列連結問題逐項處理。
- **指令／檔案**：`docs/evaluations/three-control-nodes.md`、`docs/evaluations/sysbox.md`、`docs/legal/`、`docs/LINK-CHECK.md`、`docs/decisions.md`。
- **預期結果**：上線前把「設計已有、實測未做」的項目收斂或明確排除。
- **風險**：etcd 成員變更是高風險操作，必須先驗證備份可恢復；Lab 額度不允許時延後至正式帳號；法遵項目需外部律師／使用者確認，不可代拍。

---

## 執行順序摘要

1. **今天**：1 → 2 → 3（解叢集阻塞）；4、5 可平行（純文件／檔務）。
2. **本週**：6（依賴 1）；7–10 可平行；11 依賴 6；12 尽早送使用者。
3. **上線前**：13 → 14；15 需正式帳號；16–17 可並行；18–20 依額度與拍板結果排序。
