# WORKPKG-KX — 2.11 Argo CD 500 App 壓測（dummy ApplicationSet list generator）

- **日期**：2026-12-16（CST；本文時間戳為 UTC）
- **執行者**：sub-agent（Hermes，工作包 KX）
- **依據**：`docs/WORKPKG-IG.md`（2.11 評估、IG-2 壓測序列）、`docs/WORKPKG-CU.md`（dummy ApplicationSet 方法）
- **KUBECONFIG**：`~/hwyuan/lab/kubeconfig.yaml`（rke2 v1.37.3、Argo CD v2.13.3、controller 單副本 StatefulSet）
- **限制遵守聲明**：未刪除／搬移任何檔案（僅新增本文件）；壓測用 dummy 資源已全數清理（§四）；未寫入任何金鑰；同一步驟失敗未超過 3 次。

---

## 一、結論（TL;DR）

1. **壓測完成**：以 ApplicationSet **list generator（500 elements）** 建立 500 個 dummy Application（label `hwyuan.uk/stress=kx`），**從 apply 到全部生成約 20–26 秒**；controller 全程無 OOM、無 error log、無重啟。
2. **controller 處理時間**：`argocd_app_reconcile` metrics 實測——首輪 558 次 reconcile **平均 1.39s**；穩態（含 180s resync 波）1,058 次 **平均 0.93s**；**P50 < 1s、P95 < 4s**（le=4 累計 97.1%）。500 App 全量首次 refresh＋status 處理在 **約 2 分鐘內收斂**，遠低於 IG §4.1 的 2,000-App＜30min 門檻外推值。
3. **controller 記憶體**：baseline 25Mi → 處理峰值 **844Mi（cAdvisor working set）**、進程 RSS 470→554MB、goroutines ~1,125。**遠低於＜4GiB 門檻**；清理後 RSS 未立即回落（Go runtime 特性，見 §五 KX-2）。
4. **集群承載**：壓測期間 controller/repo-server 所在 worker（`ip-172-31-38-199`）CPU 瞬時 **92%**；控制面節點記憶體維持 **65–69%**（與 baseline 69% 相當，未惡化）。IG §3.3「etcd／apiserver 先成為瓶頸」的推定在 **500 App 規模下未成立**——500 App 對 Lab 集群無壓力；瓶頸預留在 2,000 App 或更多 cluster/更大 tree 時。
5. **2.11 判定建議**：「500 App 壓測」✅ 完成（本包）；DoD 原定 2,000 App 在 Lab 可執行性提高，但 **metrics 長期抓取（ServiceMonitor）仍未接入**（IG §4.2-3 缺口仍在），且本壓測為「同一 repo/path × 500」的輕 git 負載模型（§五 KX-1）。

---

## 二、壓測設計

| 項目 | 值 | 理由 |
|---|---|---|
| generator | ApplicationSet `list`，500 elements（`kx-stress-000…499`） | IG-2 指定方法；CU 已驗通 list generator 管線 |
| source | `https://github.com/argoproj/argocd-example-apps.git`，path `guestbook`，rev `master` | repo-server 實測可 fetch（`git ls-remote` 成功）；Gitea 兩 repo 需 auth 不可匿名 fetch |
| syncPolicy | **無 automated** | 只壓 controller 處理（refresh/tree/health/status），不部署任何資源到集群 |
| project | `default` | 避免 tenants 的 t-* destination 限制 |
| label | `hwyuan.uk/stress=kx` | 清理與量測 Selektor |
| 調校 | **全部預設**（status-processors 20、operation-processors 10、resync 180s、單副本、resources `{}`） | 量測「未調校基線」，作為 IG §4.4 調校前對照 |

Manifest 存於 scratch（`~/.hermes/profiles/mian/cache/scratch/kx/kx-stress-500.yaml`，26.6KB），未入 repo；完整結構見附錄 A。

---

## 三、實測數據

### 3.1 時間線（UTC）

