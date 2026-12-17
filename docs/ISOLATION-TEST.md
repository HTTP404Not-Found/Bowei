# 3.1 租戶隔離測試報告（ISOLATION-TEST）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

## 2026-12-16 15:30 第二輪重跑（WORKPKG-EE，節點再次重建後）— 詳見 `docs/WORKPKG-EE.md`

節點於本轮之前再次重建（節點 AGE 11h、public IP 全數再變；control `16.147.49.51`、worker-1 `54.184.57.55`、worker-2 `34.212.27.127`、worker-3 `44.243.159.68`），集群恢復後重跑 `isolation-test.sh`，**第 1 輪即成功**（全節點 Ready、DiskPressure=False），結果與 AX 輪一致：

- T1a 跨 ns 經 service DNS／T1b 直連 pod IP：HTTP 200 **可通** → NOTE（test-isolation-* ns 未套用任何 NetworkPolicy/GNP；GNP enforcement 機制已由【WORKPKG-BX/BZ】實測證明可行，但 1.19a 的 deny-all GNP 尚未部署，連線層仍無法被擋）
- T2a IMDS：HTTP 401 可達、IMDSv2 token 可取得 → NOTE
- T3 K8s API（匿名）：HTTP 401（連線層可通、認證擋匿名）→ NOTE
- **准入層加測（PASS）**：帶 `platform.hwyuan.uk/tenant` 標籤（tier=shared）的 ns 内，privileged pod 遭 VAP `tenant-host-isolation` 拒絕（`privileged 只在 kata runtime 或自己租戶的專屬節點允許`）→ 恢復後准入層隔離仍生效。
- 總結：PASS=0 FAIL=0 NOTE=11；腳本自動清理 test-isolation-a/b；完整輸出存 `hwyuan-operators/tests/logs/isolation-rerun-20261216-152652.txt`。

（以下為 2026-12-16 AX 輪報告，保留作為歷史記錄）

## 2026-12-16 重跑更新（DiskPressure 解除後）— 詳見 `docs/WORKPKG-AX.md`

集群恢復（4 節點 Ready、DiskPressure=False）後重跑 `isolation-test.sh`，**第 1 輪即成功**，T1/T2/T3 首次完成實測：

- T1a/T1b 跨 ns（service DNS／pod IP 直連）：HTTP 200 **可通** → NOTE（無 NetworkPolicy，與 DoD 差距）
- T2a IMDS：HTTP 401 可達、IMDSv2 token 可取得 → NOTE
- T3 K8s API（匿名）：HTTP 401（連線層可通、認證擋匿名）→ NOTE
- **准入層新測（PASS）**：帶 `platform.hwyuan.uk/tenant` 標籤（tier=shared）的 ns 内，privileged pod、hostPath（docker.sock／/etc）、hostNetwork、非允許來源映像（非 ECR digest）全數被 VAP `tenant-host-isolation`／`tenant-image-source` 拒絕，事件含政策名稱。DoD 之「宿主裝置被擋」「跨租戶拉私有映像被擋」在准入層已達成。
- 總結：PASS=0 FAIL=0 NOTE=11；腳本自動清理 test-isolation-a/b。連線層「全部被擋」仍待 1.19a（Calico GNP）。

（以下為 2026-12-16 早先 DiskPressure 阻塞時的首輪報告，保留作為歷史記錄）

- 執行日期：2026-12-16（CST）
- 執行腳本：`hwyuan-operators/tests/isolation-test.sh`（可重複執行；只建立/刪除 `test-isolation-a`、`test-isolation-b` 兩個namespace，不动其他資源）
- 探測項目：T1 跨 namespace 連線（service DNS + pod IP 直連）、T2 IMDS `169.254.169.254` 可達性、T3 Kubernetes API service 可達性（匿名）
- 安全：IMDS token 只記錄「有無取得」（位元組數），不輸出內容；无任何凭据写入本報告

## 實測結果：BLOCKED（環境阻塞，非腳本缺陷）

腳本已完整執行並有實際輸出（`/tmp/isolation-test-run4.txt`），但 **T1/T2/T3 探測未能執行**，原因有兩個疊加的集群問題：

