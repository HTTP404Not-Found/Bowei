# 工作包 D：Kata Containers 全套

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

- 日期：2026-12-16
- 對應：`docs/WORK-BREAKDOWN-REMAIN.md`〈D〉節——任務 1.12（4h）、1.13（3h）、1.13a（3h）、1.13b（4h）、1.13c（2h）、1.13d（3h）、1.14（4h）、1.15（3h），共 8 項 26h
- 範圍：`hwyuan-gitops/platform/kata-deploy/`（新目錄）＋本文件；未刪任何資源

## 任務狀態總表

| 任務 | 狀態 | 摘要 |
|---|---|---|
| 1.12 kata-deploy | ⚠️ repo 端完成、集群 apply 受阻 | 官方 4.4.0 chart 已渲染入 `platform/kata-deploy/`（kustomize build 通過，7 資源）；集群 API 於執行期間由可用轉為不可達（控制面公網 44.247.27.229:6443 timeout），且 2/4 節點 DiskPressure=True，未能 apply |
| 1.13 privileged 驗證 | ⛔ 未開始（阻塞） | 需集群已装 Kata＋可建 privileged pod；等 1.12 apply |
| 1.13a 卷語意 | ⛔ 未開始（阻塞） | 同上；另需 EBS CSI（1.3 未做）或 hostPath 替代實測 |
| 1.13b 客體核心 | ⛔ 未開始（阻塞） | 需集群實測 `uname -a`／客體 kernel 版本；等 1.12 |
| 1.13c annotation 鎖定 | 🔶 部分（VAP 已在集群） | `tenant-kata-annotations-and-svc` VAP（2 validations）已 apply 並經實機拒絕測試（見 `hwyuan-gitops/docs/WORKPKG-F.md`、`VAP-FIX.md`）；剩余：Kata 4.x annotation 前綴（`io.katacontainers.*` vs runtime-rs 新前綴）需随 1.12 落地後複核 |
| 1.13d overhead 校準 | 🔶 部分（起點已有） | 官方 chart 内建 overhead：qemu-runtime-rs 320Mi/250m（RC `kata` 已含 `overhead.podFixed`）；真实校準（實測 sandbox 開銷後回填/覆寫）需集群 |
| 1.14 效能基準 | ⛔ 未開始（阻塞） | 需集群；注意 t3.large 無 KVM 硬件虛擬化，QEMU 走 TCG 軟模擬——數據僅供參考（WORK-BREAKDOWN 已標記） |
| 1.15 Kata＋EBS＋Calico | ⛔ 未開始（阻塞） | 依賴 0.25 Calico 決策（現況 canal，非 Calico）＋1.3 EBS CSI（未做）；先記偏差 |

## ① 1.12 交付內容（repo 端，已完成）

新目錄 `hwyuan-gitops/platform/kata-deploy/`：

| 檔案 | 內容 |
|---|---|
| `manifests/kata-deploy.yaml` | 官方 kata-deploy **4.4.0** 渲染版（`helm template`，剔除 helm hook 資源）：SA、ConfigMap、ClusterRole/Binding、DaemonSet、RuntimeClass `kata-qemu-runtime-rs`、RuntimeClass `kata` |
| `values.yaml` | 渲染參數記錄（rke2、daemonset 模式、只啟用 qemu-runtime-rs shim、createDefault RC 名 `kata`、NFD 停用） |
| `kustomization.yaml` | ApplicationSet（任務 1.2）會自動將其成為一個 platform Application |
| `README.md` | 來源、重渲染指令、解除安裝程序、節點標記、DiskPressure 風險、關联任務 |

**來源査証**：舊 `kata-containers/kata-deploy` 独立 repo 已不存在（GitHub 404）；4.x 起 kata-deploy 随主 repo release 發布為 Helm chart（`kata-deploy-4.4.0.tgz`，2026-11-17）。本次即由此官方 artifact 渲染，非手寫 manifest。

**驗証**：`kubectl kustomize platform/kata-deploy/` build 成功（7 資源）；`platform/runtimeclasses/` 亦仍 build 成功（未改動）。

## ② 集群現況（2026-12-16 檢查結果）

- 4 節點 Ready（RKE2 v1.37.3+rke2r1，containerd 2.3.7）；執行初期可連，後段控制面公網 endpoint timeout（`ip-172-31-8-178` 為唯一控制節點，CPU 53%、DiskPressure=True——可能過載或網絡問題）。
- **DiskPressure**：`ip-172-31-38-199`、`ip-172-31-8-178` 兩節點 True。apply kata-deploy 前應先清 disk（Kata artifacts 装至 `/opt/kata`，每節點數百 MB～1GB+）。
- **RuntimeClass `kata` 集群尚不存在**（現況只有 crun、nvidia、nvidia-experimental）——②的檢查結果為「未存在」，需随 1.12 apply 一併建立。
- 4 節點皆無 `node-restriction.kubernetes.io/pool` 與 `katacontainers.io/kata-runtime` 標籤——shared 池打标（README 有指令）為 apply 前置。

## ③ 重要發現：handler 命名衝突（需回填）

1. **4.x handler 不是 `kata`**：chart 渲染的 default RC `kata` 的 handler 為 **`kata-qemu-runtime-rs`**（3.x 時代才是 `kata`）。既有 `platform/runtimeclasses/kata.yaml`（任務 2.17）写 `handler: kata` 並仮設「官方預設 handler 即 kata」——**与 4.4.0 实际不符**。
2. **重复定義**：两個目錄都定義名爲 `kata` 的 RuntimeClass，GitOps 同步會互打。建議：以 `platform/kata-deploy/` 渲染版為準，删除/改寫 `platform/runtimeclasses/kata.yaml` 並更新 `docs/kata-runtimeclass.md`（属任務 2.17/E 包范围，本包未改）。
3. **VAP/Kyverno 接口不受影響**：政策端錨定的是 RC **名稱** `kata`（非 handler），名称不变，接口一致。

## ④ 下一步（集群恢復後）

1. 清 `ip-172-31-38-199`／控制節點 disk（連動 C 包「控制節點 DiskPressure 87% 未清」）。
2. 打标一個健康工作節點為 shared 池（`pool=shared`＋taint），`kubectl apply -k platform/kata-deploy/`，驗 `ds/kata-deploy` rollout、節點 `katacontainers.io/kata-runtime=true`、`runtimeclass kata` handler。
3. 依序實測 1.13（privileged pod）→1.13a（卷）→1.13b（`uname -a` 客體核心）→1.13d（overhead 實測校準）→1.14（基準，標記 TCG 軟模擬限制）。
4. 1.15 待 0.25 Calico 決策＋1.3 EBS CSI；先記「現況 canal＋無 EBS CSI」偏差。
5. 回填 `platform/runtimeclasses/kata.yaml` handler 问题（③）。

## 産物清單

- 新增：`hwyuan-gitops/platform/kata-deploy/{manifests/kata-deploy.yaml, values.yaml, kustomization.yaml, README.md}`
- 新增：本檔 `docs/WORKPKG-D.md`（hwyuan repo）
- 未改動：`platform/runtimeclasses/`、任何集群資源（未 apply、未删）