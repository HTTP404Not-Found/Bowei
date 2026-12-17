# 評估：Windows 映像匯入（任務 2.13）

> 版本：v0.1（2026-12-16）｜工作包 W｜依據：`plan/docs/tasks.md` 第 328–329 行 DoD（`[待實測]`）。
> 本檔補充 `docs/windows/README.md` §2（v0.1 設計），提供元件版本、來源與驗收細節；未呼叫任何 aws CLI／kubectl。

## 1. 目的

用既有 image-importer（Phase 1，含 image-inspector）把 MCR 的 Windows Server 2022 映像（servercore、nanoserver）匯入平台 registry `mirror-public/`，並正確處理 Windows 映像特有的 foreign layer 與 manifest 結構，使 Windows Pod 可由平台 mirror 拉取映像（對接 2.16、2.19、2.21）。

## 2. 對應 DoD 逐條

DoD 原文：「image-importer 可把 MCR 的 Windows Server 2022 映像（servercore、nanoserver）匯入 `mirror-public/`；處理 Windows 映像的層與 manifest 特性」。

| DoD 項目 | 設計回應 |
|---|---|
| 匯入 servercore | 來源 `mcr.microsoft.com/windows/servercore:ltsc2022`【不確定：確切 repository path 與 tag 需以 MCR 實查為準；README §2 亦標未實測】 |
| 匯入 nanoserver | 來源 `mcr.microsoft.com/windows/nanoserver:ltsc2022`【不確定：同上】 |
| 處理層與 manifest 特性 | Windows 映像含 foreign layer（`application/vnd.docker.image.rootfs.foreign.diff.tar.gzip`）：layer 本體不在 registry，指向 Microsoft 下載端（Windows container base layers，經 `https://mcr.microsoft.com/v2/windows/...` 或 blobs 下載【不確定：URL 形式需實查】）。image-importer 需識別 foreign layer 並「保留引用＋同步匯入對應 base layer」，或「下載後重新封裝為普通 layer」。README §2 傾向保留引用方案【推定】；本檔建議：**重新封裝（repackage）**為主、保留引用為備選——理由：租戶端拉取時不需依賴 Microsoft 端點，mirror 完整自主；代價是儲存膨脹（base layer ~1–2 GiB/映像【推定】） |

## 3. 開源元件選型

| 元件 | 版本 | 來源 | 用途 |
|---|---|---|---|
| crane（go-containerregistry CLI） | v0.19+【不確定：最新版】 | https://github.com/google/go-containerregistry / https://googlecontainertools.github.io/gcr.io/crane/ | 匯入主力：`crane pull`/`crane push`/`crane cp`；對 manifest list 與 foreign layer 的處理解鎖【未實測：crane 遇 foreign layer 的行為需實測】 |
| image-inspector（既有，Phase 1） | 既有 | `hwyuan-operators/` | 解析 manifest、記錄 layer 來源 |
| oras（可選） | v1.x | https://oras.land / https://github.com/oras-project/oras | OCI artifact 匯入替代路徑【推定】 |
| containerd（Windows 節點端） | 随 RKE2 Windows 版本 | https://containerd.io | 驗證彙入後映像可被 Windows containerd 拉取與執行（對接 2.14/2.21） |

**選型結論**：以 crane 為匯入工具核心（既有 image-importer 若已基於 go-containerregistry，直接擴展 foreign layer 處理分支）；foreign layer 的 repackage 需自寫邏輯（下載 base layer blob → 重新 push 為普通 gzip layer → 改 manifest mediaType）【未實測：此轉換的 digest 變化與 containerd 兼容性】。

## 4. 部署方式

- **K8s manifests**（GitOps）：image-importer Job/CronJob 既有骨架；新增 Windows 映像清單 ConfigMap（`mirror-public/windows/servercore:ltsc2022` 等 5 個，對接 2.21 測試矩陣）。
- **執行環境**：匯入 Job 排在哪？Kata 節點（Linux）即可執行 crane（crane 為 Linux 二進位，處理 Windows 映像不需 Windows 節點）【推定：crane 平台無關】。
- **registry 端**：`mirror-public/` 為既有平台 registry（namespace 慣例 `mirror-public/windows/...`【推定】）；匯入後更新映像大小至 2.22 方案表（README §10 已列此依賴）。
- **不改 repo 程式碼**：本文件僅設計。

## 5. 風險與限制

1. **MCR 路徑與 foreign layer 細節不確定**：所有 URL、tag、mediaType 需以 `crane manifest` 實查回填；本檔一律標【不確定】。
2. **憑證撤銷阻塞**：Lab ECR push 已冻結（explicit deny），匯入驗證無法在 Lab 執行【未實測】。
3. **foreign layer 轉換正確性**：repackage 後映像需在 Windows containerd 上實際執行驗證（對接 2.21）；錯誤轉換可能產生不可運行映像而僅在拉取時才發現【未實測】。
4. **儲存與頻寬**：Windows base layer 大（GiB 級），Learner Lab 頻寬與儲存配額【不確定】。
5. **授權**：Windows Server 映像拉取與執行受 Microsoft 授權條款約束（container 授權模型【不確定：需法遵確認】）；README §0 已列授權費待確認。

## 6. 預期實作步驟（每步 ≤4h）

1. （3h）`crane manifest` 實查 MCR 三個映像（servercore、nanoserver、iis）的 manifest 結構，回填 foreign layer 清單到本檔。
2. （4h）image-importer 擴展：foreign layer 識別＋repackage 邏輯設計與單元測試（fake blob）。
3. （4h）Lab 叢集恢復後：實際匯入 servercore＋nanoserver，記錄時間與大小。
4. （3h）IIS 映像（2.21 矩陣用）匯入。
5. （3h）映像大小回填 2.22 方案表＋驗收記錄。

## 7. 驗收方式

1. `mirror-public/windows/servercore:ltsc2022`、`mirror-public/windows/nanoserver:ltsc2022` 存在且 `crane manifest inspect` 可解析全部 layer digest。
2. 匯入後映像無 foreign mediaType 殘留（repackage 方案）或 foreign 引用完整且 base layer 已同步存在（保留引用方案）。
3. Windows 節點（2.14 完成後）可 `crane pull` 或 containerd 實際拉取並 run `servercore:ltsc2022`（`cmd /c echo ok` 成功【推定：測試指令】）。
4. 匯入時間與映像大小記錄回填本檔。
