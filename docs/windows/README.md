# Windows Server 2022 支援設計（任務 2.13–2.21）

> 版本：v0.3（2026-12-16，工作包 NA 對照最新 WORKPKG-KH／HS／MB／LN／I 更新狀態與缺口；原 v0.2）｜依據：`tasks.md` Phase 2B（第 327–345 行）、`project-brief.md`、`decisions.md` 第 13 項
> 狀態：設計文件＋**實作交付範本**（2.13／2.14／2.15／2.16／2.20／2.21 已由工作包 BO 產出交付檔，見 §14；2.17 已部分實作——`windows-validate` CEL 化並真 apply 到集群、READY=true、HostProcess DENY 實測，見 §6 現況更新〔WORKPKG-OD 註記〕；2.18／2.19 仍為設計）。所有標【未實測】者為尚未在環境中驗證的項目；標【推定】者為建議值，與實際情況不符時以實際為準。

## 0. 範圍與原則

- 平台只支援 `os.version` 10.0.20348.*（Windows Server 2022 ltsc2022 系列），其他 Windows 版本一律拒絕（任務 2.21 DoD）。
- Windows 節點為「專屬節點」形態，走 node-broker 動態建立流程（任務 2.18），與 Linux 共享池不同；隔离等级為 process 隔離，VXLAN 偽造風險已載明於服務條款（`decisions.md` 第 13 項）。
- Windows 節點需計入授權費（Windows Server 授權模型：per-core 或 on-premises 自帶授權【待確認 正式環境授權模式】）。
- 所有元件設計盡量重用既有 Linux 流程（Kata、Calico、ecr-credential-provider、Kyverno），只在 OS 分支處差異化。

## 1. 任務對照表

| 任務 | 名稱 | DoD 摘要 | 本文件章節 | 依賴 |
|---|---|---|---|---|
| 2.13 | Windows 映像匯入 | image-importer 匯入 MCR Windows 映像到 `mirror-public/` | §2 | image-importer（Phase 1） |
| 2.14 | Launch Template 與 AMI | Image Builder 烘焙 AMI；rke2 agent 加入叢集 | §3 | AMI 烘焙管線、SSM |
| 2.15 | Calico on Windows | 跨節點互通、NetworkPolicy 生效 | §4 | Calico（Phase 1） |
| 2.16 | Windows ECR 拉取 | ecr-credential-provider 或 imagePullSecret 輪替 | §5 | ECR、credential-provider |
| 2.17 | RuntimeClass 與准入 | `windows-2022` RuntimeClass；拒絕 privileged／HostProcess | §6 | Kyverno／VAP |
| 2.18 | node-broker 與 attestor | Windows 節點建立／回收、授權計費、EIP | §7 | node-broker（Phase 1） |
| 2.19 | generic-app Windows 模式 | `os: windows` 產生正確 Pod spec | §8 | portal-api、generic-app 模板 |
| 2.20 | 監控與日誌 | 指標進 Prometheus、日誌進 Loki | §9 | Prometheus／Loki（Phase 1） |
| 2.21 | 映像相容性測試 | 5 個代表映像通過；非 2022 被拒 | §10 | 全部上述 |

## 2. 任務 2.13：Windows 映像匯入【未實測】

**DoD 對照**：image-importer 可把 MCR 的 Windows Server 2022 映像（servercore、nanoserver）匯入 `mirror-public/`；處理 Windows 映像的層與 manifest 特性。

**預計實作**：
- MCR 位址：`mcr.microsoft.com/oss/kubernetes/windows-insiders` 不適用；官方來源為 `mcr.microsoft.com/windows/servercore/ltsc2022`、`mcr.microsoft.com/windows/nanoserver/ltsc2022`【未實測：路徑與 tag 需以 image-inspector 實查為準】。
- Windows 映像特性（與 Linux 差異）：
  - layer 使用 `windows/linux` 混合 media type；部分映像含 `application/vnd.docker.image.rootfs.foreign.diff.tar.gzip`（foreign layer，本體不在 registry，需對應 base image 的 `windows layers` 下載）。【未實測】
  - manifest 可能為 manifest list（多架構：amd64 only；Windows 映像一般無 arm64）。image-inspector 需正確解析 foreign layer 並記錄其來源，否則匯入後映像不可獨立運行。【未實測】
