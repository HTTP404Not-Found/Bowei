# WORKPKG-LY：1.21a stopSignal 重驗＋1.21b HPA 拡縮重驗

- 日期：2026-12-16（Asia/Taipei）
- 集群：us-west-2，RKE2 `v1.37.3+rke2r1`，5 節點全 Ready（control-plane `ip-172-31-8-178`＋4 worker）；metrics-server 健康（`kubectl top` 全 ns 出數）
- Chart：`hwyuan-charts/charts/generic-app` version `0.1.0`（12 templates、8 unittest 檔）
- 工具：helm `v4.3.3+gcd79a89`、helm-unittest `1.3.0`、kubectl（KUBECONFIG=`lab/kubeconfig.yaml`）
- 測試 ns（自建、測完已清理）：`chart-ly`（無 tenant 標籤＝對照組，與 WORKPKG-IE 同策略）
- 原則：chart 原始碼本包**未修改**；未刪除／搬移任何 repo 檔案；同一步驟失敗未超過 3 次（實測 0 次失敗；唯一工具層失誤＝`helm template --set` 含 JSON 陣列括號解析失敗，立即改用 values 檔，非 chart 問題）

---

## 一、結論

| 任務 | 判定 | 說明 |
|---|---|---|
| **1.21a `stopSignal` 重驗** | **通過（設計確認，非 bug）** | 「僅記錄於 values、不渲染」為 chart 刻意設計（K8s PodSpec 無 stopSignal 欄位；`README.md:57`、`values.yaml:23` 均已注明）。三向實測確認：① schema 接受字串值（`stopSignal=SIGQUIT` 通過、`stopSignal=123` 被拒「got number, want string」）；② `helm get values` 如实記錄 SIGQUIT；③ `helm template` 渲染與真集群 live Pod spec 均 **0 次**出現 stopSignal。**WORKPKG-IE 未解決事項 6 可結案。** |
| **1.21a values 擴充＋健康檢查（順帶重驗）** | **通過（集群實測）** | `workingDir=/tmp`、`user=101:101`（→container securityContext runAsUser/Group=101）、`terminationGracePeriodSeconds=45`、HEALTHCHECK CMD-SHELL→readiness＋startup probe（`/bin/sh -c` 轉換）全部渲染並真集群 1/1 Running；Service DNS `wget http://ly-121a/` 回 nginx HTML。 |
| **1.21b HPA 拡縮重驗** | **通過（scale-up＋scale-down 完整收斂）** | scale-up：1→3（target cpu 60%，負載 pod 501m、平均 169%，event `SuccessfulRescale New size: 3`「above target」）。scale-down：移除負載後 **3→2→1 收斂至 min**（events「All metrics below target」），HPA conditions 全健康（AbleToScale=True／ScalingActive=True ValidMetricFound／ScalingLimited=False DesiredWithinRange）。**補上 `docs/phase1-coverage.md` 1.50 列「scale-down 完整收斂觀察仍待補」缺口（WORKPKG-AW 未記縮回）。** |
| 静态回規 | **通過** | `helm lint --strict` 0 fail；`helm unittest charts/generic-app`：13 suites／50 tests／5 snapshots 全 passed（336ms）。 |

---

## 二、證據

### 2.1 静态驗證（chart 本體）

- `helm lint --strict charts/generic-app`：0 fail（僅 `[INFO] icon is recommended`）。
- `helm unittest charts/generic-app`：13 suites／50 tests／5 snapshots **全 passed**（含 `tests/hpa_test.yaml` 之 HPA 渲染／memory 指標／enabled=false 不渲染／scaleTargetRef StatefulSet vs Deployment 分支）。
- `helm template`（values：stopSignal=SIGQUIT＋workingDir/user/grace/healthcheck CMD-SHELL＋autoscaling）渲染確認：
  - `terminationGracePeriodSeconds: 45`、`workingDir: "/tmp"`、`runAsUser: 101`／`runAsGroup: 101`（container securityContext）；
  - readiness＋startup probe 皆 `command: ["/bin/sh","-c","wget -q --spider http://127.0.0.1/"]`（CMD-SHELL 轉換正確）；
  - **`grep -c stopSignal` 渲染輸出＝0**（僅記錄不渲染，符合設計）；
  - HPA 渲染 `autoscaling/v2 HorizontalPodAutoscaler`，scaleTargetRef→Deployment、min/max/cpu 指標如 values。
- schema 負例：`--set stopSignal=123` → `Error: values don't meet the specifications of the schema(s) ... at '/stopSignal': got number, want string` ✅（`values.schema.json:41` type:string 生效）。

### 2.2 集群實測（真 `helm install`，ns `chart-ly`，共 2 個 release）

映像：`nginx:1.27-alpine`（集群可拉取）；resources requests cpu 100m／limits cpu 500m（使負載易超過 60% target）。

| Release | 結果 | 关键實測證據 |
|---|---|---|
| ly-121a（1.21a） | ✅ | pod 1/1 Running ready=true；live spec：`workingDir=/tmp`、container securityContext `runAsUser/runAsGroup=101`、`grace=45`、readiness＋startup `["/bin/sh","-c","wget -q --spider http://127.0.0.1/"]`；**live Pod spec `grep -c -i stopSignal`＝0**；`helm get values ly-121a` → `stopSignal: SIGQUIT`（release 層如实記錄）；pod 內 `wget -qO- http://ly-121a/` → `<!DOCTYPE html>...Welcome to nginx!`（Service DNS 通）；non-root(101) 依 WORKPKG-BK 教訓補 `/var/cache/nginx`、`/var/run` emptyDir 後直接 Running（無 CrashLoop）。 |
| ly-hpa（1.21b） | ✅ | 見下方時間線。 |

