# 工作包 W：Phase 2／Windows 未開始項目的設計評估文件（WORKPKG-W）

> 產生日期：2026-12-16。依據：`plan/docs/tasks.md`（2.1a、2.1b、2.9、2.11、2.13–2.16、2.20、2.21 之 DoD 原文）、`docs/phase2-coverage.md`、`docs/WORKPKG-R.md`、`docs/windows/README.md`、`docs/IAC-STATE.md`、`docs/DECISIONS-LOG.md`。
> 範圍聲明：本包僅寫設計評估文件；未修改任何 repo 程式碼（含 `hwyuan-infra`）、未修改 STATUS-MATRIX.md／docs/INDEX.md／結案報告；未呼叫任何 aws CLI／kubectl（憑證已撤、叢集 API timeout）；未寫入任何金鑰。
> 狀態定義：本包產出均為「設計文件」，各任務在矩阵上仍屬「未開始／部分」，實作與實測留待後續工作包。

## 一、逐項狀態與檔案路徑（10 項）

| # | 任務 | 本包產出檔案 | 行數 | DoD 摘要（tasks.md 原文） | 任務狀態 | 主要缺口／阻塞 |
|---|---|---|---|---|---|---|
| 1 | 2.1a 租戶自助備份 | `docs/evaluations/tenant-self-backup.md` | 64 | 租戶可對持久卷建立快照、還原、下載備份；費用計入帳單 | 未開始→設計文件 | Velero 既有底座（2.1 部分）；自助入口、RBAC 隔離、presigned URL 下載、費用歸戶（依賴 1.44 OpenCost 未開始）均未做；Lab 不能建 IAM role |
| 2 | 2.1b AWS Backup 跨帳號跨 Region | `docs/evaluations/aws-backup-cross-account.md` | 66 | RDS 與 EBS 快照複製到備份帳號與第二 Region；還原演練成功 | 未開始→設計文件 | 本質上無法在單一 Lab 帳號完成（無備份帳號、僅 us-west-2、不能建 IAM role）；屬正式環境任務 |
| 3 | 2.9 Spot 共享池 | `docs/evaluations/spot-shared-pool.md` | 77 | priority expander 優先 Spot；中斷時 Pod 遷移成功 | 未開始→設計文件（**本包新建，先前完全無文件**） | 既有 cluster-autoscaler 用 least-waste expander，需改 priority；aws-node-termination-handler 未部署；Lab 不能建 IAM role（SQS 阻塞）、xlarge explicit deny；憑證撤銷中 |
| 4 | 2.11 Argo CD 效能調校 | `docs/evaluations/argocd-performance.md` | 72 | 2,000 個測試 Application 壓測；必要時開 controller sharding | 未開始→設計文件（補充 `phase2-remaining.md` §四） | Argo CD 未安裝到 Lab（`lab/ARGOCD-BOOTSTRAP.sh` 未執行）；叢集 API timeout；所有調校參數【推定】 |
| 5 | 2.13 Windows 映像匯入 | `docs/evaluations/windows-image-import.md` | 59 | image-importer 可把 MCR 的 Windows Server 2022 映像（servercore、nanoserver）匯入 `mirror-public/`；處理 Windows 映像的層與 manifest 特性 | 未開始→設計文件（補充 `windows/README.md` §2） | MCR 路徑與 foreign layer 細節【不確定】需實查；Lab ECR push 冻結；foreign layer repackage 正確性未驗 |
| 6 | 2.14 Windows 2022 Launch Template 與 AMI | `docs/evaluations/windows-launch-template.md` | 77 | Image Builder 烘焙 Windows Server 2022 AMI；user-data 啟用 Containers 功能並重開機、寫 config.yaml、等待 SSM 交付 token、`rke2.exe agent service --add`；節點 Ready 且帶 `node.kubernetes.io/windows-build=10.0.20348` | 未開始→設計文件（補充 `windows/README.md` §3） | **Terraform 變數設計與 user-data 流程已文件化，未改 `hwyuan-infra` 檔案**；Lab 不能建 IAM role（per-node profile、SSM token 交付阻塞）；xlarge explicit deny（僅 large 級）；Image Builder／SSM 在 Lab 可用性【未實測】 |
| 7 | 2.15 Calico on Windows 驗證 | `docs/evaluations/windows-calico.md` | 55 | Linux Pod ↔ Windows Pod 跨節點互通（VXLAN）；NetworkPolicy 在 Windows 節點生效；記錄 Windows 不支援 WireGuard 的影響 | 未開始→設計文件（補充 `windows/README.md` §4） | Lab 叢集現況為 rke2-canal 非 Calico（雙重阻塞）；Calico Windows 版本支援矩陣【不確定】 |
| 8 | 2.16 Windows ECR 拉取 | `docs/evaluations/windows-ecr-pull.md` | 60 | Windows 版 ecr-credential-provider 可用，或改由控制器每 6 小時輪替 imagePullSecret；私有 ECR 映像可拉 | 未開始→設計文件（補充 `windows/README.md` §5） | 上游 Windows 二進位存在性【不確定】；本包建議直接以方案 B（輪替控制器）為主設計；Lab ECR／IAM 阻塞 |
| 9 | 2.20 Windows 監控與日誌 | `docs/evaluations/windows-monitoring-logs.md` | 59 | Windows 節點指標進 Prometheus、容器日誌進 Loki | 未開始→設計文件（補充 `windows/README.md` §9） | containerd-on-Windows 日誌路徑【不確定】；windows_exporter 之 K8s 部署形態【未實測】；無 Windows 節點可測 |
| 10 | 2.21 Windows 映像相容性測試 | `docs/evaluations/windows-image-compat.md` | 57 | 至少 5 個代表映像（servercore ltsc2022、nanoserver ltsc2022、IIS、ASP.NET on .NET Framework、PowerShell）部署並通過健康檢查；非 2022 映像被正確拒絕 | 未開始→設計文件（補充 `windows/README.md` §10） | 依賴鏈最長（2.13–2.19 全部未開始）；離線可做：kyverno CLI 拒絕測試擴展（尚未做）；nanoserver 健康檢查方式需調整【推定】 |