- 設計：image-importer 對 foreign layer 做「解析 → 下載 → 重新封裝為普通 layer」或「保留 foreign 引用＋在平台端提供對應 base layer」。傾向保留引用＋base layer 同步匯入，避免重打包造成層膨脹。【推定】
- 驗收：匯入 `mirror-public/windows/servercore:ltsc2022`、`mirror-public/windows/nanoserver:ltsc2022`，`docker manifest inspect`／crane 檢查 layer digest 可解析。

## 3. 任務 2.14：Launch Template 與 AMI

**DoD 對照**：Image Builder 烘焙 Windows Server 2022 AMI；user-data 啟用 Containers 功能並重開機、寫 `c:/etc/rancher/rke2/config.yaml`（`cni: calico`、`token-file`、taint）、等待 SSM 交付 token、`rke2.exe agent service --add`；節點 Ready 且帶 `node.kubernetes.io/windows-build=10.0.20348`。

**預計實作**：
- AMI 來源：優先使用 AWS 官方 Windows Server 2022 Base AMI（us-west-2）＋ Image Builder 元件安裝 Containers 功能（`Install-WindowsFeature Server-containers` 或 DISM enable `Containers`）；重開機後才套裝 rke2。【未實測：官方 AMI 是否已含 Containers 功能】
- user-data（SSM Document 或 EC2 user data PowerShell）步骤：
  1. 啟用 Containers 功能 → 重開機。
  2. 寫入 `c:/etc/rancher/rke2/config.yaml`：`cni: calico`、`node-taint: hwyuan.io/os=windows:NoSchedule`、server 位址、`token-file` 指向 SSM 交付的 token 路徑。
  3. 透過 SSM Send-Command 或 user-data 取得 server CA 與 token（token 不得寫死在 AMI；由 node-broker 在開機後經 SSM 交付）。【推定：交付通道用 SSM，避免把 token 放 user data】
  4. `c:\bin\rke2.exe agent service --add --service-name rke2-agent`（rke2.exe 來源：與 Linux 相同的版本固定策略，自 `mirror-public/` 或固定 URL 下載）。【未實測】
- 驗證點：節點 Ready 後 `kubectl get node <node> -o jsonpath='{.metadata.labels.node\.kubernetes\.io/windows-build}'` 應為 `10.0.20348`。
- Learner Lab 限制：Image Builder 與 SSM 在 Learner Lab 的可用性【未實測】；若被拒，需改用既有 AMI＋user-data 方式驗證。

## 4. 任務 2.15：Calico on Windows【未實測】

**DoD 對照**：Linux Pod ↔ Windows Pod 跨節點互通（VXLAN）；NetworkPolicy 在 Windows 節點生效；記錄 Windows 不支援 WireGuard 的影響。

**預計實作**：
- RKE2 Windows 節點以 `cni: calico` 運行；Calico Windows 支援（Calico for Windows / vxlan 模式）需確認版本相容【未實測】。
- 互通測試案例：Linux Pod（A 節點）↔ Windows Pod（B 節點），走 VXLAN overlay；記錄封包路徑與 MTU（VXLAN 開銷 50 bytes，Windows HNS 網路需對應 MTU）。【未實測】
- NetworkPolicy：Calico 的 Windows policy 支援以 HNS ACL／policy list 實作【推定：實作細節以 Calico 官方文件為準】；測試案例含 allow/deny 双向。
- WireGuard 影響：Windows 節點無法使用 Calico WireGuard 加密 overlay（Calico 對 Windows 僅支援 VXLAN/IPIP 類模式【未實測】），因此跨節點流量在 Linux 節點間可加密、到 Windows 節點段為明文 overlay；此限制需寫入安全文件與服務條款。

## 5. 任務 2.16：Windows ECR 拉取【待確認】

