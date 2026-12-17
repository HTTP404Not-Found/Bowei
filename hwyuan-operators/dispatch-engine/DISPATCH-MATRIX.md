# 派送矩陣（任務 1.37）

本文件把 architecture.md「圖 2：映像取得與派送決策」編碼為資料驅動的
派送矩陣（`matrix.py` 的 `MATRIX_ROWS`），並補上方案（plan）CPU／記憶體
配額規則。測試 `test_matrix.py` 逐列驗證矩陣與 `engine.decide()` 一致。

## 節點池

| 池代號 | 說明 |
| --- | --- |
| `shared` | 共享節點池（Kata microVM），一般租戶 workload |
| `dedicated-x86` | 專屬 x86 節點（host 層級需求、超大映像） |
| `dedicated-gpu` | 專屬 GPU 節點 |
| `dedicated-arm64` | 專屬 Graviton（arm64）節點 |
| `dedicated-windows-2022` | 專屬 Windows Server 2022 節點（Phase 2） |
| `reject` | 拒絕部署 |

## 派送矩陣

狀態：`ok`／`coming_soon`（Phase 2 前 Windows 2022 顯示「即將支援」）／`rejected`。

| # | 條件 | 節點池 | 狀態 |
| --- | --- | --- | --- |
| R1 | Docker Schema 1 映像 | reject | rejected |
| R2 | Windows Server 2022（10.0.20348.*，Phase 2 前） | dedicated-windows-2022 | coming_soon |
| R3 | Windows Server 2022（Phase 2 後） | dedicated-windows-2022 | ok |
| R4 | 其他 Windows 版本 | reject | rejected |
| R5 | Windows + `--privileged` | reject | rejected |
| R6 | amd64/386 + GPU（`--gpus`） | dedicated-gpu | ok |
| R7 | amd64/386 + host 層級需求（hostNetwork／hostPID／hostIPC／hostPath／宿主裝置／核心模組） | dedicated-x86 | ok |
| R8 | amd64/386 + 映像壓縮後超過方案上限 | dedicated-x86 | ok |
| R9 | amd64/386 一般映像（無 GPU／host 需求） | shared | ok |
| R10 | 只有 arm64 | dedicated-arm64 | ok |
| R11 | 只有 arm/v7（arm 系列） | dedicated-arm64 | ok |
| R12 | ppc64le／s390x 等其他架構 | reject | rejected |
| R13 | 無可用 linux 平台條目 | reject | rejected |

備註（shared 池，介面定義 4）：

- `--privileged`：於共享池 Kata VM 內生效，不影響宿主。
- `docker.sock`：於共享池建立 Pod 內私有 dind sidecar（不開 TCP 埠）。
- ARM 專屬節點目前不提供 GPU【不確定：待 Graviton GPU 政策定案】。

## CPU／記憶體配額規則

共享池每个 namespace 有 ResourceQuota；單容器 requests 超過方案配額即
不能部署在共享池（需升級方案或改專屬節點）。以下數值為【推定】範例值
（architecture.md 僅定義「受方案上限」，未給具體數字），實際以
portal-api／方案定義為準：

| 方案 | CPU 上限（millicores） | 記憶體上限（MiB） | 壓縮映像上限 | 最大副本 |
| --- | --- | --- | --- | --- |
| starter | 500 | 512 | 5 GiB | 1 |
| standard | 2000 | 2048 | 10 GiB | 3 |
| pro | 8000 | 8192 | 20 GiB | 10 |

規則：

1. `check_resources(plan, cpu_millicores, memory_mib)`：任一項超過配額
   → 回傳違規說明（部署精靈據此擋下或建議升級）。
2. `image_over_plan_limit(plan, compressed_bytes)`：超過方案映像上限 →
   對應矩陣 R8（只能用專屬節點）。
3. 未知方案 → `KeyError`（fail-fast，不默認放行）。

## 重跑

```bash
cd hwyuan-operators/dispatch-engine && python3 -m pytest -q
```