| 時刻 | 事件 | 數據 |
|---|---|---|
| 09:34:47 | baseline | controller 1m/**25Mi**、repo-server 1m/31Mi、App/AppSet=0；control 節點 mem 69% |
| 09:36:23 | `kubectl apply` ApplicationSet | created |
| 09:36:43 | 最後一個 child 建立（appset-controller log `created Application kx-stress-499` → `end reconcile`） | **500/500 生成，耗時 ~20s**（輪詢：t+20s=346、t+26s=500） |
| 09:37:23 | 首輪處理中 | controller **246m/474Mi** |
| 09:37:58–09:39:09 | 處理尾段 | controller 12–16m/473Mi；repo-server 86–96Mi |
| 09:39:45 | refresh 波峰 | controller **621m/844Mi（峰值）**、repo-server 787m/105Mi；worker `172-31-38-199` CPU **92%** |
| 09:40:20 | 收斂 | controller 10m/844Mi；500 App 全部 `OutOfSync/Missing`（預期：無 sync、guestbook 未部署） |
| 09:41（快照1） | metrics | app_info=500；reconcile_count=**558**、sum=777.5s；RSS **470MB** |
| 09:44:03 | 穩態（快照2，含 resync 波） | controller 11m/**456Mi**；reconcile_count=**1,058**、sum=984.6s；RSS **554MB**；goroutines **1,125**；近 3m error/fail **0 筆** |
| 09:44:52 | `kubectl delete applicationset` | **1s 回傳**；級聯刪除 ≤15s 內 500 child 全數消失 |
| 09:46+ | 清理後 | app_info=**0**、AppSet=0、stress apps=0；controller 10m/479Mi（RSS 577MB，見 KX-2）；appset-controller 104Mi |

### 3.2 reconcile 延遲分佈（`argocd_app_reconcile_bucket`，累計）

| le（秒） | 快照1（n=558） | 快照2（n=1,058） |
|---|---|---|
| 0.25 | 4 | 116 |
| 0.5 | 36 | 422 |
| 1 | 390（69.9%） | 862（81.5%） |
| 2 | 514（92.1%） | 1,014（95.8%） |
| 4 | 527（94.4%） | 1,027（**97.1% ≈ P95**） |
| 8 | 549 | 1,049 |
| 16 | 552 | 1,052 |
| +Inf | 558 | 1,058 |

- 快照1 平均 **1.39s/reconcile**；快照2 平均 **0.93s/reconcile**。
- 無單次 >16s 的 reconcile（+Inf bucket = count，無超出 16s 樣本）。
- 500 App 首輪全量處理（建立→首次 refresh→status 寫回）於 **~2 分鐘內收斂**；此後進入 180s resync 穩態，每次 resync 波 controller CPU 短暫升後回落（11–16m）。

### 3.3 資源用量對照

| 組件 | baseline | 壓測峰值 | 穩態 | 清理後 |
|---|---|---|---|---|
| controller（cAdvisor） | 1m/25Mi | 621m/**844Mi** | 11m/456Mi | 10m/479Mi |
| controller（進程 RSS） | — | — | 554MB | 577MB |
| repo-server | 1m/31Mi | 787m/105Mi | 1m/94Mi | 1m/82Mi |
| appset-controller | — | — | — | 1m/104Mi |
| worker `172-31-38-199`（controller 節點） | 23%/33% | **92%**/42% | — | — |
| control 節點 `172-31-8-178` | 45%/69% | 84%/69% | 42%/65% | 27%/68% |

**解讀**：500 App 對 controller 的記憶體壓力約 **~820Mi 增量**（≈1.6Mi/App Working Set，含 500 份 app cache/tree）；對 control plane（etcd/apiserver）幾乎無感（69%→68–69%）。IG §3.3 的「etcd 先瓶頸」推定在此規模下不成立，瓶頸轉為 **worker 節點 CPU 瞬時飽和（92%）**——單副本 controller 的 20 status-processors 在 500 App 首輪時已吃滿單核級別。

---

## 四、清理驗證（⚠️ 附加規則達成）

```
kubectl delete applicationset kx-stress-500 -n argocd   → deleted（1s）
kubectl get applications -l hwyuan.uk/stress=kx          → 0（級聯刪除，≤15s 收斂）
kubectl get applicationsets -n argocd                    → 0
kubectl get applications -A                               → 0（集群無殘留，含非 KX 資源也為 0）
metrics argocd_app_info                                  → 0
```

未刪除任何檔案；壓測 manifest 僅存 scratch（可重產生）。repo-server 對 GitHub 的 fetch 為公開 repo，無憑證殘留。

---

## 五、未解決事項／移交