## 二、既有檔更新

| 檔案 | 變更 |
|---|---|
| `docs/windows/README.md` | 新增 §13「2.13–2.21 評估補充（WORKPKG-W）」：各評估檔索引＋補充重點＋共同結論（三重阻塞、未改 infra、不確定項處理原則） |

## 三、驗收 self-check（對任務簡報之驗收標準）

1. **至少 10 份新評估文件存在**：✅ 上表 10 份（`docs/evaluations/` 新增 9 份＋`docs/windows/README.md` §13 索引；其中 2.11 為既有 §四 之獨立補充檔，2.13–2.16、2.20、2.21 為 README 各節之獨立評估檔）。
2. **每份 ≥50 行**：✅ 最小 55 行（windows-calico.md），最大 77 行；行數以 `wc -l` 實測回填（見上表）。
3. **WORKPKG-W.md 列齊 10 項**：✅ 本檔第一節。

## 四、未解決事項（移交後續）

1. 所有叢集端／AWS 端實測均被阻塞（憑證撤銷 explicit deny、叢集 API timeout、Lab 無 Windows 節點）；各檔已列「阻塞解除後」的實測步驟。
2. 不確定項彙整：MCR Windows 映像路徑與 foreign layer 細節（2.13）、Calico Windows 版本支援矩陣（2.15）、ecr-credential-provider Windows 二進位（2.16）、containerd-on-Windows 日誌路徑（2.20）、windows_exporter K8s 部署形態（2.20）、RKE2 Windows agent 命令细節（2.14）、AWS Backup cross-account principal（2.1b）——均標【不確定】，未猜測。
3. 依賴任務：2.1a→1.44 OpenCost；2.11→1.1 Argo CD 安裝；2.13–2.21→2.14/2.17/2.18/2.19 鏈；2.15→叢集 CNI 切換决策（canal→Calico，屬叢集級决策，超出本包范围）。
4. `docs/phase2-coverage.md` 与 STATUS-MATRIX 之状態栏更新不在本包范围（范围限制），建议主代理於結辦時同步。
