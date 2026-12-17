# WORKPKG-UA13 — Phase 0 文件收尾七項（0.1／0.2／0.4／0.5／0.7／0.10／0.6a）

> 日期：2026-12-17｜範圍：**只動 `docs/*.md`**｜基準：`STATUS-MATRIX.md` v12（**未改**，sha256 `349ac9444093d73b27b7581d32bd1e4952260a6451efecd8e27e3c7567a47ff2` 前後比對一致）
> 規則遵循：不刪不搬檔；不改 `STATUS-MATRIX.md`；繁體中文；本包模型呼叫远低于 100 上限；無任何「失敗 3 次」項（各待處理項均為 owner 決策／對外動作／範圍限制所致，非工具失敗）。
> 證據性質：本輪皆為 2026-12-17 AWS CLI／gh CLI **唯讀或 DryRun** 實測＋本機指令；未啟動任何執行個體、未寫入任何外部系統、未記錄任何金鑰內容。

## 一、做了什麼

逐列「能收的直接收、不能收的書面化」：

| 列 | 本輪動作 | 狀態結論 |
|---|---|---|
| **0.1 決策回填** | `decisions.md` 升 **v0.4**＋新增 **§七.7**：12-17 第二輪 PD 決策（`DECISIONS-DEMO.md` v1.0：PD-1–PD-8、A14）對 #10／#12／#13／#16／#17 之映射書面化（Demo 階段過渡方向，不取代 owner 拍板）；確認 26 項中 **12 項仍待 owner**（#5/#6/#8/#10/#11/#14/#15/#18/#19/#22/#23/#26） | 文件層回填完成；矩陣 0.1「部分」**維持**（本包無法代拍板） |
| **0.2 機型供應** | 補測 §六.4 兩項剩餘缺口：①Windows Server 2022 AMI 身分確認（filter `*Windows_Server-2022*Base*` 回 **147 張**；最新 `ami-05f22be9d69060583`＝`TPM-Windows_Server-2022-English-Full-Base-2026.12.10`，Public=true）＋DryRun × `m7i.large`／`t3.large` 均 **ALLOWED**；②逐 AZ DryRun（us-west-2a/b/c/d × `m7i.large`）**四 AZ 全 ALLOWED**。回填 `decisions.md` §七.1＋`phase0-baseline.md` §0.2（待補事項 2 項標 [x]） | **DryRun 層面缺口閉環**；剩 NV 嵌套虛擬化**開機**實測（需實際啟動執行個體，超出文件包範圍）→待處理 |
| **0.4 帳號基線** | 盤點複核：IAM Roles **31**（30→31，Lab 漂移）；account attributes **複確認 `max-instances=20`／`max-elastic-ips=5`／`vpc-max-security-groups-per-interface=5`**（與 LK §六.3 一致；中間一次查詢因欄位名誤用回傳空值，更正後確認，非值變動）；Secrets Manager `list-secrets` 可讀（**5 筆既存**，只列名稱、內容未讀） | 盤點複核完成並回填 `decisions.md` §七.2；治理項（root MFA／Identity Center／CloudTrail／Budgets／Service Quotas）仍待正式帳號 |
| **0.5 Docker 帳號/PAT** | 書面化「**待處理**」：訂閱等級（#14／D2／B6）待 owner 拍板、PAT 未建、`ecr-pullthroughcache/docker-hub` 尚不存在；存放端可讀已證（5 筆既存 secret，間接證明寫入路徑可用）；owner 指南 `owner-actions/0.5-dockerhub.md` 已備妥。回填 `decisions.md` §七.3＋`STATUS.md`＋`phase0-baseline.md` §0.5 | **待處理（待 owner 拍板）**——不代拍、不預建 |
| **0.7 GitHub repos** | 書面化「**不能 push**」：①`gh repo view HTTP404Not-Found/<repo>` 對 6 個 hwyuan-* repo **全回 `Could not resolve to a Repository`**（GitHub 上不存在）；②本機 6 產品 repo **無 `.git`**（count=0）；③理由：push 屬對外動作需 owner 核准＋**BL-004**（GitHub vs Gitea 平台歸屬矛盾）待 owner 裁決＋repo/git 未初始化；④workflow 檔本機已備（9 個 yml）。回填 `decisions.md` §七.5＋`CI.md` 假設 6/7 | **待處理（不能 push，原因已寫清楚）** |
| **0.10 Terraform CI** | 本機驗證回填 `CI.md`「UA13 驗證回填」節：`terraform fmt -check -recursive` **exit 0**；`terraform validate`（`terraform/lab`）**valid=true, errors=0**；`yaml.safe_load` **9/9 OK**；yamllint default profile **1 PASS／8 FAIL**（findings 全屬風格級：line-length／document-start／truthy／comments；repo 無 `.yamllint` 設定檔、CI 未以 yamllint 為 gate→非阻塞，列 finding）。另補列 operators 3 個每日排程 workflow（isolation-test 16:30 UTC、security-admission-test 16:45 UTC、exposure-scan 17:00 UTC，皆＋workflow_dispatch） | **文件層閉環**；執行層（GitHub Actions 實際跑）阻塞於 0.7（repo 不存在）與 0.9 OIDC（Lab deny `iam:CreateRole`；替代＝LabRole／LabInstanceProfile，RC3）；plan 維持 placeholder |
| **0.6a PSL** | 書面化「**不送**」：提交屬對外動作、僅網域擁有者可執行；前置＝網域續約 ≥2 年＋`_psl` TXT（RFC 8553），目標 `apps.hwyuan.uk`／`tcp.hwyuan.uk`；owner 指南 `owner-actions/0.6a-psl.md` 已備妥。回填 `decisions.md` §七.4＋`STATUS.md` | **待處理（對外→不送，已寫清楚）** |