**ly-hpa 拡縮時間線（event 級證據）：**

```
t+0s    helm install → HPA 建立：min=1 max=3 cpu target 60%，TARGETS cpu <unknown>/60%（metrics 未抓取，瞬態）
        events：FailedComputeMetricsReplicas／FailedGetResourceMetric（pod unready 瞬態，與 IE 观察一致）
t+~20s  kubectl exec 烧 CPU：nohup sh -c 'while :; do :; done' &（pid 101）
        kubectl top：负载 pod 501m（受 limits 500m throttling）、其餘 2m／4m
t+~95s  HPA：currentReplicas=3 desired=3 targets=169%（平均）；deploy replicas=3 ready=3
        events：SuccessfulRescale「New size: 3; reason: cpu resource utilization
                 (percentage of request) above target」＋ ScalingReplicaSet「from 1 to 3」
        —— scale-up 1→3 完整通過 ——
t+~150s kubectl patch hpa behavior（scaleDown stabilization 60s、Pods 1/15s；
        chart 未渲染 behavior，此為集群側測試加速器，見未解決事項 1）
        kill 負載程序 → kubectl top 501m→66m→（收斂）
t+~4m10s events：SuccessfulRescale「New size: 2; reason: All metrics below target」
                 ＋ ScalingReplicaSet「from 3 to 2」
t+~3m55s events：SuccessfulRescale「New size: 1; reason: All metrics below target」
                 ＋ ScalingReplicaSet「from 2 to 1」
        —— scale-down 3→2→1 完整收斂至 min=1 ——
final   pods：僅 1 個（ly-hpa-96c76b5d6-gmknn 1/1 Running）；deploy=1 ready=1；
        HPA conditions：AbleToScale=True ReadyForNewScale／ScalingActive=True
        ValidMetricFound／ScalingLimited=False DesiredWithinRange／ScaledToZero=False
```

### 2.3 清理記錄（測完清理，符合範圍授權）

- `helm uninstall ly-121a ly-hpa -n chart-ly` → 2 release 均 uninstalled ✅。
- `kubectl delete ns chart-ly` → 実測 `NotFound` ✅；`kubectl get pvc -A | grep ly-` → 0 殘留；`kubectl get pods -A | grep chart-ly` → 0 殘留。
- 未触碰任何既有 ns／资源（cert-demo、chart-pkg、monitoring、kyverno、argocd 等）；未修改 chart 原始碼、未刪除／搬移任何檔案。

---

## 三、未解決事項

1. **chart 未暴露 HPA `behavior`（stabilization window／scale-down policies）**：本輪為加速縮容观察以 `kubectl patch hpa` 注入 behavior（集群側、非 chart 改动；HPA 物件本體仍由 chart 建立）。預設縮容收斂窗 300s 未実測（预期僅為更慢，controller 逻辑同一）。若 owner 希望租戶可調縮速，建議 chart 增加 `autoscaling.behavior` values 支援（模板層小改＋unittest）。
2. **`stopSignal` 設計判定維持「僅記錄」**：K8s 原生無 stopSignal 欄位，若平台日后要让映像 StopSignal 实际生效（例如 Graceful shutdown 語意轉換），需應用層／控制器層慣例，非本 chart 範圍；本輪確認现状与文件（README:57、values.yaml:23、architecture.md:699 口徑）一致，无需改动。
3. **STATUS-MATRIX／phase1-coverage 回填**：本包未直接改共享跟踪檔（避免与并行 agent 冲突）；建議回填文字見附录 A，由 owner 或后续包套用。
4. **Argo CD ignoreDifferences／selfHeal 不干預 HPA**：platform 侧（hwyuan-gitops），非 generic-app chart 範圍，維持「超範圍」判定（沿袭 WORKPKG-IE）。
5. **OCI `helm pull` 讀回**：仍受 IAM `voc-cancel-cred` explicit deny（`ecr:BatchGetImage`）限制（沿袭 WORKPKG-IE／AW），本輪未重測（非本包範圍）。

---

## 附录 A：建议回填（供 owner 套用）

**STATUS-MATRIX.md 1.21a 列**：追加「【WORKPKG-LY】stopSignal 重驗通過：仅记录于 values＝刻意设计（K8s PodSpec 无此栏位），schema 字串校验＋release values 记录＋template/live spec 0 渲染三向确认；values 扩充（workingDir/user/grace）与 CMD-SHELL→probe 转换真集群重测通过」。

**STATUS-MATRIX.md 1.21b 列**：追加「【WORKPKG-LY】HPA 拡縮重驗通過：scale-up 1→3（event SuccessfulRescale）＋scale-down 3→2→1 完整收敛至 min（All metrics below target），conditions 全健康」。

**docs/phase1-coverage.md 1.50 列**：「scale-down 完整收敛观察仍待补」→ **已補（WORKPKG-LY 2026-12-16：3→2→1 event 级证据）**。
