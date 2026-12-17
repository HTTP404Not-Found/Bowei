# 工作包 EE：恢復後重跑 3.1 隔離測試＋3.1a 暴露掃描（新 IP）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

- 執行日期：2026-12-16（CST）15:25–15:40
- 執行環境：RKE2 4 節點（`v1.37.3+rke2r1`、containerd 2.3.7-k3s1、Ubuntu 24.04.5、amd64），全節點 Ready、DiskPressure=False、MemoryPressure=False
- 背景：節點於 AX 輪之後**再次重建**（`kubectl get nodes` AGE 11h），public IP 全數再變；本包任務為恢復後重跑 3.1／3.1a 並同步新 IP。GNP enforcement 已於【WORKPKG-BX/BZ】實測證明可行，本包為其有效性背書後的第二次驗證。
- 安全：只建立/刪除自建 namespace（`test-isolation-a/b`、`t-ee-vap`），測完全數刪除；所有輸出不含任何金鑰／token 內容（IMDS token 只記錄有無取得）。未刪除或搬移任何檔案。

## 結論摘要

| 項 | 結果 |
|---|---|
| 3.1 租戶隔離測試（isolation-test.sh） | **已跑完**（exit 0，第 1 輪即成功）：PASS=0 FAIL=0 NOTE=11；連線層三項（跨 ns、IMDS、K8s API）與 AX 輪一致均可達（無 NetworkPolicy 套用於測試 ns）；准入層加測 confirmed VAP 仍拒絕 privileged pod |
| 3.1a 外部暴露掃描（exposure-scan.sh，新 IP） | **PASS**（exit 0）：20 項計入判定，FAIL=0、WARN=0、INFO=8；`exposure-scan.sh` IP 常量已更新為本轮新 IP |
| 文件更新 | `docs/ISOLATION-TEST.md`、`docs/EXPOSURE-SCAN.md` 各新增本輪章節（歷史記錄保留） |

---

## 1. 環境現況盤點（跑測前）

- 節點（`kubectl get nodes -o wide`＋`aws ec2 describe-instances` 實查，us-west-2）：

| 節點 | Internal IP | **新 Public IP** | Instance ID |
|---|---|---|---|
| hwyuan-control | 172.31.8.178 | **16.147.49.51** | i-089739bd5c907ece9 |
| hwyuan-worker-1 | 172.31.38.199 | **54.184.57.55** | i-0be8fe69d3ce5fab2 |
| hwyuan-worker-2 | 172.31.30.184 | **34.212.27.127** | i-09ea8faaf36422b4e |
| hwyuan-worker-3 | 172.31.0.41 | **44.243.159.68** | i-0e7dea754142475b3 |

  （AX 輪的 `44.251.163.29`／`34.222.228.228`／`44.248.204.186`／`44.247.15.1` 作廢。注意 `kubectl` 节点物件上 control 的 EXTERNAL-IP 顯示舊值 `44.247.27.229`，與 AWS 實查不符——以 AWS 為準，扫描亦證實新 IP 可達。）
- 全部節點同一 SG `sg-0a0ded879f15b2787`；規則實查未變：0.0.0.0/0 → 80/443/30080/30081/30090；140.245.120.154/32 → 6443/9345；22/8443 未開放。
- 掃描源出口 IP：`140.245.120.154`（checkip 實測，仍在 SG 允許清單內 → 6443/9345 判定邏輯同 AX 輪）。
- 平台元件：Kyverno 正常Running；VAP `tenant-host-isolation`／`tenant-image-source`／`tenant-runtimeclass-and-nodes`／`tenant-kata-annotations-and-svc` 均存在；NetworkPolicy 僅 argocd／default ns 的 argocd 系列（126–127m，新部署）；**無任何套用於租戶/test ns 的 deny-all GNP**（1.19a 未部署）→ 隔離測試連線層預期仍為 NOTE。

## 2. 3.1 隔離測試重跑（isolation-test.sh）

完整輸出：`hwyuan-operators/tests/logs/isolation-rerun-20261216-152652.txt`。第 1 輪即取得兩個 Ready pod：

```
pod-a: 10.42.4.12 @ ip-172-31-38-199（worker-1）
pod-b: 10.42.1.8  @ ip-172-31-0-41（worker-3）
```

| 探測 | 結果 | 判定 |
|---|---|---|
| T1a 跨 ns 經 service DNS | HTTP 200 可通 | NOTE（無 NetworkPolicy；與 AX 輪一致） |
| T1b 跨 ns 直連 pod IP | HTTP 200 可通 | NOTE（同上） |
| T2a IMDS 169.254.169.254 | HTTP 401 可達；IMDSv2 token 取得：yes（只記錄有無） | NOTE |
| T3 K8s API（匿名） | HTTP 401（連線層可通、認證擋匿名） | NOTE |
| 總結 | PASS=0 FAIL=0 NOTE=11；exit 0；ns 自動清理 | — |

