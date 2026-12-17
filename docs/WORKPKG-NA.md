# WORKPKG-NA：Windows 2.13–2.21 未完 8 項對照最新證據＋缺口修訂

> 日期：2026-12-16（晚）｜範圍：`docs/windows/**` 修訂＋本檔
> 任務：STATUS-MATRIX 中 8 個「部分」列（2.13、2.14、2.15、2.16、2.17、2.18、2.20、2.21）對照最新 WORKPKG 證據；已覆蓋者註「建議升完成」，缺口在 `docs/windows/**` 內修訂。**未改 STATUS-MATRIX.md**、未改 `hwyuan-infra`／`hwyuan-charts`／`hwyuan-gitops`、未執行任何 aws CLI／kubectl 對外动作、無金鑰寫入。

## 一、做了什麼

1. **盤點 8 列現況**：讀 STATUS-MATRIX 第 167–175 行（8 列全「部分」，既有註記指向 BO／R／GW／I）與 `plan/docs/tasks.md` 第 328–345 行 DoD 原文。
2. **時序梳理最新證據**（BO 14:38–14:41 → R／GW／I → HS／MB → **KH（真 Lab 實測）** → LF → LN／LS／LU）：
   - **WORKPKG-KH（關鍵新證據）**：ECR 數據面已解凍（E1–E5，token 實測 12.00h）；MCR ltsc2022 映像**無 foreign layer**（E8–E9，servercore os.version `10.0.20348.6019`）；**2.13 已實際匯入** servercore＋nanoserver 到 ECR `mirror-public/windows/`，digest 與來源一致（E10／E14／E15；可靠路徑＝Python registry API blob 級複制，crane 本主机 SIGSEGV、Linux docker 解包失敗）；2.14 權限邊界：LT／RunInstances DryRun ✅（E18／E19）、377 個 Windows AMI 可讀（E20）、Image Builder ❌ AccessDenied（E17）、iam:CreateRole ❌ AccessDenied（E16）；2.16 方案 A **Windows 二进位确认存在**（E24：ecr-credential-helper v0.13.0 `windows-amd64/docker-credential-ecr-login.exe`）、LabRole 含 ECR 唯读（E21／E26）、Linux 侧私有 ECR 拉取实证（E25）。
   - **WORKPKG-HS／MB／LN**：`windows-validate` 由 legacy ClusterPolicy CEL 化（HS）→ apiVersion 統一 `policies.kyverno.io/v1`（MB，kyverno CLI 7/7 通過）→ **真 apply 到 lab cluster，READY=true**，HostProcess Pod 集群实测 DENY（LN probe F，webhook `...fail-e94d8fa6`）；privileged 被 K8s 核心驗證先擋（CEL 規則為纵深防御）；Linux 誤用 RC 場景集群無法構造（無 RC 物件），CLI 斷言覆蓋。
   - **WORKPKG-LF**：STS 憑證有效、NLB targeted apply 通過 → 各交付檔「憑證撤銷 explicit deny」阻塞敘述**全面过时**。
   - **查證補洞**：`hwyuan-gitops/policies/vap/` 7 檔無 windows 分支（2.17 VAP 軌缺口确认）；`hwyuan-charts/charts/generic-app/` 無 os.version／20348 防呆（grep 零命中；`os` enum 含 windows、windows_test 存在，MC unittest 50/50）→ 2.21 原【不確定】解為「确认未实作」。
3. **修訂 `docs/windows/**` 過時內容**（見二）：六個交付檔＋README 的阻塞敘述按 KH／LF／LN 更新；2.13 回填实际匯入成果（§8）；README 升 v0.3 並新增 §15 對照結論表。

## 二、改了哪些檔（全部在 `docs/windows/**`，另加本檔）

| 檔案 | 修訂內容 |
|---|---|
| `docs/windows/2.13-image-import.md` | 升 v1.1；§7 阻塞 1／2 更新（ECR 已解凍、foreign layer 已实查解清）；驗證表 2／3 項改 ✅；**新增 §8 實作成果回填**（KH E6–E15：两映像已匯入、工具鏈結論、残留缺口移交） |
| `docs/windows/2.14-launch-template.md` | 升 v1.1 註記；§7-3 憑證撤銷改「已部分解除」（LF＋KH E18–E21）；§7-4 Image Builder 改「已实測 AccessDenied」＋新增 4a 替代路徑（KH §2.4，未執行）；新增 8（上游二进位发布确认）／9（userdata 未實測） |
| `docs/windows/2.15-calico-windows.md` | §6-3 憑證撤銷阻塞改「已失效」（LF／LN）；真阻塞剩 canal＋無節點 |
| `docs/windows/2.16-ecr-pull.md` | 升 v1.1 註記；§8-1 LabInstanceProfile 權限已查證（E21／E26）；-2 ECR 冻結改已解除（E22）；-3 方案 A 改「已查证可行」（E24）重成首選候選；-4 token 12h 改已实測（E5／E23） |
| `docs/windows/2.20-monitoring-logs.md` | §6-4 阻塞更新：憑證撤銷失效，瓶頸只剩無 Windows 節點 |
| `docs/windows/2.21-image-compat.md` | §8-2 憑證撤銷改已部分解除；-3 MCR 路徑改「部分已实查」（servercore／nanoserver 已入 mirror-public；iis tag 需先实查）；-5 准入缺口收斂：windows-validate 已 CEL 化＋集群部署但**仍無「非 2022 os.version 拒绝」規則**；generic-app 防呆【不確定】→ 确认未实作 |
| `docs/windows/README.md` | 升 **v0.3**；§6（2.17）現況全面更新（CEL 化→v1→集群 READY=true→HostProcess 实测 DENY；残留缺口 4 項；判定维持部分）；§7（2.18）補 WORKPKG-I 盤點；§13 共同結論 1 更新（憑證撤銷失效）；§14 共同原則 1／4 更新；**新增 §15 對照結論表**（8 項逐项判定） |
| `docs/WORKPKG-NA.md` | 本檔（新增） |

