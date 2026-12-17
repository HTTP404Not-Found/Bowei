# 工作包 R：Phase 2 評估類與 Windows Server 支援（WORKPKG-R）

> 產生日期：2026-12-16。依據：`docs/WORK-BREAKDOWN-REMAIN.md` R 節（17 項、59h）、`docs/phase2-coverage.md`、`STATUS-MATRIX.md`、`docs/evaluations/*`、`docs/windows/README.md`、`plan/docs/tasks.md` Phase 2A/2B/2D。
> 範圍聲明：本包僅盤點＋小幅補缺；集群實測項受 Lab 環境阻塞（DiskPressure、單控制節點、無 Windows 節點），僅列狀態與缺口。
> 全域限制：本檔不得含金鑰、憑據、token 內容。

## 總覽（R 節 17 項）

R 節「17 項」＝評估類 9 項（2.7–2.12、2.27–2.29）＋Windows 類 8 項（2.13–2.18、2.20、2.21）。
**2.19 不在 R 節 17 項內**（屬 generic-app chart／工作包 H 範疇，現況「部分」：`hwyuan-charts` STATUS-FOLLOWUP §2.19 已有 `examples/windows.yaml`＋防呆渲染）。任務簡報寫「2.13–2.21」係含 2.19 之寬計；以 R 節原文為準。

| # | 任務 | 文件／實作現況 | 矩陣狀態 | 主要缺口 |
|---|---|---|---|---|
| 2.7 | 從 Git repo 建置 | 設計文件（`evaluations/phase2-remaining.md` §三） | 未開始 | image-builder operator（BuildKit in Kata）未實作；BuildKit rootless 在 Kata 內可行性【未實測】 |
| 2.8 | Sysbox 節點池評估 | 評估草稿（`evaluations/sysbox.md`） | 部分 | 比較表已備；Lab 實測未做（Sysbox 需改節點核心，Lab 可行性【未實測】） |
| 2.9 | Spot 共享池 | **無專屬評估檔** | 未開始 | R 節聲稱「已有對應評估草稿」與實情不符（`evaluations/` 查無 spot 檔，僅 `load-aware-scheduling.md` 附帶提及）；需先補草稿（中斷處理、容量池策略、與 node-broker 交互） |
| 2.10 | EFS 跨 AZ 共享卷評估 | 評估草稿（`evaluations/efs.md`） | 部分 | EFS CSI 在 Kata 內可用性與效能實測未做；AZ 故障資料可用性驗證未做 |
| 2.11 | Argo CD 效能調校 | 設計文件（`evaluations/phase2-remaining.md` §四；`lab/ARGOCD-BOOTSTRAP.md`） | 未開始 | 2,000 Application 壓測未做；Argo CD 未安裝到 Lab；調校參數全【推定】 |
| 2.12 | staging 環境 | 設計文件（`evaluations/staging-env.md`） | 部分 | 同一套 Terraform 以變數產生 staging 未實作／未驗證（Terraform 尚未 apply，見 0.8、IAC-STATE.md） |
| 2.13 | Windows 映像匯入 | 設計文件（`windows/README.md` §2） | 未開始 | MCR ltsc2022 路徑需實查；foreign layer 解析與 base layer 同步匯入策略未驗 |
| 2.14 | Windows LT 與 AMI | 設計文件（`windows/README.md` §3） | 未開始 | Image Builder／SSM 在 Lab 可用性【未實測】；Lab 僅 t3.large Windows，授權與磁碟風險 |
| 2.15 | Calico on Windows 驗證 | 設計文件（`windows/README.md` §4） | 未開始 | 全部【未實測】；且 Lab 叢集實際用 rke2-canal 非 Calico（0.25），雙重阻塞 |
| 2.16 | Windows ECR 拉取 | 設計文件（`windows/README.md` §5）【待確認】 | 未開始 | 方案 A（Windows 版 ecr-credential-provider）上游是否存在未確認；退路方案 B（控制器每 6h 輪替 imagePullSecret）已定義未實作 |
| 2.17 | RuntimeClass 與准入政策（Windows） | 設計（§6）＋**gitops YAML（本包補缺後完備）** | 未開始 | 見下方「本包補缺記錄」；仍缺：Kyverno mutate 租戶親和性注入、VAP Windows 分支、集群實測 |
| 2.18 | node-broker／attestor Windows | 設計文件（`windows/README.md` §7） | 未開始 | Windows 分支（授權計費、EIP、OS 參數）未實作；Lab 禁建 IAM role 阻塞 per-tenant 角色 |
| 2.20 | Windows 監控與日誌 | 設計文件（`windows/README.md` §9）【待確認】 | 未開始 | windows_exporter DaemonSet 方案未定案；containerd-on-Windows 日誌路徑與 Loki 收集【未實測】 |
| 2.21 | Windows 映像相容性測試 | 設計文件（`windows/README.md` §10） | 未開始 | 5 映像測試矩陣僅為計劃；「非 2022 一律拒絕」未做；依賴 2.13–2.20 全部 |
| 2.27 | 原地調整資源評估 | 評估草稿（`evaluations/inplace-pod-resize.md`） | 部分 | In-Place Pod Resize 在 Kata Pod 上是否生效未驗證；與 Argo CD 期望狀態同步策略未定 |
| 2.28 | 負載感知排程評估 | 評估草稿（`evaluations/load-aware-scheduling.md`） | 部分 | scheduler-plugins 方案比較、搬移次數量測未做；與 node-broker／Spot（2.9）交互未定 |
| 2.29 | 升級 3 台控制節點（選做） | 設計＋驗證計劃（`evaluations/three-control-nodes.md`） | 未開始 | 觸發條件（付費租戶或承諾 SLA）未達；需 AZ b、c 各加 1 台＋內部 NLB 9345（0.21 未開始）；Lab 配額不確定 |

