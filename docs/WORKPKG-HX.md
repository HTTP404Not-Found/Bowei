# WORKPKG-HX — 1.37 派送引擎接叢集：dispatch-engine → Kubernetes 真派送實測＋Argo 差距分析

> 產生：2026-12-16｜範圍：`hwyuan-operators/dispatch-engine/`（新增 `cluster_bridge.py`、`test_cluster_bridge.py`）＋本檔。
> 規則遵守：未刪除或搬移任何既有檔案（只新增）；未寫入任何金鑰（kubeconfig 路徑經 `KUBECONFIG` 環境變數，內容由既有的 `~/hwyuan/lab/kubeconfig.yaml` 提供）。
> 集群：RKE2 v1.37.3+rke2r1、5 節點（含 `ip-172-31-6-23`／m8i.large，具嵌套虛擬化 `/dev/kvm`）、kata-deploy 4.4.0、ArgoCD 已安裝。

## 一、結論

1. **真派送成功（shared 池／Kata microVM）**：新增 `cluster_bridge.py` 把 `engine.decide()` 的 Decision 轉成 Pod manifest，經 `kubectl apply` 真建 pod `dispatch-shared-01`（namespace `dispatch-hx`，image `busybox:1.36`，`runtimeClassName: kata`）→ **12 秒內 Running** 於 KVM 節點 `ip-172-31-6-23`；`kubectl exec ... uname -a` 顯示 VM 內核 `6.18.62`（宿主為 `7.0.0-1021-aws`），**證實工作負載確實跑在 Kata VM 內**，非宿主容器。日誌輸出 `dispatched-by-engine`。
2. **差距途徑如實記錄**：
   - `dedicated-x86`／`dedicated-gpu`／`dedicated-arm64`／`dedicated-windows-2022`：集群**尚無對應節點池**（無 `node-restriction.kubernetes.io/pool=<池>` 標籤節點）→ bridge 拋 `PoolGapError`，不誤建 pod。實測 dispatch 2（hostPath → dedicated-x86）正確回傳差距訊息。
   - `reject`（ppc64le）與 `coming_soon`（Windows 2022 Phase 2 前）：bridge 回傳 `manifest=None`，**不建任何集群資源**。實測 dispatch 3 正確拒絕。
3. **Argo 途徑：未走通，差距明確**（見 §三）。ArgoCD server/repo-server Running，但 `argocd-cm` 無 repositories、無 repository secret、無任何 Application；`hwyuan-operators/` 與 `hwyuan-gitops/` 都**不是 git repo**（無 `.git`、無 remote），Argo 無源可指。真派送改走 `kubectl` 路徑完成（任務允許「pod 或 Argo Application」二者其一）。
4. **測試**：`dispatch-engine/` 由 52 → **60 passed**（新增 `test_cluster_bridge.py` 8 個：manifest 形状、reject/coming_soon 不派送、dedicated gap、reasons/notes annotation、requests、command）。原 52 測試未動、全過。
5. **節點池標記現況**（本包實測，供后续包參考）：`pool=shared` 標籤存在於 `ip-172-31-0-41`、`ip-172-31-6-23`（两節點）；其余 3 節點無 pool 標籤。`ip-172-31-6-23` 为唯一 KVM 節點（WORKPKG-FR：m8i.large＋NestedVirtualization=enabled），bridge 的 shared 池 nodeSelector 已 pins 此節點（否则 Kata pod 會排到無 `/dev/kvm` 的 t3.large 而失败，WORKPKG-AV 1.13 教訓）。

## 二、證據

### 2.1 真派送 1：shared／Kata（成功，Running）

指令（`KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml`）：

```python
from cluster_bridge import dispatch
r = dispatch(
    {"os": "linux", "architectures": ["linux/amd64"], "schema_version": 2,
     "compressed_size": 5_000_000},
    None, image="busybox:1.36",
    namespace="dispatch-hx", name="dispatch-shared-01",
    command=["sh", "-c", "echo dispatched-by-engine && sleep 300"],
    apply=True, wait_timeout_s=150)
```

結果（實測輸出摘要）：

```
decision: pool=shared status=ok
  reasons: ["可用架構含 amd64/386 且無 GPU、無 host 層級需求 → 共享節點池（Kata microVM）"]
apply_result: "pod/dispatch-shared-01 created"
observed: phase=Running node=ip-172-31-6-23（apply 後約 12s）
kubectl logs: "dispatched-by-engine"
kubectl exec uname -a: Linux dispatch-shared-01 6.18.62 ... x86_64  ← Kata VM 內核（宿主 7.0.0-1021-aws）
```

