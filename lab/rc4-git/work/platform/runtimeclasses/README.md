# platform/runtimeclasses

任務 2.17：手寫 RuntimeClass 目錄（docs/windows/README.md §6）。

## 現況（WORKPKG-BE 修補，2026-12-16）

| 檔案 | 狀態 |
|---|---|
| `windows-2022.yaml` | 保留。Windows RC，handler `windows`【不確定】需與節點 containerd 設定核對（README §11）。 |
| `kata.yaml` | **已刪除**。 |

## 為什麼刪除 kata.yaml

- 集群實際使用的 RC `kata` 由 `platform/kata-deploy/`（kata-deploy chart 4.4.0 渲染）創建：
  handler 為 **`kata-qemu-runtime-rs`**，含 `overhead.podFixed: 320Mi/250m`，
  並已實測套用（WORKPKG-AV：RC `kata`＋`kata-qemu-runtime-rs` 均建立、4 節點就緒）。
- 本目錄舊 `kata.yaml` 是 kata 3.x 假設（handler `kata`、無 overhead）。kata 4.x 的
  containerd handler 名為 `kata-qemu-runtime-rs`，handler `kata` 不存在——套用會讓
  `runtimeClassName: kata` 的 pod 啟動失敗。
- `bootstrap/applicationset-platform.yaml` 會把 `platform/*` 每個子目錄各建一個
  Argo Application；若兩個 Application 管理同名 RC `kata`，sync 時會互打
  （WORKPKG-AV ① 已標記此風險）。刪除後 RC `kata` 單一來源為 kata-deploy。
- 名稱錨點不變：Kyverno `shared-pool-mutate` 注入 `runtimeClassName: kata`、
  VAP `tenant-runtimeclass-and-nodes` 均以 RC **名稱** `kata` 為準，與 handler 命名無關。

## 若日後要改回手寫 kata RC

需同時滿足：handler 改為節點實際註冊名（`kata-qemu-runtime-rs`）、補 overhead、
並從 `platform/kata-deploy/` 渲染中移除同名 RC（或為 kata-deploy 設
`runtimeClasses` 相關 values），避免雙 Application 衝突。屬上游決策，本目錄不動。