**DoD 對照**：Windows 版 ecr-credential-provider 可用，或改由控制器每 6 小時輪替 imagePullSecret；私有 ECR 映像可拉。

**預計實作**：
- 方案 A：Windows 版 `ecr-credential-provider`（若上游有 Windows 二進位【未實測：上游是否提供】），以 kubelet credential provider 機制在拉取時產出 token。
- 方案 B（退路）：控制器每 6 小時更新 namespace 內的 `imagePullSecret`（docker-server-secret），Windows Pod 以既有 secret 拉取。Amazon ECR token 有效期 12 小時【推定：依 ECR 文件】，6 小時輪替留一半緩衝。
- 決策順序：先確認方案 A 可行性；不可行即採方案 B，避免 Windows 路徑出現第二套認證邏輯。

## 6. 任務 2.17：RuntimeClass 與准入政策

> **現況更新（2026-12-16，工作包 NA 彙整 R／HS／MB／LN／GW）**：
> - `windows-2022` RuntimeClass 已落 `hwyuan-gitops/platform/runtimeclasses/windows-2022.yaml`（kustomize build OK，WORKPKG-R）；**集群尚未部署該 RC 物件**（WORKPKG-LN §三-2）。
> - `windows-validate` 已由 legacy ClusterPolicy **CEL 化**（ValidatingPolicy，WORKPKG-HS）、apiVersion 統一 `policies.kyverno.io/v1`（WORKPKG-MB）、**真 apply 到 lab cluster 且 READY=true**（WORKPKG-LN，2026-12-16 ~09:52 UTC）；kyverno CLI 測試 7/7 通過（WORKPKG-MB／LN）。
> - **集群實測准入行為**（WORKPKG-LN probe 矩陣）：HostProcess Pod **DENY**（`Windows Pod 不得使用 HostProcess 容器…`，webhook `...fail-e94d8fa6`）✅；privileged Pod 被 **K8s 核心驗證先擋**（`cannot be set for a windows pod`），CEL privileged 規則為纵深防御、表達式已由 CLI 7 斷言覆蓋；Linux Pod 誤用 windows-2022 RC 規則集群無法構造（無 RC 物件），CLI 斷言已覆蓋。
> - **残留缺口**：① VAP Windows 分支尚未實作（GW：`policies/vap/` 無 windows 規則；DoD「Kyverno 與 VAP 拒絕」僅 Kyverno 軌達成）；② mutate 對 Windows Pod 的租戶親和性注入未特別實測（dedicated-mutate-cel 已集群驗證注入邏輯，非 Windows 專項）；③ handler 命名仍【未實測】；④ 集群 apply 時政策檔為 v1alpha1（deprecated 警告），repo 已升 v1，待下次 sync。
> - **判定**：2.17 維持「部分」（VAP 分支＋RC 集群部署缺口），**不建議升完成**。

**DoD 對照**：RuntimeClass `windows-2022`（OS、build nodeSelector＋toleration）；Kyverno 注入租戶親和性；Kyverno 與 VAP 拒絕 privileged 與 HostProcess；測試案例通過。

**預計實作**：
- RuntimeClass 定義：
  ```yaml
  apiVersion: node.k8s.io/v1
  kind: RuntimeClass
  metadata:
    name: windows-2022
  handler: windows  # containerd 的 windows handler 名稱【未實測：rke2 Windows 節點上的 handler 命名】
  scheduling:
    nodeSelector:
      kubernetes.io/os: windows
  tolerations:
    - key: hwyuan.io/os
      operator: Equal
      value: windows
      effect: NoSchedule
  ```
- Kyverno mutate：對 `spec.os.name: windows` 或 RuntimeClass `windows-2022` 的 Pod，注入租戶 nodeSelector／亲和性（與 Linux 同一套租戶親和性邏輯，OS 分支）。
- Kyverno validate ＋ VAP（雙軌，任一失效仍有另一軌【推定：與 Linux 相同之defense-in-depth 原則】）：
  - 拒絕 `securityContext.windowsOptions.runAsContainerUser` 之外之特權設定？——實作上拒絕：`windowsOptions` 未授權欄位、`HostProcess` 容器（`hostProcess: true` 一律拒）、特權模式。
  - `allowHostProcessContainers: false`（kubelet/准入層）＋ Kyverno 規則雙重把關。
