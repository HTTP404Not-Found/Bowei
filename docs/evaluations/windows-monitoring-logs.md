# 評估：Windows 監控與日誌（任務 2.20）

> 版本：v0.1（2026-12-16）｜工作包 W｜依據：`plan/docs/tasks.md` 第 342–343 行 DoD（`[待確認]`）。
> 本檔補充 `docs/windows/README.md` §9，給出元件版本、部署與驗收；未呼叫任何 aws CLI／kubectl。

## 1. 目的

讓 Windows 2022 節點（2.14）的系統指標（CPU、記憶體、disk、網路）進入既有 Prometheus（kube-prometheus-stack），Windows 容器日誌進入既有 Loki，使營運者能在同一 Grafana／Loki 界面同時觀察 Linux 與 Windows 工作負載。

## 2. 對應 DoD 逐條

DoD 原文：「Windows 節點指標進 Prometheus、容器日誌進 Loki」。

| DoD 項目 | 設計回應 |
|---|---|
| 節點指標進 Prometheus | **windows_exporter**（prometheus-community）：DaemonSet 或每節點 sidecar，限定 `kubernetes.io/os: windows` 排程；暴露 :9182/metrics【推定：windows_exporter 預設埠】；Prometheus 以 ServiceMonitor/scrape config 抓取（既有 kube-prometheus-stack 加 windows 抓取規則【推定：需确認既有 scrape 配置方式】） |
| 容器日誌進 Loki | containerd on Windows 的容器日誌路徑與格式**不確定**【不確定：Linux 侧 containerd 寫 `/var/log/pods/...`；Windows 侧路徑不同，需實查】。方案：① promtail/Alloy Windows 版（**Grafana Alloy 有 Windows 支援**【推定：alloy 官方支援 windows】）讀取容器日誌文件→Loki；② 退路：SSM/CloudWatch Logs 收 Windows 節點日誌再轉存（多一套管線，不傾向）。先採①，路徑与格式以實測回填 |

## 3. 開源元件選型

| 元件 | 版本 | 來源 | 用途 |
|---|---|---|---|
| windows_exporter | v0.2x（實作時取 stable【不確定：版本號】） | https://github.com/prometheus-community/windows_exporter / https://prometheus-community.github.io/windows_exporter/ | 節點指標；官方提供 Windows 安裝方式（MSI／exe） |
| Grafana Alloy（替代 promtail） | v1.x【不確定】 | https://grafana.com/oss/alloy/ | 日誌收集；支援 Windows【推定】 |
| promtail（既有 Linux 侧） | 随 Loki 版本 | https://grafana.com/oss/loki/ | 若 Windows 支援不足則換 Alloy |
| Loki／kube-prometheus-stack | 既有（Phase 1） | `hwyuan-gitops/platform/` | 既有后端 |

**選型結論**：指標＝windows_exporter（社群標準，README §9 已倾向）；日誌收集＝優先評估 Grafana Alloy（Windows 一等支援【推定】），promtail Windows 支援不確定時不采用。

## 4. 部署方式（K8s manifests）

- 新增 `hwyuan-gitops/platform/windows-exporter/`：DaemonSet（nodeSelector `kubernetes.io/os: windows`、toleration `hwyuan.io/os=windows`）；image 取官方 mcr 映像【不確定：官方是否提供 container 映像；windows_exporter 主要為 Windows 服務安裝，container 化需确認【未實測】】→ 若無官方映像，退路＝以 PowerShell 安裝為 Windows 服務＋hostNetwork 暴露 :9182【推定】。
- `platform/kube-prometheus-stack`：新增 windows scrape 規則（ServiceMonitor 或 ConfigMap patch）。
- 新增 `platform/alloy-windows/`（或並入既有 loki 目錄）：Windows DaemonSet 收集器，日誌路徑變數化【未實測】。
- **不改 repo 程式碼**：本文件僅設計。

## 5. 風險與限制

1. **containerd on Windows 日誌路徑不確定**【未實測】：這是 2.20 最大不確定項；退路（CloudWatch）成本与 Complexity 較高。
2. **windows_exporter 的 K8s 部署形態不確定**【未實測】：官方以 Windows 服務為主，DaemonSet 化需自製映像或 hostNetwork 變通。
3. **Learner Lab 阻塞**：無 Windows 節點（2.14 未做）＋憑證撤銷（explicit deny）→ 全部【未實測】。
4. **xlarge explicit deny**：Windows 節點僅 large 級，exporter 本身開銷小【推定】，風险低。
5. **既有叢集為 canal 非 Calico**（2.15 同樣阻塞）：不直接影響監控，但反映叢集現況与設計假設的落差。
6. **指標基數**：windows_exporter 默認 collector 较多，基數控制需取捨【推定】。

## 6. 預期實作步驟（每步 ≤4h）

1. （3h）查 windows_exporter 官方文件：K8s/container 部署形態、埠、可用 collector，結論回填。
2. （4h）DaemonSet manifests 草案＋kustomize 渲染驗證。
3. （4h）Grafana Alloy Windows 日誌收集設計：路徑變數、Loki push 配置（docs 層）。
4. （4h）Prometheus windows scrape 規則 patch 草案。
5. （3h）叢集阻塞解除后實測：Grafana 可見 Windows 節點指標＋Loki 可查容器日誌。

## 7. 驗收方式

1. Prometheus target 清單出現 Windows 節點 windows_exporter（up）。
2. Grafana dashboard 可見 Windows 節點 CPU／記憶體／disk 指標（匯入官方 windows dashboard 或自建【推定】）。
3. Loki 可查詢到 Windows 容器日誌（label 含節點／namespace／pod）。
4. 所有不確定項（日誌路徑、exporter 部署形態）以實測結果回填本檔，【未實測】標記消除或轉記為已知限制。
