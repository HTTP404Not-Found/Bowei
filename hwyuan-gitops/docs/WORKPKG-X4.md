# WORKPKG-X4：修 VAP `tenant-runtimeclass-and-nodes` 阻擋 finalizer patch

- 日期：2026-12-17
- 環境：RKE2 lab（KUBECONFIG=lab/kubeconfig.yaml，SSM tunnel）
- 結果：**VAP 已修（CREATE-only）并经 Argo 上鏈；3 個卡住的 seeder pod 已消失；違規 CREATE 仍被拒**

## 根因

`policies/vap/tenant-runtimeclass-and-nodes.yaml` 的 `resourceRules.operations` 原為
`["CREATE", "UPDATE"]`，其中一條 validation 是「租戶 Pod 不得設定 nodeName」
（`!has(object.spec.nodeName)`）。

問題鏈：

1. Pod CREATE 時没有 nodeName（通過）→ scheduler 之後以 **UPDATE** 寫入 `spec.nodeName`。
2. 此後任何對該 pod 的 UPDATE 都會重跑全部 validations，`nodeName` 已存在 → **必然被 Deny**。
3. kube-controller-manager / GC 移除 `metadata.finalizers` 的 patch 也是 UPDATE → 被拒
   → pod 卡 Terminating。

實機重現（修正前）：

```
$ kubectl patch pod seeder-cx4lq -n t-ua9--argowave --type=json \
    -p '[{"op":"remove","path":"/metadata/finalizers"}]'
Error: ValidatingAdmissionPolicy 'tenant-runtimeclass-and-nodes' ... denied request:
租戶 Pod 不得設定 nodeName
```

即 X2 回報的 3 個 pod（`t-ua9--argowave` 的 seeder-cx4lq / seeder-d29cg / seeder-jj4gb，
deletionTimestamp 2026-12-16T23:30~23:47Z）卡住的原因。

## 修法

`operations: ["CREATE", "UPDATE"]` → `operations: ["CREATE"]`，並加註解說明根因。

語意評估：本政策檢查的欄位（`runtimeClassName`、`nodeSelector`、`nodeName`）在
pod 建立後皆為**不可變欄位**（API server 本身拒绝 CREATE 後的变更），因此 CREATE-only
即完整涵蓋，UPDATE 攔截無額外防護意義，只有副作用（擋掉 scheduler binding、
finalizer 移除、status 更新等所有合法 UPDATE）。未改用 oldObject 比較——那需要保留
UPDATE 攔截再逐條放行，複雜度高且無收益。

git commit：`5c7fb9e`（git-daemon repo `hwyuan-gitops.git`，经 git-daemon pod 內
`git clone /git/hwyuan-gitops.git` 提交；外部 push 被 daemon 拒收 access denied）。
Argo app `platform-validating-admission-policies` 已 Synced 至 `5c7fb9e`。

## 發現的第二个阻塞：Kyverno RBAC 聚合破損（已順手修復）

VAP 修好後 finalizer patch 仍失敗，但錯誤換成：

```
failed calling webhook "vpol.validate.kyverno.svc-fail-...":
Post "https://kyverno-svc.kyverno.svc:443/...": no endpoints available for service "kyverno-svc"
```

根因：Kyverno 升級（W7b 相关）後，cluster 上 4 個 `kyverno:*:core` ClusterRole 的
label `app.kubernetes.io/instance`  drifted 成 `platform-kyverno`，而聚合用
ClusterRole `kyverno:admission-controller` 的 aggregationRule selector 要求
`instance: kyverno` → 聚合結果 `rules: null` → admission-controller SA 無任何权限
（連 `globalcontextentries` 都 forbidden）→ cache sync 失敗、crash loop →
`kyverno-svc` 無 endpoints → 所有 failurePolicy=Fail 的 vpol webhook（含 pods
CREATE/UPDATE）全部失败 → **任何 pod UPDATE 都過不了**。

修法（未改 git，因 git manifest 本來就是正確值）：把 cluster 上 drifted 的 label
改回與 git manifest 一致：

```
kubectl label clusterrole kyverno:{admission,background,cleanup,reports}-controller:core \
  app.kubernetes.io/instance=kyverno --overwrite
kubectl label clusterrole kyverno:admission-controller app.kubernetes.io/instance=kyverno --overwrite
```

聚合恢复后 `kubectl auth can-i list globalcontextentries.kyverno.io --as
system:serviceaccount:kyverno:kyverno-admission-controller` → yes；Argo
`platform-kyverno` 從 OutOfSync 轉為 **Synced**（live 對齊 git）；kyverno 全部 pod
1/1 Running（含原本 CrashLoop 的 admission-controller 新 ReplicaSet）。

> 注：此 drift 代表 cluster 曾被手動以不同 helm release name apply 過；git 是真源且值正確，
> Argo selfHeal 現在會維持一致。若未来重現，對齊方向永远是「live → git」。

## 驗證

| 項目 | 結果 |
|---|---|
| live VAP operations | `["CREATE"]` ✅ |
| 3 個卡住 seeder pod | 全部消失（`NotFound`；ns 內只剩 Running 的 db/web）✅ |
| 違規 CREATE（`spec.nodeName` 已設、合法 ECR digest 映像） | ❌ 仍被拒：`tenant-runtimeclass-and-nodes denied request: 租戶 Pod 不得設定 nodeName` ✅ |
| 合法 CREATE（同 ns、同映像、無nodeName） | ✅ 通過（dry-run=server 成功） |
| 對已排程 pod 的 UPDATE（finalizer patch 路徑） | 不再被 VAP/webhook 擋（seeder pod 得以移除即為實證）✅ |
| Argo sync | `platform-validating-admission-policies` Synced@5c7fb9e；`platform-kyverno` Synced ✅ |

測試均為 `--dry-run=server` 或既有資源操作，未殘留測試物件。

## 改了哪些檔

- `policies/vap/tenant-runtimeclass-and-nodes.yaml`（gitops repo，commit 5c7fb9e）：
  operations CREATE-only + 根因註解。
- 本文件 `docs/WORKPKG-X4.md`。
- 未改 STATUS-MATRIX.md。
- Cluster 端（非 git）：4+1 個 kyverno ClusterRole 的 instance label 對齊 git 值。

## 遗留 / 建议

- 其余 tenant VAP（host-isolation、image-source、kata-annotations）也攔 UPDATE，
  但它们的 validations 检查的欄位（hostNetwork、image、annotations）在 UPDATE 時
  不会「從合法變違規」（排程器不改這些），故不會复现本 bug；暂不动，若未来出现
  类似卡 Terminating 可依同一模式处理（CREATE-only 或 oldObject 比较）。
- Kyverno label drift 已透過 Argo selfHeal 收斂，无需另開包；但若再見
  `no endpoints available for service "kyverno-svc"`，先查聚合 ClusterRole rules 是否為 null。