- 測試案例：合法 Windows Pod 通過；HostProcess Pod 被拒；特權 Windows Pod 被拒；Linux Pod 誤用 windows RuntimeClass 被拒。

## 7. 任務 2.18：node-broker 與 attestor：Windows 支援

**DoD 對照**：可建立／回收 Windows 2022 專屬節點並由 attestor 標記；授權費納入計費；EIP 流程可用。

> **盤點更新（2026-12-16，工作包 I／NA）**：node-broker `SUPPORTED_OS` 已含 `windows`（程式碼層，22 tests passed）；attestor 邏輯不分 OS；EIP 流程與 Linux 相同。**真集群 Windows 節點建立／回收實測未做**（Lab 無 Windows 節點；`iam:CreateRole` AccessDenied，WORKPKG-KH E16）。维持「部分」。

**預計實作**：
- node-broker 新增 `os: windows` 分支：Launch Template 取 Windows AMI＋Windows user-data（§3），taint 為 `hwyuan.io/os=windows:NoSchedule`。
- attestor：標記節點為 `hwyuan.io/attested-os=windows-2022`；attestor 需驗證 AMI ID 在核可清單內，防止租戶指定非 2022 AMI。【推定：核可清單由營運者維護】
- 計費：Windows 方案費用含授權費（per-core 授權模型之費用分攤【待確認：正式環境授權模式】；Learner Lab 僅驗證流程不驗證金額）。
- EIP 流程：與 Linux 相同（租戶申請＋營運者核准＋external-dns 建 `<應用>-<用戶>.node.hwyuan.uk`），Windows 節點不另開例外。

## 8. 任務 2.19：generic-app：Windows 模式

**DoD 對照**：`os: windows` 產生 `spec.os.name: windows`、RuntimeClass、健康檢查；不產生 dind。

**預計實作**：
- generic-app 模板新增 OS 分支：`os: windows` 時：
  - `spec.os.name: windows`（Pod spec 顶層欄位）。
  - `runtimeClassName: windows-2022`。
  - 健康檢查改用 HTTP probe（IIS／ASP.NET 預設 80）【推定：預設值，依應用設定可改】；不適用 exec probe 之 Linux 假設。
  - 不產生 dind／不注入 docker.sock 相關 volume。
  - 映像拉取自 `mirror-public/windows/...` 或租戶私有 ECR（§5 機制）。
- 測試：建立一個 IIS 範例應用，Pod 通過健康檢查並經入口網站顯示。

## 9. 任務 2.20：Windows 監控與日誌【待確認】

**DoD 對照**：Windows 節點指標進 Prometheus、容器日誌進 Loki。

**預計實作**：
- 節點指標：Windows 節點上部署 `windows_exporter`（DaemonSet，限定 `kubernetes.io/os: windows`）【推定：選用 windows_exporter，因_prometheus_windows_exporter_ 為社群標準；其他方案如 cAdvisor Windows 支援不完整】。
- 容器日誌：containerd on Windows 之日誌路徑與格式與 Linux 不同【未實測】；promtail/loki 之 Windows 支援需確認【未實測】。退路：以 SSM／CloudWatch Logs 收 Windows 節點日誌，再轉存。
- 驗收：Grafana 可見 Windows 節點 CPU／記憶體；Loki 可查 Windows 容器日誌。

## 10. 任務 2.21：Windows 映像相容性測試

**DoD 對照**：至少 5 個代表映像（servercore ltsc2022、nanoserver ltsc2022、IIS、ASP.NET on .NET Framework、PowerShell）部署並通過健康檢查；非 2022 映像被正確拒絕。