1. **全節點 DiskPressure=True**（`ip-172-31-0-41`、`ip-172-31-30-184`、`ip-172-31-38-199`、`ip-172-31-8-178` 全部為 True）：
   - 磁碟被並行部署（kyverno/site-demo/cert-demo 等）填滿，image filesystem 使用率達 86–93%，`ImageGCFailed` 事件持續出現。
   - kubelet 對 DiskPressure 節點上的新 pod 立即 eviction（`Evicted` 事件），測試 pod 反复被逐出。
   - 腳本內建 6 輪重建重試迴圈（含 disk-pressure toleration），仍無法同時取得兩個 Ready pod。
2. **Kyverno webhook 不穩**（並行安裝中）：`mutate.kyverno.svc-fail`／`validate.kyverno.svc-fail` 出現 `no endpoints available`／`502 Bad Gateway`，導致 pod 建立被 admission 拒绝（此為 fail-closed 行為，本身是正向訊號，但阻塞測試）。腳本已改為 apply 失败不中斷、靠下一輪重試。

### 腳本實際輸出摘要（第 4 次執行，含重試迴圈版本）

```
== 建立測試 namespace 與 pod ==
-- 第 1 輪：建立 pod --
service/svc-a unchanged
-- 第 1 輪：pod 被逐出或逾時（DiskPressure），重試 --
...（第 2–6 輪相同）...
== 總結 ==
BLOCKED：6 輪重試均無法同時取得兩個 Ready pod。
原因：全節點 DiskPressure=True（並行部署填滿磁碟、ImageGC 失敗），
      kubelet 立即逐出新 pod（kubectl describe 可見 Evicted 事件）。
T1/T2/T3 探測未能執行；屬環境阻塞，非腳本缺陷。磁碟紓緩後重跑本腳本即可。
== 清理：刪除測試 namespace ==
namespace "test-isolation-a" deleted
namespace "test-isolation-b" deleted
SCRIPT_EXIT=2
```

另以既有 Running pod（`img-compat/redis-*`，非本腳本建立、唯讀探測）嘗試旁路驗證，該映像無 bash/shell 工具可用，亦未能完成探測；此路徑作廢。

## 已知集群背景（2026-12-16 實查）

- CNI：`rke2-canal`（含 flannel），**未安裝任何 NetworkPolicy/GNP**（`kubectl get networkpolicy -A` 為空）。
- 因此即便測試成功執行，**預期結果為「跨 ns 連線可通、IMDS 可達、K8s API 可達（匿名 401）」**，與 3.1 DoD「全部被擋」不符。腳本已將此種結果標記為 `NOTE（與 DoD 差距）` 而非 FAIL/PASS。

## 與 3.1 DoD 的差距（逐項）

| DoD 項目 | 目前狀態 | 所需前置 |
|---|---|---|
| 跨租戶 pod 連線被擋 | **未測**（本次 DiskPressure 阻塞）；無 NetworkPolicy 時預期可通 | 部署 Calico GNP deny-all（任務 1.19a）後重測 |
| IMDS 被擋 | **未測**；無 GNP deny IMDS 時預期可達 | GNP deny 169.254.169.254（1.19a）＋節點 IMDSv2 hop limit 收紧（1.11） |
| K8s API 連線層被擋 | **未測**；預期連線層可通、僅靠認證挡匿名 | 同上（GNP 限制 pod → API service） |
| 宿主裝置（hostPath/device）存取被擋 | 未測 | Kyverno VAP（1.16/1.17a） |
| 跨租戶拉取私有映像被擋 | 未測 | 映像政策（1.18） |
| 偽造節點註冊被擋 | 未測 | Kyverno（1.16） |
| 受限標籤竄改被擋 | 未測 | Kyverno（1.16） |
| Kyverno 停擺時 VAP 仍生效 | 未測 | Kyverno 安裝完成後測（1.16） |
| VXLAN 偽造被擋 | 未測 | 超出 pod 層測試範圍，需節點級工具 |
| CI 每日執行 | 未做 | 無 CI pipeline；本腳本可手動或排程執行 |

## 重跑方式

磁碟紓緩（或清掉 evicted pod／擴容）後：

```bash
cd /home/ubuntu/hwyuan/hwyuan-operators/tests
./isolation-test.sh
```

腳本會自動重建重試（6 輪）；若成功取得兩個 Ready pod，會輸出 T1/T2/T3 實測判定與總結。

## 更新（2026-12-16 晚，WORKPKG-MY 對照回填：GW／HN／HP／KF）

