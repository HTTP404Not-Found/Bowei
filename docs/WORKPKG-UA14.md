# WORKPKG-UA14 — docs/evaluations 四項回填（任務 2.8／2.9／2.10／2.11）

> 日期：2026-12-17｜範圍：只動 `docs/evaluations/**`＋本檔｜KUBECONFIG：`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
> 規則遵守：不刪不搬檔（測試产物即測即清、既有 CB 檔案保留）；不改 STATUS-MATRIX.md；失敗 3 次標「待處理」（sysbox 失敗 2 次即停手並定位根因）；繁體中文。

## 一、做了什麼

### 2.8 Sysbox（`docs/evaluations/sysbox.md` §9 新增）
- live 集群對 `RuntimeClass/sysbox` 做 2 次煙霧重測（`efs-cb-test` ns、alpine:3.20）：**2/2 失敗**，錯誤一致——`FailedCreatePodSandBox`：`write sysctl key net.ipv4.ip_unprivileged_port_start: permission denied`。
- SSM 實查節點 `ip-172-31-6-23`（m8i.large）：sysbox CE 0.7.2 已裝、`sysbox-mgr`/`sysbox-fs` active、`sysbox-runc` 存在 → 非服務層故障；Kyverno 與 Pod spec 皆無 sysctls 注入 → 已排除准入干擾。
- 根因線索【推定】：live containerd drop-in `10-sysbox.toml`（mtime 12-16 17:13）現值 `enable_unprivileged_ports=true`；LD 測通時為 `false`（sysbox.md §8 記載）；`WORKPKG-RH1.md` 記錄 RH1 為修 whoami CrashLoop 改回 true，`WORKPKG-RB-RECOVERY.md` L93 預言会影响 sysbox。時間線吻合；未做受控 A/B（改節點配置超出本工作包範圍）→ 已標「待處理」。
- 判定：「Kata＋dind 為 default」結論被強化。

### 2.9 Spot 共享池（`docs/evaluations/spot-shared-pool.md` §11 新增）
- 複驗：Spot `run-instances --dry-run` → `UnauthorizedOperation`（`Pvoclabs2` explicit deny，與 RC3 一致）；隨需控制組 → `DryRunOperation`（通過）；ASG 盤點 → 0 個。
- 新發現：live CA（v1.37.0）expander 為 **`least-waste`**，非 DoD 要求的 priority → priority expander 从未 apply。
- 判定：DoD 兩項（priority expander 優先 Spot／中斷遷移）均未達／無法測；維持「部分」。

### 2.10 EFS 跨 AZ（`docs/evaluations/efs.md` §9 新增）
- 實測补齐 DoD 核心「Kata 內可用性與效能」：自建 `RuntimeClass/kata-ua14-test`（handler `kata-qemu-runtime-rs`＋nodeSelector 钉 m8i.large；共用 kata RC 會排到無 KVM 之 t3.large 導致 QMP 啟動失敗）→ Pod Running、EFS 以 **virtiofs** 挂载、读写與跨節點檔讀取全通。
- 效能（Kata vs runc 對照）：順序寫 123.6 vs 121.7 MB/s（相當）；順序讀 1.5 GB/s vs 8.0 GB/s（runc 為 page-cache）；4K seek 寫 41.3 MB/s；20×4K fsync 1150 vs 1679 ms；100×建檔+sync 3218 vs 2296 ms（host 端計時，含 exec 開銷，已標註限制）。
- **跨 runtime RWX 共享實測成功**：Kata Pod 写档 → runc Pod 直接讀到。
- 清理：2 測試 Pod、自建 RC、EFS 測試檔全删；既有 CB 档案保留。

### 2.11 Argo CD 2,000 App（`docs/evaluations/argocd-performance.md` §10 新增）
- ApplicationSet `ua14-stress-2000`（list generator 2000 elements，與 KX 500 App 方法學一致）：**2000/2000 生成於 ~110s**。
- controller working set 峰值 **1312Mi** ＜ 4GiB 門檻 ✅（遠低於 KX 外推 ~3.3GiB）；無 OOM／重啟。
- reconcile（busy 窗口 2065 次）：平均 0.381s，**P50≤0.5s、P95≤1.0s、P99≤2.0s**；穩態 237 次平均 0.274s。
- 級聯刪除 2000 App **<45s**；清理後集群回到 31 個平台 App。
- 刻意偏離（與 KX 同）：不设 automated sync（避免灌爆 Lab 集群）→「全量 sync＜30min」門檻未測，已白紙黑字記載；ServiceMonitor 仍未接入（port-forward 失敗，改集群內 probe pod wget）。

## 二、改了哪些檔
| 檔案 | 動作 |
|---|---|
| `docs/evaluations/sysbox.md` | 新增 §9（UA14 煙霧重測失敗＋根因） |
| `docs/evaluations/spot-shared-pool.md` | 新增 §11（Spot 複驗＋CA expander 現況） |
| `docs/evaluations/efs.md` | 新增 §9（Kata 內可用性／效能／跨 runtime RWX） |
| `docs/evaluations/argocd-performance.md` | 新增 §10（2000 App 壓測回填） |
| `docs/WORKPKG-UA14.md` | 本檔（新增） |

未動：STATUS-MATRIX.md、其他 evaluations、任何 repo 程式碼。四檔均為**追加章節**，原文零修改。

## 三、驗證
- ✅ 四檔 patch 成功（diff 已核）；STATUS-MATRIX.md 未動。
- ✅ 集群清理驗證：`efs-cb-test` 無 UA14 殘留 Pod、無 `ua14` runtimeclass、ApplicationSet/Apps 歸零、PV/PVC 正常、EFS 僅留既有 CB 档案。
- ✅ 所有數字来自實測輸出（terminal/metrics 檔案），無推定數字未標記；推定項均標【推定】。
- ⚠️ 待處理（1 項）：sysbox 於 `enable_unprivileged_ports=false` 下之 live 重測（需改節點配置，超出範圍）。
