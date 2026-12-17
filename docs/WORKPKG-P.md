# WORKPKG-P｜Repo 與 CI 基線收尾（9 項、29h）

> 產生日期：2026-12-16。來源：`WORK-BREAKDOWN-REMAIN.md`「## P」節、`STATUS-MATRIX.md`、`CI.md`、`GITIGNORE-NOTE.md`、`LINK-CHECK.md`。
> 範圍：盤點現有 CI、確認各 repo `.github/workflows`、本地可驗項（YAML lint＋link-check 重跑）。本包未改任何 workflow 檔（無需小修）。

## 一、9 項任務狀態總表

| # | 任務 id | 名稱 | 估時 | 狀態 | 阻塞／備註 | 下一步 |
|---|---|---|---|---|---|---|
| 1 | 0.7 | 建立 GitHub repos | 2h | 未開始 | 6 個 repo 僅本機資料夾，全部無 `.git`、未 push；Gitea skill 可用（code.hwyuan.uk） | **本包最高優先**：經使用者確認後建 repo＋push，解鎖 0.10 等後續 CI |
| 2 | 0.10 | Terraform CI | 3h | 檔案已備、未執行 | `hwyuan-infra/.github/workflows/terraform.yml` 已寫（check／plan／apply 三 job；apply 綁 `environment: production` 需人工審核）；plan 留言僅 placeholder；依賴 0.7＋OIDC（0.9 受限，可先用 Lab 手動 CI 替代） | 0.7 push 後啟用；OIDC 部分標正式環境 |
| 3 | 1.47 | 金流串接 | 4h | 未開始 | 金流服務商**待使用者確認** | 列待確認，不推進 |
| 4 | 0.20a | EC2 Image Builder AMI 管線 | 4h | 未開始 | Lab 受限（Image Builder 完整管線需正式環境） | 標正式環境 |
| 5 | 1.11a | 儲存與映像大小上限 | 3h | 未開始 | 無明確阻塞 | 可排入後續批次 |
| 6 | 1.29 | NVIDIA device plugin | 3h | 未開始 | 需 GPU 執行個體；g4dn 被 Lab explicit deny | 標正式環境 |
| 7 | 1.34 | catalog：Docker Hub 搜尋與快取 | 4h | 未開始 | Docker Hub 條款**待使用者確認** | 列待確認，不推進 |
| 8 | 1.35 | catalog：精選範本 | 4h | 未開始 | 無明確阻塞 | 可排入後續批次 |
| 9 | 1.50 | metrics-server 與 HPA 驗證 | 2h | 未開始 | 無阻塞；Lab 集群可裝 | 直接裝 Lab 集群（HPA 前置，同時解 1.55 殘留） |

合計估時：2+3+4+4+3+3+4+4+2 = **29h**（與工作包定義一致）。

關聯項（不屬本包 9 項，但影響基線）：
- **0.8 Terraform state bootstrap**（部分完成）：`versions.tf` 僅保留 S3 backend 註解、未建 state bucket；0.10 的 remote backend／plan 依賴它。
- **.gitignore**：6 個 repo 全數具備（見 `GITIGNORE-NOTE.md`，本次抽查確認 6/6 存在），push 前基線已就緒。

## 二、CI 盤點（①＋②）

6 個 repo 全數有 `.github/workflows/`，共 6 支 workflow（與 `CI.md` 清單一致，本次逐一解析確認）：

| Repo | Workflow | Jobs | 觸發 |
|---|---|---|---|
| hwyuan-infra | `terraform.yml` | check、plan、apply | PR（terraform/**）、push main |
| hwyuan-charts | `helm.yml` | lint-and-template | PR／push main（charts/**） |
| hwyuan-portal | `ci.yml` | backend、frontend | PR／push main（backend/**、frontend/**） |
| hwyuan-gitops | `validate.yml` | yaml-lint、kustomize、kyverno | PR／push main |
| hwyuan-operators | `tests.yml` | python、go | PR／push main |
| hwyuan-site | `deploy.yml` | check、deploy | PR／push main（site/**、diagrams/**） |

備註：全部 workflow 為「純寫檔」狀態——未 commit、未 push、未在 GitHub 上實際執行過（0.7 未完成所致）。`lab/`、`scripts/` 非 0.7 定義之 repo，無 workflow 屬正常。

## 三、本地驗證結果（③）

### YAML lint／解析（2026-12-16）
- `python3 yaml.safe_load`：**6/6 可解析**，且均含 `on`／`jobs` 結構（注意 PyYAML 為 YAML 1.1，裸 `on:` 解析為布林 `True`，屬預期）。
- `yamllint 1.38.0`（relaxed，關閉 line-length／document-start／comments）：**exit 0，零錯誤**。
- `yamllint` 預設嚴格模式：僅 11 處 line-length（>80 字元，純美觀）、6 處 document-start、6 處 truthy（`on:` 的 YAML 1.1 quirk，GitHub Actions 語法合法）、2 處 comments 警告；**無實質性錯誤**。
- 結論：無需修改 workflow 檔；若要消除嚴格模式噪音，可於 repo 根加 `.yamllint` 設定（超出本包範圍，未做）。

### link-check 重跑（2026-12-16 06:56）
- `python3 scripts/link-check.py` → 重寫 `docs/LINK-CHECK.md`。
- 掃描：156 個 Markdown 檔；25 個 `[text](path)` 連結——**0 個斷鏈**；1681 個行內程式碼引用；**50 個無效引用，全部為 `ref` 型**（行內反引號路徑）。
- 無效引用主要指向本工作區不存在之計畫文件：`tasks.md`、`_aws-preflight.md`、`hwyuan-cloud-plan-v0.11/docs/*`、`docs/ops/*` 的輸出檔名（manifest.json 等）——屬 O 包（文件回填）與既有文件引用風格問題，**非本包阻塞項**，且無一指向 workflow 檔。
- 與前次報告（41 個）差異原因：掃描檔數 117→156（其他工作包新增文件），非本包引入。

## 四、結論與交接

1. **已完成**：CI 盤點（6 repo／6 workflow）、`.github/workflows` 存在性確認（6/6）、`.gitignore` 基線確認（6/6）、全部 workflow YAML 可解析＋lint 通過、link-check 重跑並更新報告。
2. **未做（超範圍）**：0.7 建 repo＋push（外部動作，需使用者確認）；1.50 裝集群；workflow 檔零修改。
3. **待使用者確認**：1.47 金流服務商、1.34 Docker Hub 條款。
4. **標正式環境**：0.20a、1.29、0.10 之 OIDC／remote backend 部分。
5. 本文件與 `docs/LINK-CHECK.md` 除外，未寫入任何其他路徑；未含任何金鑰。