**預計實作**：
- 測試矩陣（全部【未實測】，為測試計劃）：
  | # | 映像 | 驗證點 |
  |---|---|---|
  | 1 | `servercore:ltsc2022` | 容器啟動、執行命令 |
  | 2 | `nanoserver:ltsc2022` | 容器啟動（最小映像、無 shell 工具之限制） |
  | 3 | IIS（`mcr.microsoft.com/windows/servercore/iis` 或自建） | HTTP 80 健康檢查、入口網站可達 |
  | 4 | ASP.NET on .NET Framework（IIS 承載） | HTTP 健康檢查 |
  | 5 | PowerShell（`mcr.microsoft.com/powershell`） | 腳本執行輸出 |
- 拒絕案例：`ltsc2019`、`ltsc2025`【未實測：是否存在】、自建非 2022 映像 → 准入／generic-app 層拒絕，錯誤訊息指明僅支援 10.0.20348.*。
- 執行方式：接入 Phase 3 測試管線（3.4 之 Windows 分支）。

## 11. 未實測事項汇總（設計階段無法回答，需實測）

1. MCR Windows 映像 foreign layer 實際行為（2.13）。
2. AWS 官方 Windows 2022 AMI 是否預含 Containers 功能；Image Builder／SSM 在 Learner Lab 可用性（2.14）。
3. Calico Windows 版本相容性與 NetworkPolicy 實作細節（2.15）。
4. Windows 版 ecr-credential-provider 是否存在（2.16）。
5. rke2 Windows 節點 containerd handler 命名（2.17）。
6. containerd on Windows 日誌格式與 Loki 收集路徑（2.20）。
7. 正式環境 Windows 授權模式（2.18 費用）。

## 12. 與既有文件的關係

- `decisions.md` 第 13 項（方案邊界）、第 19 項（控制節點升級觸發）為準。
- 安全風險（VXLAN 偽造、process 隔離）見 `project-brief.md` 風險 R10 與服務條款（由 docs/legal 子代理負責，本文件不重述）。
- 結案報告與 STATUS-MATRIX 不在本文件維護範圍。

## 13. 2.13–2.21 評估補充（WORKPKG-W）

> 新增日期：2026-12-16。工作包 W 為 Phase 2／Windows 未開始項目各寫一份獨立設計評估文件（`docs/evaluations/`），本節索引各檔與本 README 章節的對應關係。各評估檔含：目的、DoD 逐條對應、開源元件選型（版本＋來源 URL）、部署方式、風險與限制（含 Learner Lab IAM 受限與 xlarge explicit deny）、預期實作步驟（≤4h 一單位）、驗收方式。

| 任務 | 專屬評估檔 | 對應本 README 章節 | 補充重點 |
|---|---|---|---|
| 2.13 | `docs/evaluations/windows-image-import.md` | §2 | foreign layer 處理傾向「重新封裝」為主、保留引用為備選（與 §2 原傾向不同，理由：mirror 完整自主）；選型 crane／oras；MCR 路徑全標【不確定】待實查 |
| 2.14 | `docs/evaluations/windows-launch-template.md` | §3 | Terraform 變數設計（`windows_ami_id`、`windows_instance_type` 等）＋user-data PowerShell 流程偽碼；建議 Containers 啟用放 Image Builder 而非 user-data（避開重開機續跑問題）；僅文件，未改 `hwyuan-infra` |
| 2.15 | `docs/evaluations/windows-calico.md` | §4 | 測試矩陣（互通＋NetworkPolicy 4 案例）；Lab 叢集現況 canal 非 Calico 的雙重阻塞已載明；WireGuard 影響對策三條 |
| 2.16 | `docs/evaluations/windows-ecr-pull.md` | §5 | 建議直接以方案 B（6h 輪替 imagePullSecret）為主設計，方案 A 僅作查證；ECR token 12h 有效期為【推定】 |
| 2.20 | `docs/evaluations/windows-monitoring-logs.md` | §9 | 日誌收集優先評估 Grafana Alloy（Windows 一等支援【推定】）；windows_exporter 的 K8s DaemonSet 部署形態不確定，退路＝Windows 服務＋hostNetwork |
| 2.21 | `docs/evaluations/windows-image-compat.md` | §10 | 離線可做部分：kyverno CLI 拒絕測試擴展（非 2022 os.version）；nanoserver 健康檢查需外部探測替代【推定】 |

