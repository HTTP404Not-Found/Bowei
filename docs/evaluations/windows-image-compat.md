# 評估：Windows 映像相容性測試（任務 2.21）

> 版本：v0.1（2026-12-16）｜工作包 W｜依據：`plan/docs/tasks.md` 第 344–345 行 DoD。
> 本檔補充 `docs/windows/README.md` §10 的測試矩陣執行细節；未呼叫任何 aws CLI／kubectl。

## 1. 目的

以 5 個代表映像驗證平台對 Windows Server 2022 工作負載的完整支援鏈（映像匯入→拉取→排程→執行→健康檢查），並确認「非 2022 映像一律拒绝」的准入規則生效，為 2.22 方案表提供映像大小數據。

## 2. 對應 DoD 逐條

DoD 原文：「至少 5 個代表映像（servercore ltsc2022、nanoserver ltsc2022、IIS、ASP.NET on .NET Framework、PowerShell）部署並通過健康檢查；非 2022 映像被正確拒絕」。

| DoD 項目 | 設計回應 |
|---|---|
| 5 個代表映像部署＋健康檢查 | 測試矩陣（全部依赖 2.13 匯入、2.14 節點、2.16 拉取、2.17 RuntimeClass／准入、2.19 generic-app Windows 模式）：① servercore ltsc2022（容器啟動＋執行命令）；② nanoserver ltsc2022（最小映像、無 shell 工具限制）；③ IIS（HTTP 80 健康檢查、入口網站可達）；④ ASP.NET on .NET Framework（IIS 承載、HTTP 健康檢查）；⑤ PowerShell（腳本執行输出）。映像來源：MCR（经 2.13 匯入 mirror-public）【不確定：IIS 映像路徑 `mcr.microsoft.com/windows/servercore/iis` 或自建，需實查】 |
| 非 2022 映像被正确拒绝 | 拒绝案例：`ltsc2019`、`ltsc2025`【不確定：ltsc2025 是否存在】、自建非 2022 映像 → 由准入層拒绝：① Kyverno `windows-validate`（既有 `policies/kyverno/windows-validate.yaml`，拒 HostProcess／特權／Linux 誤用）；② generic-app 層：`os.version` 非 10.0.20348.* 時渲染 fail（2.19 已有防呆【未實測：拒绝的是版本還是僅 OS】）；錯誤訊息指明「僅支援 10.0.20348.*」 |

## 3. 開源元件選型

| 元件 | 版本 | 來源 | 用途 |
|---|---|---|---|
| Kyverno | 既有（Phase 1） | `hwyuan-gitops/policies/kyverno/` | 拒绝規則（windows-validate 已部署【WORKPKG-R 記錄】） |
| generic-app chart | 既有（2.19 部分完成） | `hwyuan-charts/charts/generic-app/` | `os.version` 防呆 |
| 測試映像 | MCR ltsc2022 系列 | https://mcr.microsoft.com/ | 5 映像來源 |
| Phase 3 測試管线 | 規划中（3.4 Windows 分支） | README §10 | 測試自動化接入點 |

## 4. 部署方式

- **測試 manifests**：`hwyuan-gitops/` 下新增 `tests/windows-compat/`（5 個 Deployment＋Service＋Pod 檢查 Job），以 kustomize 渲染驗證；叢集端執行留待阻塞解除。
- **拒绝測試**：以 `kubectl apply --dry-run=server` 或 CI 的 kyverno CLI（既有 `KYVERNO-CLI-TESTS.md` 模式）驗證非 2022 映像被拒，**不需真實叢集**即可部分驗收【推定：kyverno CLI 可离线跑 policy 測試】。
- **不改 repo 程式碼**：本文件僅設計。

## 5. 風險與限制

1. **依赖链長**：2.13→2.14→2.15→2.16→2.17→2.19 全部未開始／未實測，2.21 實際上被全链阻塞；本文件只能完成「測試計划＋离线拒绝測試」。
2. **憑證撤銷**：explicit deny 期間無叢集驗證、無 ECR 操作。
3. **MCR 映像路徑不確定**【不確定】：IIS、ASP.NET 樣例映像的确切來源需實查（可能需自建 Dockerfile 以 servercore 為基础）。
4. **nanoserver 限制**：無 shell／無 .NET 運行時，健康檢查只能靠外部探測（HTTP）或 hostProcess【推定：nanoserver 容器内無法跑探測工具，驗收方式需調整】。
5. **xlarge explicit deny**：5 映像並測需 Windows 節點容量；large 级單節點可能需串行測試【推定】。
6. **授權合規**：IIS／ASP.NET 測試映像的使用受 Microsoft 授權条款约束【不確定】。

## 6. 預期實作步驟（每步 ≤4h）

1. （4h）測試 manifests 5 案例＋拒绝案例撰寫（kustomize 渲染驗證，离线可做）。
2. （3h）kyverno CLI 拒绝測試擴展：非 2022 os.version 案例加入 `tests/windows-validate/`（文件層設計）。
3. （4h）MCR 映像路徑實查＋自建映像 Dockerfile（IIS、ASP.NET 樣例，若 MCR 無現成）。
4. （4h）叢集阻塞解除后：5 映像串行部署＋健康檢查實測。
5. （3h）映像大小回填 2.22 方案表＋驗收記錄回填本檔。

## 7. 驗收方式

1. 离线部分：5 測試 manifests 渲染通过；kyverno CLI 拒绝測試通过（ltsc2019／非 2022 os.version 被拒，錯誤訊息含版本号）。
2. 叢集部分（阻塞解除后）：5 映像各自 Pod Running＋健康檢查通过（IIS／ASP.NET 经入口網站 HTTP 200；PowerShell 脚本報表输出；nanoserver 以外部探測替代【推定】）。
3. 拒绝部分：非 2022 映像经 generic-app 提交 → 渲染／准入 fail，無資源残留。
4. 映像大小數據回填 2.22（5 個數值）。
5. 本檔「實測結果」節回填，【未實測】標記消除或轉記已知限制。