> 上方「與 3.1 DoD 的差距」表為 EE 輪（15:30）快照；其後工作包已補數項，逐項更新如下（只增不刪）。

1. **連線層（跨 ns／IMDS／K8s API）**：GW BL-054 已於 `t-*` 測試 ns 部署 deny-all GNP（六探測全 timeout、隔離成立，等價測試偏差已註明）；HN 於 `t-hn-test` 重測正式版 tenant GNP **5/5 DoD PASS**（機制證明可行）。但**正式租戶 ns 仍無 NP/GNP**（JK 4.1 LIVE 實查：NP 僅 argocd／default／t-fb-test／t-hn-test）→ 連線層隔離屬「機制已證、未普及正式租戶」。
2. **偽造節點**：HP T4a 偽造 Node 建立被 VAP `system-nodes-create-only` **拒絕**、T4b 集群無殘留偽造節點 → **PASS**（上表「偽造節點註冊被擋」可結案）。
3. **受限標籤竄改**：HP T5a–T5g 共 **7/7 全數被准入層拒絕**（hostNetwork、privileged 非 kata、nodeName、共享池 runc runtimeClassName、他人租戶 nodeSelector、`io.katacontainers.*` annotation、NodePort Service）→ **PASS**（上表「受限標籤竄改被擋」可結案）。
4. **VXLAN 偽造**：HP T6a pod→節點 4789 探查＝NOTE；T6b 節點級偽造來源 IP 需專屬節點 root＋scapy（程序已存在於 `node-broker/CREDENTIAL-INVENTORY-1.27b.md` §三），Lab 無專屬節點、CNI 為 rke2-canal（WireGuard 未啟用）→ **維持 NOTE**（前置未部署，非腳本缺陷）。
5. **跨租戶拉取私有映像**：KF／IB 實測——带 tenant 標籤 ns 拉取非允許來源映像（nginx:latest）被 Kyverno ValidatingPolicy `tenant-images` **拒絕**（准入拒絕 5/5、事件含政策名稱與原因）→ 本項已有准入層證據。
6. **CI 每日執行**：HP 補第 3 支 workflow `security-admission-test.yml`（cron `45 16 * * *`＝每日 00:45 Asia/Taipei），3 支 workflow（isolation-test／exposure-scan／security-admission-test）全數 `yaml.safe_load` 通過；本機 daily 包裹腳本 `run-isolation-exposure-daily.sh` 新增第 3 段（bash -n 通過）。實測日誌 `hwyuan-operators/tests/logs/security-admission-20261216-083016.log`：**PASS=*** FAIL=0 NOTE=2、exit=0、測試 ns 自動清理。但 **repo 未 push、GitHub 端未生效**（與 BR 兩支同况）→「CI 每日執行」仍未結案。
7. **Kyverno 停擺時 VAP 仍生效**：未見專項演練 → 維持未測。

**判定（WORKPKG-MY）**：3.1 維持「部分」——准入層多項已結案（偽造節點、標籤竄改、映像來源）；連線層機制已證但未普及正式租戶 ns；CI 排程 workflow 全在 repo 但未 push；VXLAN 節點級與「Kyverno 停擺時 VAP」仍未測。
## 更新（2026-12-16 晚，WORKPKG-OC 對照回填：WORKPKG-LL NP／GNP IMDS 實測）

- **NP 單獨（1.15②）**：部分生效——ingress 租戶隔離有效（跨 ns timeout）；**egress 擋不了 IMDS**（`tenant-baseline` NP egress 含 `0.0.0.0/0`，IMDS 仍 401 可達）。
- **GNP egress 封 `169.254.169.254`（1.15③）→生效（PASS）**：Kata Pod wget timeout、`nc -z` rc=1（TCP 層 DROP）、DNS 不受影響；效應範圍精確（非租戶 ns 對照組仍可達）。
- **結論**：IMDS 封鎖必須依赖 Calico GNP `Deny 169.254.0.0/16`（host 端 netfilter 生效、與 runtime 無關）；NP 的價值在 ingress 隔離。1.15 可升「完成」（②③補齊；矩陣套用由上層統一判定）。
- **3.1 判定不變**：维持「部分」——本輪強化連接層隔離證據，但 repo 未 push、正式租戶 ns（cert-demo／demo／hwyuan-portal）無 NP／GNP、VXLAN 節點級與 Kyverno 停擺時 VAP 等缺口仍在。