統計（以本盤點口徑）：有設計／評估文件但無實測＝14（2.7、2.8、2.10–2.18 除 2.17 外、2.20、2.21、2.27–2.29）；其中 2.17 已達「YAML 完備＋CLI 測試通過」；完全無文件＝1（2.9）。集群實測：0 項完成（受 Lab 阻塞）。

---

## 本包補缺記錄（2026-12-16，hwyuan-gitops 小幅）

任務 2.17 盤點時發現 **`policies/kyverno/windows-validate.yaml` 是孤兒檔**：政策本體已寫好（拒 HostProcess、拒特權 Windows Pod、拒 Linux Pod 誤用 windows-2022 RuntimeClass），但未列入 `policies/kyverno/kustomization.yaml`，經 `platform/kyverno-policies` 部署時永遠不會生效。本包已修：

1. `policies/kyverno/kustomization.yaml`：補入 `windows-validate.yaml`。
2. 新增 `policies/kyverno/tests/windows-validate/`（kyverno-test.yaml＋namespace＋pass＋deny 三檔）：合法 Windows Pod 通過、HostProcess／特權／Linux 誤用 RC 被拒。
3. `KYVERNO-CLI-TESTS.md`：更新測試計數（六目錄 26 tests）。

**驗證（實際輸出）**：
```
kyverno test tests/windows-validate/ → Test Summary: 6 tests passed and 0 tests failed
kubectl kustomize policies/kyverno        → BUILD OK（6 resources，含 windows-validate）
kubectl kustomize platform/runtimeclasses → BUILD OK（windows-2022.yaml 已在內）
kubectl kustomize platform/kyverno-policies → BUILD OK
```

2.17 剩餘缺口（不在本包寫入範圍）：Kyverno mutate 注入 Windows 租戶親和性（§6 第 1 點）、VAP 之 Windows 分支（現有 `tenant-runtimeclass-and-nodes.yaml` 僅管 Linux tier 邏輯）、Handler 命名於 rke2 Windows 節點之實測（§11）。

---

## 「Phase 2 coverage」與 STATUS-MATRIX 口徑差（④；僅記錄，不改矩陣）

兩份文件對「有設計文件、無實測」項的分類不一致：

| 項 | `docs/phase2-coverage.md`（四級：完成／部分／設計文件／未開始） | `STATUS-MATRIX.md`（三級：完成／部分／未開始） |
|---|---|---|
| 2.8、2.10、2.12、2.27、2.28 | 設計文件 | **部分** |
| 2.11、2.29 | 設計文件 | **未開始** |
| 2.9 | 未開始（無專屬評估檔） | 未開始（一致） |

即：同樣「有文件無實測」，矩陣對 2.8／2.10／2.12／2.27／2.28 記「部分」、對 2.11／2.29 記「未開始」，內部也不一致。
**建議統一口徑**（留待主 agent 決定後回填矩陣）：「有設計／評估文件但無實測＝部分；完全無文件＝未開始」。依此口徑，2.11 與 2.29 應改「部分」。本包未改 `STATUS-MATRIX.md` 與 `phase2-coverage.md`。

---

## 執行建議（依 WORK-BREAKDOWN R 節下一步）

1. **不需 cluster 即可推進**：
   - 2.9：先補 Spot 共享池評估草稿（中斷處理、容量池策略、與 node-broker 交互）——目前連草稿都没有，是 R 節敘述與實情唯一不符處。
   - 2.16：確認上游 ecr-credential-provider 是否有 Windows 二進位；無則拍板方案 B（6h 輪替 imagePullSecret）。
   - 2.20：定案 windows_exporter DaemonSet＋日誌收集路徑（或 CloudWatch Logs 退路）。
   - 2.17：補 mutate 與 VAP 分支（可沿用本包 CLI 測試模式驗證）。
2. **需 Lab 集群（受 DiskPressure／Kyverno webhook 故障阻塞，见 WORKPKG-S）**：2.8、2.10、2.11、2.27、2.28 實測回填；2.12 需 Terraform 先 apply（0.8）。
3. **Windows 系列**：先做 2.13／2.14（建一台 t3.large Windows 試），再決定 2.15–2.21 全套；2.15 另受「Lab 用 canal 非 Calico」阻塞，需先决策是否切 Calico。
4. **2.29 列選做、最後做**：觸發條件未達且 Lab 配額不確定。

## 與其他文件的關係

- `docs/phase2-coverage.md`：R 項目的逐項覆蓋率明細（含依賴與阻塞），本檔為 R 工作包視角的濃縮＋補缺記錄。
- `docs/windows/README.md`：2.13–2.21 設計主文件（v0.1）；§6 之 YAML 現已部署鏈完備（見上）。
- `docs/evaluations/*`：2.7–2.12、2.27–2.29 評估草稿；2.9 缺草稿。
- `STATUS-MATRIX.md`：本檔「口徑差」節記錄其與 coverage 表之分類不一致；矩陣更新留待主 agent。