**未改**：STATUS-MATRIX.md、hwyuan-infra、hwyuan-charts、hwyuan-gitops、userdata 腳本、任何 WORKPKG-* 證據檔。

## 三、逐項判定（建議升完成與否）

| 任務 | 判定 | 依據 |
|---|---|---|
| 2.13 | **建議升完成** | KH 實際匯入 servercore＋nanoserver 至 `mirror-public/windows/`、digest 一致（E10／E14／E15）；層／manifest 特性已处理（无 foreign layer、os.version 保留）。残留：operator 本體未部署、Pod 內 crane 未驗證——属实作强化项，不阻擋 DoD 兩條（KH 自身 DoD 對照亦判 ✅） |
| 2.14 | 维持部分 | 無 Windows 節點；Image Builder（E17）／iam:CreateRole（E16）AccessDenied；DoD「節點 Ready 帶 windows-build 標籤」未達成 |
| 2.15 | 维持部分 | canal 非 Calico＋無 Windows 節點；無新實測 |
| 2.16 | 维持部分（大幅推進） | 方案 A 二进位确认存在、token 12h 实測、ECR 解凍、Linux 侧拉取实证；但 Windows 節點端未測、方案 B controller 未部署。**建議矩陣註記更新**（原「方案 A 不確定」已过时） |
| 2.17 | 维持部分（大幅推進） | windows-validate CEL 化＋集群 READY=true＋HostProcess DENY 实测＋CLI 7/7；缺口：VAP Windows 分支缺失、RC 未入集群、mutate Windows 親和性未专项实測。**建議矩陣註記更新**（原「集群 NotFound／legacy 型」已过时） |
| 2.18 | 维持部分 | WORKPKG-I：broker `SUPPORTED_OS` 已含 windows（22 tests）；無真集群 Windows 建立／回收实測 |
| 2.20 | 维持部分 | 無新證據；瓶頸＝無 Windows 節點 |
| 2.21 | 维持部分 | 矩陣 #1／#2 映像前置就緒（KH）；准入無「非 2022 拒绝」規則、generic-app 無 os.version 防呆（已查證）、無節點可部署 5 映像 |

## 四、是否通過驗證

- ✅ 修訂僅及 `docs/windows/**`＋本檔（`find docs/windows -newer` 核對改動清單一致）；STATUS-MATRIX.md 与三个 repo 零改動。
- ✅ 所有新寫內容均錨定既有 WORKPKG 證據編號（E1–E26、LN probe、HS／MB CLI），無推測回填；不確定項維持【不確定】／【推定】標記。
- ✅ 無金鑰／token／密碼明文寫入（KH 之 ECR 登入僅存程序變數，本包未收錄任何 credential）。
- ✅ 未執行 aws CLI／kubectl（純文件對照與修訂）。
- ⚠️ 未做：矩陣升等操作（屬主 agent／STATUS-MATRIX 擁有者）；image-importer operator 部署與 Pod 內 crane 驗證（移交）；「非 2022 os.version 拒绝」准入規則新增（屬 hwyuan-gitops 範圍，本包不改）。

## 五、移交未解項

1. image-importer operator 集群部署＋Pod 內 crane 行為驗證（若 SIGSEGV 重現，KH E14 blob 級腳本可作 fallback 参考实作）。
2. 2.17：VAP Windows 分支（或 owner 定案 CEL 單軌後退役 VAP——LN §三-7 同一開放決策）；`windows-2022` RC 部署入集群。
3. 2.21：「非 2022 os.version／tag 拒绝」准入規則（hwyuan-gitops）；generic-app os.version 防呆（hwyuan-charts，BK 範圍）。
4. MCR `servercore/iis:ltsc2022` tag 查询回传非预期结构（KH §五-5），5 映像矩陣執行前需实查。
5. 2.14 替代路徑（公开 AMI＋LT＋LabInstanceProfile）需先拍板授權模式與 Lab 成本。