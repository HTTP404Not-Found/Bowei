# 工作包 BO：Windows 系列（2.13–2.16、2.20、2.21）実作交付（WORKPKG-BO）

> 產生日期：2026-12-16。依據：`plan/docs/tasks.md` 第 328–345 行 DoD 原文、`docs/windows/README.md`（v0.1→v0.2）、`docs/evaluations/windows-*.md`（WORKPKG-W 10 份中之 6 份）、`docs/WORKPKG-W.md`、`docs/WORKPKG-R.md`。
> 範圍聲明：本包僅寫 `docs/windows/`（新檔）與本檔；**未修改 `hwyuan-infra`（AP 在跑）、`hwyuan-charts`（BK 在跑）、`hwyuan-gitops`**；未刪除或搬移任何檔案；未呼叫任何 aws CLI／kubectl／對外动作（憑證撤銷、Lab 無 Windows 節點）；未寫入任何金鑰。
> 狀態定義：本包產出為「設計＋可交付範本」——manifest YAML 範本以程式碼塊寫入交付檔（未部署、含 `REPLACE_*`／`@@占位符@@`）；userdata PowerShell 為獨立腳本檔。各任務在矩阵上仍屬「未開始→交付範本完備」，實部署與實測留待阻塞解除。

## 一、逐項狀態與檔案路徑（6 項）

| # | 任務 | DoD 摘要（tasks.md 原文） | 本包產出檔案 | 行數 | 交付內容 | 任務狀態 | 主要缺口／阻塞 |
|---|---|---|---|---|---|---|---|
| 1 | 2.13 Windows 映像匯入 | image-importer 可把 MCR 的 Windows Server 2022 映像（servercore、nanoserver）匯入 `mirror-public/`；處理 Windows 映像的層與 manifest 特性 | `docs/windows/2.13-image-import.md` | 165 | foreign layer repackage 設計（keep-reference 備選）＋映像清單 ConfigMap 範本＋image-importer Job 範本（`--os-profile windows` 分支）＋crane 實查／匯入指令序列＋驗證方法表 | 未開始→交付範本完備 | MCR 路徑／tag／foreign layer URL【不確定】需 crane 實查；Lab ECR push 冻結；repackage 後 containerd 兼容性【未實測】；image-importer 是否支援 `--os-profile`【不確定】 |
| 2 | 2.14 Windows Launch Template 與 AMI | Image Builder 烘焙 AMI；user-data 啟用 Containers＋重開機、寫 config.yaml（cni: calico、token-file、taint）、等待 SSM 交付 token、`rke2.exe agent service --add`；節點 Ready 且帶 `windows-build=10.0.20348` | `docs/windows/2.14-launch-template.md`＋`docs/windows/userdata/windows-rke2-agent.ps1` | 197＋177 | Terraform 變數設計（文件層 HCL，9 個變數）＋Launch Template 骨架＋Image Builder component 草案（Containers 烘焙，避開 user-data 重開機續跑問題）＋**userdata PowerShell 完整腳本**（佔位符檢查、Containers 驗證、rke2.exe 下載＋SHA256＋重試、config.yaml、token 等待 30min、服務注册主路径＋New-Service 退路、日誌）＋驗證指令 | 未開始→交付範本完備（**未改 hwyuan-infra**） | Lab 不能建 IAM role（instance profile、SSM token 交付阻塞）；xlarge explicit deny；`agent service --add` 子命令存在性【不確定】；config.yaml `node-taint`／`token-file` 鍵名【不確定】；SG 埠需求【不確定】；授權模式未定案 |
| 3 | 2.15 Calico on Windows | Linux Pod ↔ Windows Pod 跨節點互通（VXLAN）；NetworkPolicy 在 Windows 節點生效；記錄 Windows 不支援 WireGuard 的影響 | `docs/windows/2.15-calico-windows.md` | 199 | 互通測試 Pod 範本（Linux curl＋Windows IIS）＋NetworkPolicy 4 案例範本（default deny／allow／入站／出站）＋MTU 計算與記錄模板（VXLAN 50 bytes、9001→~8950【推定】）＋**WireGuard 影響記錄文字**（供 SECURITY-BASELINE 引用，含三條對策） | 未開始→交付範本完備 | Lab 叢集 canal 非 Calico（雙重阻塞）；無 Windows 節點；Calico Windows 版本矩陣【不確定】；HNS×VXLAN 交互【未實測】；NetworkPolicy 實作細節【不確定】 |
| 4 | 2.16 Windows ECR 拉取 | Windows 版 ecr-credential-provider 可用，或改由控制器每 6 小時輪替 imagePullSecret；私有 ECR 映像可拉 | `docs/windows/2.16-ecr-pull.md` | 177 | **方案 B（6h 輪替）為主設計**＋方案 A 查證清單（上游 Windows 二進位存在性）＋CronJob／ClusterRole／RoleBinding／ServiceAccount 範本＋imagePullSecret（docker-server-secret）範本＋輪替邏輯伪码（含竞態缓解）＋驗證方法表 | 未開始→交付範本完備 | 上游 Windows 二進位【不確定】；Lab 不能建 IAM role（per-tenant ECR 角色阻塞）；ECR token 12h【推定】需復驗；與 2.1／2.7 ECR 權限整合未梳理 |
| 5 | 2.20 Windows 監控與日誌 | Windows 節點指標進 Prometheus、容器日誌進 Loki | `docs/windows/2.20-monitoring-logs.md` | 280 | windows_exporter DaemonSet 範本（nodeSelector＋toleration＋hostNetwork :9182 退路）＋ServiceMonitor 範本＋Grafana Alloy Windows 日誌收集 DaemonSet／ConfigMap（River 语法模板）／RBAC 範本＋containerd-on-Windows 日誌路徑不確定項與雙退路＋exporter 服務安裝退路脚本 | 未開始→交付範本完備 | containerd-on-Windows 日誌路徑【不確定】（最大不確定項）；windows_exporter K8s 部署形態【未實測】；Alloy Windows container 映像【不確定】；無 Windows 節點可測 |
| 6 | 2.21 Windows 映像相容性測試 | 至少 5 個代表映像（servercore、nanoserver、IIS、ASP.NET、PowerShell）部署並通過健康檢查；非 2022 映像被正確拒絕 | `docs/windows/2.21-image-compat.md` | 287 | 5 映像測試 Pod 範本（含 readinessProbe／command）＋nanoserver 健康檢查外部探測替代（3 方案，hostProcess 被准入拒不可用）＋拒絕案例範本 3 則（ltsc2019／自建非 2022／Linux 誤用 RC）＋kyverno CLI 扩展設計（不改 gitops）＋自建映像 Dockerfile（IIS／ASP.NET）＋generic-app 接入範例＋驗證方法表 | 未開始→交付範本完備 | 依赖链最長（2.13–2.19 全部未開始）；准入規則未含「非 2022 os.version 拒绝」；generic-app `os.version` 防呆【不確定】（BK 範圍）；MCR 映像路徑【不確定】 |