**共同結論**：
1. ~~全部 Windows 項目受三重阻塞：憑證撤銷（explicit deny，叢集 API timeout）、Lab 無 Windows 節點、Lab 不能建 IAM role~~ → **NA 更新**：憑證撤銷阻塞已失效（WORKPKG-LF：STS 憑證有效；KH：ECR push/pull、LT DryRun、RunInstances DryRun 全实测通过）；Lab 無 Windows 節點、Lab 不能建 IAM role（E16）两項仍成立；Image Builder 服务 AccessDenied（E17）。剩餘阻塞下，2.13 已实作完成（KH），其余集群端驗證仍標【未實測】。
2. 2.14 的 Terraform／user-data 設計已文件化，**未修改 `hwyuan-infra` 任何檔案**（範圍限制）。
3. 不確定項（MCR 路徑、Calico Windows 版本矩陣、ecr-credential-provider Windows 二進位、containerd-on-Windows 日誌路徑、windows_exporter 部署形態）一律標【不確定】，待實測回填，未猜測。
4. 逐項狀態彙整見 `docs/WORKPKG-W.md`。

## 14. 實作交付（工作包 BO，2026-12-16）

> 工作包 BO 將 §2／§3／§4／§5／§9／§10 的設計變成可交付的程式碼與文件範本。**範圍限制：只寫 `docs/windows/`（新檔）與 `docs/WORKPKG-BO.md`；未改 `hwyuan-infra`（AP 在跑）、`hwyuan-charts`（BK 在跑）、`hwyuan-gitops`。** 所有 manifest YAML 範本以程式碼塊寫入交付檔（未部署、含 REPLACE_* 佔位符）；userdata PowerShell 為獨立腳本檔。逐項狀態彙整見 `docs/WORKPKG-BO.md`。

| 任務 | 交付檔 | 交付內容摘要 |
|---|---|---|
| 2.13 | `docs/windows/2.13-image-import.md` | foreign layer repackage 設計＋映像清單 ConfigMap 範本＋image-importer Job 範本＋crane 實查指令序列 |
| 2.14 | `docs/windows/2.14-launch-template.md`＋`docs/windows/userdata/windows-rke2-agent.ps1` | Terraform 變數設計（文件層 HCL）＋Image Builder component 草案＋**userdata PowerShell 完整腳本**（Containers 檢查、rke2.exe 下載＋SHA256、config.yaml、token 等待、服務注册＋退路、日誌） |
| 2.15 | `docs/windows/2.15-calico-windows.md` | 互通測試 Pod 範本（Linux＋Windows）＋NetworkPolicy 4 案例範本＋MTU 記錄模板＋WireGuard 影響記錄文字 |
| 2.16 | `docs/windows/2.16-ecr-pull.md` | 方案 B（6h 輪替）為主設計＋CronJob／RBAC／imagePullSecret 範本＋輪替邏輯伪码＋方案 A 查證清單 |
| 2.20 | `docs/windows/2.20-monitoring-logs.md` | windows_exporter DaemonSet＋ServiceMonitor 範本＋Alloy Windows 日誌收集 DaemonSet／ConfigMap／RBAC 範本＋日誌路徑退路 |
| 2.21 | `docs/windows/2.21-image-compat.md` | 5 映像測試 Pod 範本＋nanoserver 健康檢查替代＋拒絕案例範本（ltsc2019／自建／Linux 誤用）＋kyverno CLI 扩展設計＋自建映像 Dockerfile |