- **KX-1（壓測模型限制，影響 2,000-App 外推）**：本壓測 500 App 共用**同一 repoURL＋同一 path**，repo-server 只 fetch 一次（快取命中），git 來源負載≈0。真實 GitOps 場景（500 個不同 repo/path、或 monorepo 500 目錄）會大幅增加 repo-server 與 Git 來源壓力。IG-2 若做 2,000 App，建議至少 mix 多個 path/repo 以覆蓋此面向。【不確定：monorepo 多目錄模型的 repo-server 行為未實測】
- **KX-2（Go runtime 記憶體不回落）**：清理後 controller RSS 577MB（vs baseline 25Mi）未立即歸還 OS——`process_resident_memory_bytes` 為 Go heap 保留，非洩漏（app_info=0、goroutines 正常）；如需還原 baseline 可 rollout restart StatefulSet（**本包未做**，避免影響其他使用中的 Argo CD 資源）。長期監控應看 `go_meminfo`／`argocd_app_*` 而非僅 RSS。
- **KX-3（metrics 長期抓取仍缺）**：本包以 port-forward 手動採集；**Prometheus ServiceMonitor 仍未建**（IG §4.2-3）。2,000 App 壓測或長期監控前必須補，否則 resync 波數據無法持續採集。
- **KX-4（調校對照未做）**：本包量測的是**預設值基線**（processors 20/10、單副本、resources `{}`）。IG §4.4 建議的 status-processors 50／operation-processors 25／repo-server 2 副本等調校的**前後對照壓測**尚未執行；worker CPU 92% 峰值顯示首輪瓶頸在 processor 並行度，調校收益預期明確【推定】。
- **KX-5（DoD 2,000 App）**：500 App 全綠通過後，2,000 App 在 Lab 的可行性提高（內存線性外推 ~3.3GiB controller Working Set，逼近但未破 4GiB 門檻；control plane 無壓力）。是否執行由主流程決定；執行前建議先做 KX-3。

---

## 六、交付清單

| # | 交付物 | 狀態 |
|---|---|---|
| 1 | `docs/WORKPKG-KX.md`（本文件） | ✅ 新增 |
| 2 | 500 App 壓測執行＋量測（§三） | ✅ |
| 3 | dummy 資源清理驗證（§四） | ✅ |

## 附錄 A：ApplicationSet manifest（重現用，置換 name 即可）

```yaml
apiVersion: argoproj.io/v1alpha1
kind: ApplicationSet
metadata:
  name: kx-stress-500
  namespace: argocd
  annotations:
    hwyuan.uk/workpkg: KX
    hwyuan.uk/task: "2.11"
spec:
  goTemplate: true
  generators:
    - list:
        elements:   # 500 個：{"name":"kx-stress-000","path":"guestbook"} … {"name":"kx-stress-499","path":"guestbook"}
          # 以 python/yq 生成，避免手寫
  template:
    metadata:
      name: '{{.name}}'
      labels:
        hwyuan.uk/stress: kx
      annotations:
        hwyuan.uk/workpkg: KX
    spec:
      project: default
      source:
        repoURL: https://github.com/argoproj/argocd-example-apps.git
        targetRevision: master
        path: '{{.path}}'
      destination:
        server: https://kubernetes.default.svc
        namespace: default
      # 刻意無 syncPolicy.automated：只壓 controller，不部署資源
```

生成指令（重現）：
```bash
python3 -c "
import yaml
els=[{'name':f'kx-stress-{i:03d}','path':'guestbook'} for i in range(500)]
# …組 doc 後 yaml.safe_dump（完整腳本見 scratch/kx/ 執行記錄）"
```

## 附錄 B：關鍵指令輸出摘要

```
kubectl apply -f kx-stress-500.yaml                      → created（09:36:23Z）
appset-controller log: "generated 500 applications" / "created Application kx-stress-499" / "end reconcile"（09:36:43Z）
kubectl get app -l hwyuan.uk/stress=kx                   → 500（sync=OutOfSync 500、health=Missing 500）
kubectl -n argocd top pod argocd-application-controller-0 → 峰值 621m/844Mi；穩態 11m/456Mi
port-forward svc/argocd-metrics 18082:8082 + curl /metrics:
  argocd_app_info=500；argocd_app_reconcile_count=558→1058；sum=777.5→984.6s
  process_resident_memory_bytes=4.70e8→5.54e8；go_goroutines=1125
kubectl -n argocd logs argocd-application-controller-0 | grep -icE "error|fail"（近3m） → 0
kubectl delete applicationset kx-stress-500              → 1s；級聯 500 child ≤15s 全刪
清理後：appsets=0、stress apps=0、applications -A=0、argocd_app_info=0
```

*文件狀態標記慣例依循 IG：【推定】【不確定】引用時不得升級為定論。本包所有實測值皆來自上方指令輸出。*