manifest 要點：`runtimeClassName: kata`、`nodeSelector: {pool: shared, hostname: ip-172-31-6-23}`、labels `hwyuan.uk/dispatch-pool=shared`、annotations 記錄 engine 的 reasons/notes（JSON）。

### 2.2 真派送 2：dedicated-x86（差距，正確不建 pod）

輸入 `{"host_level": True, "dedicated_reasons": ["hostPath 掛載"]}` → decision `pool=dedicated-x86 status=ok`，bridge 回傳：

```
gap: "決策派送池 'dedicated-x86' 在目標集群尚無對應節點池
      （node-restriction.kubernetes.io/pool=dedicated-x86 無節點）；差距記錄見 WORKPKG-HX.md"
```

集群查無 `dispatch-x86-01` pod（未 apply）。

### 2.3 真派送 3：reject（正確拒絕）

ppc64le 映像 → `pool=reject status=rejected`，`manifest=None`、未呼叫 kubectl。

### 2.4 測試

```
$ cd hwyuan-operators/dispatch-engine && python3 -m pytest -q
60 passed in 0.07s        # 原 52（test_engine 30＋test_matrix 22）＋ test_cluster_bridge 8
```

### 2.5 清理

測試資源已清除：`dispatch-shared-01`、`kata-smoke-hx`（default ns 之前置 smoke）、namespace `dispatch-hx` 皆 deleted（集群無殘留）。

## 三、未解決事項（差距）

| # | 差距 | 影響 | 建議后续 |
|---|---|---|---|
| G1 | **ArgoCD 無源**：無 repositories／secret／Application；`hwyuan-operators`、`hwyuan-gitops` 均非 git repo | 無法走 Argo Application 派送；本包以 kubectl 途徑完成真派送 | 先把 repo 接入 git（Gitea `code.hwyuan.uk`？）並註冊 repository secret，再建 Application 指向 dispatch manifest 目錄 |
| G2 | **dedicated-* 池無節點**：x86 專屬／GPU／arm64(Graviton)／windows-2022 四池在 Lab 集群皆無節點 | 這四類 decision 只能到 gap 記錄，無法真派送 | 依方案建節點池（或先用 taint+label 模擬 dedicated-x86）；Graviton 需另開 arm 節點 |
| G3 | **shared 池 KVM 節點單一**：只有 `ip-172-31-6-23`（m8i.large）有 `/dev/kvm`；bridge pins 此節點 | 共享池實際容量＝1 節點（2 vCPU）；該節點滿載時派送會 Pending（本包前期即遇 `Insufficient cpu`，hl-bench 清空後才成功） | 增加具嵌套虛擬化的 worker（m8i/m7i 系列＋NestedVirtualization=enabled），或移除 hostname pin 改由 nodeAffinity 偏好 |
| G4 | **無 ResourceQuota 綁定到共享池派送**：`matrix.check_resources` 的配額檢查未接入 bridge | 超配額 workload 仍可能被 apply（集群現僅 `t-fb-test` 有 tenant-quota） | dispatch 前呼叫 `check_resources`，超標即改派或拒絕；派送 namespace 應帶方案 tier 標籤＋配額 |
| G5 | **Windows 2022 池**：Phase 2 前 `coming_soon` 不派送（設計如此）；集群亦無 Windows 節點 | 無 | Phase 2 再實測 |
| G6 | `hwyuan-worker-kvm`（`ip-172-31-6-23`）是否長期保留待 owner 確認（WORKPKG-GG §遺留） | 若該節點被移除，shared 池派送全阻 | 與 G3 一併處理 |

## 四、新增檔案清單

| 檔案 | 说明 |
|---|---|
| `hwyuan-operators/dispatch-engine/cluster_bridge.py` | Decision→Pod manifest 轉換、`PoolGapError`、kubectl apply/wait、`dispatch()` 一輪入口 |
| `hwyuan-operators/dispatch-engine/test_cluster_bridge.py` | 8 個單元測試（純本地，不接觸集群） |
| `hwyuan/docs/WORKPKG-HX.md` | 本檔 |

未改動：`engine.py`、`matrix.py`、`test_engine.py`、`test_matrix.py`、`DISPATCH-MATRIX.md`、`STATUS.md`、任何既有集群資源。