**共同原則**（與 §13 一致並延伸）：
1. 全部交付為「設計＋範本」層：範本含 `REPLACE_*`／`@@占位符@@`，部署時替換；BO 時點未執行任何 kubectl／aws CLI／對外动作。（NA 註：「憑證撤銷」理由已失效——KH 其後已实測 ECR／EC2 操作；Lab 無 Windows 節點仍成立。）
2. 不確定項一律標【不確定】、建議值標【推定】、未跑標【未執行】，未猜測回填。
3. 無任何金鑰／token 寫入交付檔（全域規則）；2.14 userdata 與 2.16 secret 範本均以外部交付／控制器寫入設計。
4. 已知缺口（移交後續；NA 更新查證結果）：2.21 准入規則未含「非 2022 os.version 拒绝」——**仍成立**（windows-validate 現行 3 條規則無此項，LN 集群部署版同）；generic-app `os.version` 防呆——**已查證：未实作**（`values.schema.json` 僅 `os` enum `["linux","windows"]`，無 os.version／20348 校验；windows_test 存在且 unittest 50/50 通過，WORKPKG-MC）；RKE2 Windows `agent service --add` 子命令存在性【不確定】——仍待實測。

## 15. 後續證據更新（WORKPKG-NA 對照，2026-12-16 晚）

> 本節為工作包 NA 對 STATUS-MATRIX「部分」8 列（2.13–2.18、2.20、2.21）與最新 WORKPKG 的對照結論。證據來源按時序：BO（設計交付）→ R／GW／I（repo 補丁與盤點）→ HS／MB（windows-validate CEL 化＋v1 統一）→ **KH（真 Lab 實測：ECR 數據面、MCR 映像結構、2.13 實際匯入、2.14 權限邊界、2.16 方案 A 查證）** → LF（STS 憑證有效）→ LN（5 條 CEL 政策真 apply＋准入實測）。逐項判定见 `docs/WORKPKG-NA.md`。

| 任務 | 最新證據 | 判定 |
|---|---|---|
| 2.13 | KH 已实际匯入 servercore＋nanoserver 到 ECR `mirror-public/windows/`，digest 與來源一致（E10／E14／E15）；無 foreign layer（E8／E9） | **建議升完成**（DoD 兩條均達成；残留：image-importer operator 本體未部署、Pod 內 crane 未驗證——屬實作强化项，不阻擋 DoD） |
| 2.14 | LT／RunInstances DryRun 通過（E18／E19）、377 個 Windows AMI 可讀（E20）；但 Image Builder AccessDenied（E17）、iam:CreateRole AccessDenied（E16）→ 無 Windows 節點、DoD「節點 Ready 帶 windows-build 標籤」未達成 | 维持「部分」 |
| 2.15 | 無新實測；集群為 canal 非 Calico、無 Windows 節點两项阻塞不变（憑證撤銷阻塞已失效） | 维持「部分」 |
| 2.16 | 方案 A Windows 二进位确认存在（E24）、token 12h 实測（E23／E5）、ECR 數據面解凍（E22）、LabRole 含 ECR 唯读（E26）、Linux 侧私有 ECR 拉取实证（E25）；Windows 節點端未測、方案 B controller 未部署 | 维持「部分」（大幅推進；建議矩陣註記更新——原註「方案 A 二进位不確定」已过时） |
| 2.17 | windows-validate CEL 化（HS）→ v1（MB）→ 集群 apply READY=true＋HostProcess DENY 实测（LN）；CLI 7/7；RC yaml 完備但未入集群；VAP Windows 分支缺失 | 维持「部分」（原註「集群 NotFound／legacy 型」已过时，建議矩陣註記更新） |
| 2.18 | WORKPKG-I 盤點：broker `SUPPORTED_OS` 已含 windows（22 tests）；無真集群 Windows 实測 | 维持「部分」 |
| 2.20 | 無新實測證據；瓶頸剩「無 Windows 節點」 | 维持「部分」 |
| 2.21 | servercore／nanoserver 已入 mirror-public（矩陣 #1／#2 前置就緒）；准入仍無「非 2022 拒绝」規則；generic-app 無 os.version 防呆（已查證） | 维持「部分」 |

**共同事实更新**：「憑證撤銷（explicit deny）」作为阻塞理由已全面失效（LF＋KH）；剩余真阻塞＝① Lab 無 Windows 節點、② `iam:CreateRole`／Image Builder AccessDenied（E16／E17）、③ Lab 集群 CNI 為 rke2-canal。