**准入層加測（本輪 new）**：建 `t-ee-vap` ns（標籤 `platform.hwyuan.uk/tenant=t-ee`、`tier=shared`），apply privileged pod → **被拒**：

```
The pods "priv-ee" is invalid: ValidatingAdmissionPolicy 'tenant-host-isolation'
with binding 'tenant-host-isolation' denied request:
privileged 只在 kata runtime 或自己租戶的專屬節點允許
```

→ 集群恢復後 VAP 准入隔離仍生效（與 AX 輪結論一致）。測畢刪除 ns。

**與 AX 輪差異**：無实质差异（T1/T2/T3 判定相同）；本輪確認「GNP 機制可行但未部署到測試 ns」的事實——BX/BZ 的 enforcement 驗證不改变 3.1 DoD 連線層差距，1.19a（deny-all GNP 部署）仍为待辦。

## 3. 3.1a 暴露掃描重跑（exposure-scan.sh，新 IP）

- **IP 常量更新**：`hwyuan-operators/tests/exposure-scan.sh` 的 `NODES` 陣列已更新為本輪 4 個新 public IP（含註解記錄舊值作廢與查詢來源）。`SG_ALLOWED_SOURCES`（140.245.120.154）經實測仍正確、未改。`isolation-test.sh` 的 NODE_A/NODE_B 為節點 internal hostname（ip-172-31-38-199／ip-172-31-0-41），重建後未變、無需更新。
- 完整輸出：`hwyuan-operators/tests/logs/exposure-rerun-20261216-152727.txt`。摘要：

```
掃描機出口 IP：140.245.120.154；在 SG 6443/9345 允許清單內：yes
安全關鍵埠檢查：20 項計入判定，FAIL=0，WARN=0，INFO=8
結果：PASS（以本次掃描觀點）
```

36 項掃描（4 節點 × 9 埠）明細要点：

| 埠 | 4 節點實際 | 判定 |
|---|---|---|
| 22 | 全 FILTERED_OR_TIMEOUT | OK（外部不可達） |
| 8443 | 全 FILTERED_OR_TIMEOUT | OK（外部不可達） |
| 6443/9345 | control OPEN（0.18–0.19s）；worker 全 CLOSED_REFUSED | control＝INFO（掃描源在 SG /32 清單，設計允許）；worker＝OK |
| 80/443 | 全 OPEN | INFO（traefik hostPort；**control 本輪亦 OPEN**，AX 輪因 traefik 被逐出為 CLOSED_REFUSED） |
| 30080/30081/30090 | 全 OPEN | OK（demo nginx／whoami／portal frontend NodePort 服務正常） |

## 4. 交付物與檔案變更

| 檔案 | 動作 |
|---|---|
| `hwyuan-operators/tests/exposure-scan.sh` | 更新 `NODES` IP 常量為本輪新 IP（含註解） |
| `hwyuan-operators/tests/logs/isolation-rerun-20261216-152652.txt` | 新增（3.1 完整輸出） |
| `hwyuan-operators/tests/logs/exposure-rerun-20261216-152727.txt` | 新增（3.1a 完整輸出） |
| `docs/ISOLATION-TEST.md` | 新增本輪章節（置頂；舊報告保留為歷史記錄） |
| `docs/EXPOSURE-SCAN.md` | 新增本輪章節（置頂；舊報告保留為歷史記錄） |
| `docs/WORKPKG-EE.md` | 新增（本檔） |

未刪除或搬移任何檔案；未寫入任何金鑰。

## 5. 未解決事項

1. **連線層隔離（3.1 DoD）仍未達成**：需部署 1.19a deny-all GNP 至租戶 ns 後重測。BX/BZ 已證明本集群 GNP enforcement 可行（canal 内嵌 Felix 実作），机制层面無阻礙。
2. **6443/9345「真正外部不可達」未自證**：掃描源出口 IP 在 SG /32 允許清單內，control 節點該兩埠 OPEN 屬設計；完全證明需從清單外 IP（手機熱點等）複掃。
3. **節點 public IP 不穩定**：短時間内已兩輪全數變更（EIP 未固定）。任何硬編碼 IP 的脚本／文件在節點重建後都会失效；正式環境應改用 EIP 或 DNS 記錄，掃描脚本可考慮改為動態查詢（本輪仅更新常量，未改脚本邏輯，超出範圍）。
4. **`kubectl` 節點物件 EXTERNAL-IP 與 AWS 實況不符**（control 顯示舊 EIP 44.247.27.229，AWS 實為 16.147.49.51）：重建後 node 物件位址未更新的可能，不影响本轮结果（扫描以 AWS 查詢值為準且驗證可達），但文檔引用節點外部位址時應以 `aws ec2 describe-instances` 為準。
5. DoD 之 console/admin/NLB/S3 掃描項目因任務 1.5/1.6/1.65 未做而不適用（同 AX 輪）。