## 二、改了哪些檔

全部為 `docs/*.md`；**無刪檔、無搬檔**；`STATUS-MATRIX.md` 與所有非 docs 檔未動。

| 檔案 | 變更 |
|---|---|
| `docs/decisions.md` | 版本頭加 v0.4 行；檔尾新增 **§七**（7.1 0.2 補測／7.2 0.4 複核／7.3 0.5 待處理／7.4 0.6a 不送／7.5 0.7 不能 push／7.6 0.10 驗證與阻塞／7.7 對 0.1 影響） |
| `docs/STATUS.md` | 0.1／0.2／0.4／0.5／0.6a 五列加〔WORKPKG-UA13 註〕；待辦區 0.2／0.5／0.6a 三條更新 |
| `docs/phase0-baseline.md` | §0.2 Windows AMI／逐 AZ 兩處補測註記；待補事項 3 項標 [x]（含回填項）；§0.5 加 Secrets Manager 現況註；總結表 0.2／0.5 列更新 |
| `docs/CI.md` | workflow 表補列 operators 3 個排程檔（6→9 檔口徑對齊）；假設 6 加 UA13 註、新增假設 7（9 個 workflow）；新增「UA13 驗證回填」節（含矩陣 0.7「yamllint 零錯誤」與 default profile 實測不一致之如實記錄） |
| `docs/INDEX.md` | WORKPKG 表補 `WORKPKG-UA13.md` 列＋UA13 複核計數註 |
| `docs/WORKPKG-UA13.md` | **本檔（新建）** |

## 三、是否通過驗證

| 驗證項 | 結果 |
|---|---|
| `STATUS-MATRIX.md` sha256 前後比對 | ✅ `349ac944…47ff2` 一致（未改） |
| DryRun 判讀（Windows AMI ×2、逐 AZ ×4） | ✅ 全回 `An error occurred (DryRunOperation) … Request would have succeeded, but DryRun flag is set.` |
| Windows AMI 身分 | ✅ `ami-05f22be9d69060583`＝`TPM-Windows_Server-2022-English-Full-Base-2026.12.10`（2026-12-11 建立、Public=true） |
| account attributes 複確認 | ✅ 20／5／5（與 §六.3 一致；空值為查詢欄位名誤用，已更正） |
| terraform | ✅ `fmt -check -recursive` exit 0；`validate`（lab module）`valid=true, errors=0` |
| workflow YAML | ✅ `yaml.safe_load` 9/9；⚠️ yamllint default 8/9 FAIL＝風格級 findings（非語法、非 CI gate）→如實記錄為 finding，修檔超出本包範圍→**待處理** |
| GitHub repos 不存在佐證 | ✅ 6 repo 全回 `Could not resolve to a Repository`（支援 0.7「不能 push」書面化） |
| 繁中掃描 | ✅ 本輪編輯之 5 份 docs 檔無簡體字殘留 |
| 金鑰紀律 | ✅ Secrets Manager 只列名稱、內容未讀未記；無任何 token／PAT 寫入文件 |

## 四、待處理清單（owner／對外／範圍外）

1. **0.1**：12 項待 owner 拍板（`decisions.md` §五、§七.7）。
2. **0.2**：NV 嵌套虛擬化開機實測（實際啟動＋`--cpu-options NestedVirtualization=enabled`＋`grep -c vmx /proc/cpuinfo`；PD-6／RC3 已證 on-demand RunInstances 允許，屬基礎設施操作）。
3. **0.4**：治理項於正式帳號執行（root MFA、Identity Center、CloudTrail、Budgets、Service Quotas）。
4. **0.5**：owner 拍板 Docker 訂閱等級→建帳號→建 PAT（Repo Public Read-only）→存 `ecr-pullthroughcache/docker-hub`（指南 `owner-actions/0.5-dockerhub.md`）。
5. **0.6a**：PSL 提交由網域擁有者執行（指南 `owner-actions/0.6a-psl.md`）。
6. **0.7**：BL-004 平台歸屬裁決→建 repo→git 初始化（BL-075 runbook）→push（對外動作，需核准）。
7. **0.10**：yamllint 風格級 findings（line-length 等）需改 workflow 檔（非 docs 範圍）；執行層待 0.7／0.9。
8. **INDEX 計數口徑**：`docs/INDEX.md` 舊註記 261／269 與實測（本包寫入時 docs/ 內 WORKPKG 共 382 份，含本檔）不符——依 WORKPKG-GAPS.md 機制由下一整合包回收。

## 五、備註

- 本包對 AWS／GitHub／任何外部系統**零寫入**（皆唯讀查詢或 DryRun）；gh CLI 雖已登入但本包未使用其任何寫入能力。
- 矩陣回填（0.1–0.10 各列狀態字）依 DECISIONS-DEMO.md 紀律留給整合包處理；本包僅於 docs 內書面化證據與結論。
