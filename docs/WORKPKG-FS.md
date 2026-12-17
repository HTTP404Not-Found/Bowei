# 工作包 FS：修 loki-gateway CrashLoop（nginx resolver 錯誤）＋ WORKPKG-FS

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

- 執行日期：2026-12-16（CST）
- 執行環境：RKE2 4 節點；`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`；namespace `logging`
- 前置／關聯：FA、EF 觀察到 `logging/loki-gateway` CrashLoopBackOff（nginx 啟動 `host not found in resolver "kube-dns.kube-system.svc.cluster.local."`）；WORKPKG-EP 已先行修復 resolver 與 replicas。
- 範圍：cluster 資源（`logging` ns）＋ `hwyuan-gitops/platform/loki/`＋本檔。
- 限制遵守：未刪除或搬移任何檔案；同一步驟失敗未達 3 次；未寫入任何金鑰。

## 一、結論

| 項目 | 狀態 | 摘要 |
|---|---|---|
| loki-gateway CrashLoop | 🟢 已恢復（無重啟） | pod `loki-gateway-6c79f76c6f-7wpqr` 1/1 Running、RESTARTS 0；deployment 1/1 ready（generation 5 / observed 5）；endpoints `10.42.2.13:8080` 非空 |
| 根因 | ✅ 已確認 | chart 預設 `resolver kube-dns.kube-system.svc.cluster.local.`；本叢集 DNS 為 `rke2-coredns-rke2-coredns`（svc `10.43.0.10`），無 `kube-dns` → nginx 啟動解析失敗 `[emerg] host not found in resolver` → CrashLoopBackOff |
| 目前 resolver | ✅ 正確 | `resolver rke2-coredns-rke2-coredns.kube-system.svc.cluster.local.;`（live ConfigMap 與 gitops 渲染一致） |
| Gitops 一致性 | 🟢 已收斂 | 修掉 EP 遺留的 `checksum/config` 漂移（manifest 內容有註解、annotation 仍指向舊內容），以 `kubectl apply -k platform/loki` 重新 rollout；`kubectl diff -k platform/loki` 為空 |
| 全叢集同類掃描 | 🟢 無其他命中 | 掃描所有 namespace ConfigMap，無其他檔案仍含 `kube-dns.kube-system` resolver 字串 |

## 二、證據

### 2.1 接手時狀態（EP 已先修，本包未直接觀察到 CrashLoop）

- 15:54 首次檢查時，`loki-gateway` 已由 WORKPKG-EP 改為 1 replica 且 pod 1/1 Running（AGE 11–13m、RESTARTS 0），resolver 已指 `rke2-coredns-rke2-coredns.kube-system.svc.cluster.local.`；事件序列仍可見 14–18 分鐘前的失敗歷程：`BackOff ... Back-off restarting failed container nginx`（舊 RS `85b69d946`／`666cc95549` 已縮至 0）。
- 因此本包的 CrashLoop 部分屬「接續驗證＋收斂 gitops 漂移」，實際 breaker 修復由 EP 完成（見 `docs/WORKPKG-EP.md` §2.2–3.2）。

### 2.2 本包發現與修補的漂移

- `hwyuan-gitops/platform/loki/manifests.yaml` 的 `loki-gateway` ConfigMap 在 resolver 行前加了兩行 WORKPKG-EP 註解，但：
  1. 該兩行 YAML block scalar 縮排與鄰近內容不一致（渲染後 nginx.conf 行首縮排 0 與 2 空格混用）；
  2. deployment pod template 的 `checksum/config` 仍為舊內容雜湊 `d536c3a5…94ef61`，與 manifest 實際渲染的 `nginx.conf` 雜湊不符（套用時不會觸發 rollout，造成 live 與 gitops 長期漂移）。
- 修法：
  - 將註解與 `resolver` 行縮排統一為 2 空格；
  - 重新計算渲染 `nginx.conf` 的 SHA-256 並同步 pod template annotation：
    `ae020b6978ff650dd204a3a1d7612954b3785fdc9a28c4b823f75b65264fad8f`；
  - `kubectl diff -k platform/loki` 確認僅 ConfigMap 與 Deployment annotation 將變更後，執行 `kubectl apply -k platform/loki`，觸發新 RS（`6c79f76c6f`）rollout，`rollout status` 回 `successfully rolled out`。

### 2.3 修復後驗證（2026-12-16 15:59 CST）