## 二、既有檔更新

| 檔案 | 變更 |
|---|---|
| `docs/windows/README.md` | 版本 v0.1→v0.2；狀態行改為「設計文件＋實作交付範本」；新增 §14「實作交付（工作包 BO）」：6 項交付檔索引＋交付內容摘要＋共同原則（範本佔位符、不確定標記、無金鑰、已知缺口移交） |

## 三、新增檔案清單（8 檔）

| 檔案 | 行數 | 說明 |
|---|---|---|
| `docs/windows/2.13-image-import.md` | 165 | 2.13 交付 |
| `docs/windows/2.14-launch-template.md` | 197 | 2.14 交付 |
| `docs/windows/userdata/windows-rke2-agent.ps1` | 177 | 2.14 userdata PowerShell 完整腳本（独立檔） |
| `docs/windows/2.15-calico-windows.md` | 199 | 2.15 交付 |
| `docs/windows/2.16-ecr-pull.md` | 177 | 2.16 交付 |
| `docs/windows/2.20-monitoring-logs.md` | 280 | 2.20 交付 |
| `docs/windows/2.21-image-compat.md` | 287 | 2.21 交付 |
| `docs/WORKPKG-BO.md` | 本檔 | 工作包報告 |

合計新增 1,682 行（不含本檔）。

## 四、驗收 self-check（對任務簡報之驗收標準）

1. **6 項各有實質內容**：✅ 上表 6 項；每項交付檔含「設計細節＋manifest YAML 範本（程式碼塊）＋預期結果＋驗證方法表」；2.14 另含完整 userdata PowerShell 腳本（独立檔，177 行）。最小交付檔 165 行（2.13），最大 287 行（2.21）。
2. **WORKPKG-BO.md 列齊**：✅ 本檔第一節 6 項＋第二節既有檔更新＋第三節檔案清單＋第五節未解決事項。
3. **README 狀態更新**：✅ v0.2＋§14 索引。
4. **範圍限制**：✅ 未改 `hwyuan-infra`／`hwyuan-charts`／`hwyuan-gitops`；未刪除或搬移任何檔案（仅新增＋README 两处 patch）。
5. **無金鑰**：✅ 交付檔無 token／密码／金鑰明文（2.14 token 经 SSM 外部交付、2.16 secret 由控制器寫入，範本仅结构）。
6. **不確定處理**：✅ 一律標【不確定】／【推定】／【未執行】，未猜測回填。

## 五、未解決事項（移交後續）

1. **所有部署與實測被三重阻塞**：憑證撤銷（explicit deny，叢集 API timeout）＋Lab 無 Windows 節點＋Lab 不能建 IAM role。全部 cluster/AWS 端验证【未執行】。
2. **需對外查證項**（本包未執行对外动作）：MCR 映像路徑與 foreign layer URL（2.13）、上游 credential-provider Windows 二進位（2.16）、Calico Windows 版本矩陣（2.15）、windows_exporter／Alloy container 映像（2.20）、RKE2 Windows `agent service --add` 與 config.yaml 鍵名（2.14）。
3. **准入規則缺口**：现有 `windows-validate.yaml`（2.17，WORKPKG-R）未含「非 2022 os.version／映像 tag 拒绝」规则；2.21 拒绝案例需此规则才能离线 CLI 验证。扩展设计见 `2.21-image-compat.md` §4，实作需改 gitops（非本包范围）。
4. **generic-app `os.version` 防呆**【不確定】：2.19 chart 是否已拒绝非 2022 os.version 需查 `hwyuan-charts`（BK 在跑，本包不改）。
5. **CNI 切換決策**：Lab 叢集 canal→Calico 屬叢集級決策，超出本包範圍（2.15 前置）。
6. **授權模式**：Windows Server per-core vs 自帶授權未定案（README §0），影響 2.14 AMI 烘焙合規与 2.18 計費。
7. **image-importer `--os-profile` 参数**【不確定】：2.13 Job 範本假設存在，實際參數名以 `hwyuan-operators/image-importer` 實作為準。
8. **userdata 腳本未经 Windows 環境驗證**：無 PSScriptAnalyzer／實機可跑；已做靜審（佔位符检查、冪等、退路、日誌），实測留待阻塞解除。