```text
$ kubectl -n logging get pods -o wide
loki-0                          2/2   Running   2 (39m ago)   71m   10.42.3.242   ip-172-31-30-184
loki-gateway-6c79f76c6f-7wpqr   1/1   Running   0             34s   10.42.2.13    ip-172-31-6-23

$ kubectl -n logging get deploy loki-gateway
1 replicas, 1 ready, gen 5, observed 5

$ kubectl -n logging get endpoints loki-gateway
loki-gateway   10.42.2.13:8080

$ kubectl -n logging get cm loki-gateway -o jsonpath='{.data.nginx\.conf}' | grep -n 'resolver\|WORKPKG'
33:  # WORKPKG-EP（2026-12-16）：本集群 DNS 為 rke2-coredns（無 kube-dns svc），
34:  # chart 預設 resolver 會使 nginx 啟動失敗（CrashLoopBackOff）→ 改指 rke2-coredns FQDN
35:  resolver rke2-coredns-rke2-coredns.kube-system.svc.cluster.local.;

$ # 一致性：live nginx.conf SHA-256 == deployment checksum/config annotation
ae020b6978ff650dd204a3a1d7612954b3785fdc9a28c4b823f75b65264fad8f
ae020b6978ff650dd204a3a1d7612954b3785fdc9a28c4b823f75b65264fad8f

$ kubectl -n logging logs deploy/loki-gateway --tail=8
（無 [emerg] / resolver 錯誤；readiness probe GET / 連續 200）
172.31.6.23 - - [16/Dec/2026:07:58:54 +0000]  200 "GET / HTTP/1.1" 2 "-" "kube-probe/1.37" "-"

$ kubectl -n logging exec deploy/loki-gateway -- wget -qO- http://127.0.0.1:8080/
OK

$ kubectl -n logging exec deploy/loki-gateway -- wget -qO- -S http://loki-gateway.logging.svc.cluster.local/loki/api/v1/labels
HTTP/1.1 401 Unauthorized
# 401 為 Loki auth_enabled=true 的正常行為，代表 gateway → loki.logging:3100 反代鏈路已通

$ kubectl diff -k platform/loki | wc -l
0
```

- DNS 服務：`kubectl -n kube-system get svc` 僅 `rke2-coredns-rke2-coredns`（`10.43.0.10`，53/UDP+TCP），無 `kube-dns`；coredns pods 2/2 Running。
- 全叢集 ConfigMap 掃描（Python 逐 data key 比對 `kube-dns.kube-system`）：0 個殘留。

### 2.4 檔案變更

| 檔案 | 變更 |
|---|---|
| `hwyuan-gitops/platform/loki/manifests.yaml` | ① `loki-gateway` ConfigMap 的 WORKPKG-EP 註解／resolver 行縮排統一為 2 空格；② pod template `checksum/config` 更新為 `ae020b69…4fad8f`（與渲染內容一致）。resolver 本體仍為 rke2-coredns FQDN、replicas 仍為 1（沿用 EP 修復） |
| `docs/WORKPKG-FS.md` | 新增本檔 |

- 未刪除或搬移任何檔案；未還原／清除 EP 的修改。
- `kubectl apply -k` 過程中另回報 `namespace/logging`、`statefulset/loki` configured，係補上缺失的 `kubectl.kubernetes.io/last-applied-configuration` 註記，spec 無變化；`loki-0` 未重啟（仍 2/2 Running、AGE 71m、RESTARTS 2 為先前既有）。

## 三、未解決事項

1. **Helm 重渲染回歸風險（未解）**：`manifests.yaml` 是 chart 渲染產物；`values.yaml` 仍為 `gateway.replicas: 0`，且 chart 未提供 resolver 覆寫參數。日後重新 `helm template` 會把 resolver 還原成 `kube-dns…` 並把 replicas 歸零，CrashLoop 會復發。建議改用 kustomize patch／post-renderer 承載「replicas=1 + resolver」兩項 override，或在 CI 加入「渲染後檢查」門檻。
2. **認證後的端到端查詢未驗**：`/loki/api/v1/labels` 回 401（Loki `auth_enabled: true`），本包未以帳密驗證帶認證的查詢／推送路徑（避免在檔案或指令輸出寫入金鑰）；未認證路徑已確認反代可達 Loki。
3. **上游 chart DNS 假定**：本叢集任何硬編 `kube-dns` 的 chart 都有同類風險；目前全叢集 ConfigMap 掃描無殘留，但日後新裝元件／Helm 升級需重掃（掃描片段見 §2.3）。
4. **`loki-headless` endpoints 含 gateway pod IP**：EP 已記錄，屬 chart 設計，無功能影響，未變更。
