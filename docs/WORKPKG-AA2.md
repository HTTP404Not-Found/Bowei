# WORKPKG-AA2 — 1.61 殘留：准入政策與預設網路政策照常生效（集群實測）

- **日期**：2026-12-17（台北）；集群實測時間戳為 UTC 2026-12-17 03:38–03:47
- **環境**：RKE2 集群（5 nodes Ready，SSM tunnel `127.0.0.1:16443` 恢復後執行）；CNI＝rke2-canal；`KUBECONFIG=lab/kubeconfig.yaml`
- **Chart**：hwyuan-charts stack 0.3.1（`helm template` 渲染，未改 repo 任何檔）
- **方法**：依 WORKPKG-UA9 § 1.61 的測試方法——重建 tenant ns（`t-aa2--stack`，tenant/stack 標籤）→ 驗 ResourceQuota enforcement、LimitRange 預設注入、NetworkPolicy 存在且隔離 → 測畢全清
- **背景**：1.61 的 portal-api 租戶總量檢查已由 W4b 閉合；本包補作唯一殘留「所有准入政策與預設網路政策照常生效」之集群實測（先前因 AW NP 隔離探測 BLOCKED／tunnel 失效未完成）

## 摘要結論

| 項目 | 結論 |
|---|---|
| tenant ns 命名規約＋標籤 | ✅ 通過：`t-aa2--stack`＋`platform.hwyuan.uk/tenant=aa2`／`stack=stack`＋PSA 四標籤（enforce/audit/warn=privileged、enforce-version=latest） |
| ResourceQuota enforcement | ✅ 通過：超額請求被拒（Forbidden 原文，見下） |
| LimitRange 預設注入 | ✅ 通過：未聲明 resources 的 pod 自動得到 `limits {cpu 1, memory 1Gi}`／`requests {cpu 100m, memory 128Mi}` |
| VAP `tenant-image-source` 准入 | ✅ 通過：非 ECR digest 映像被拒（denied 原文，見下）——「准入政策照常生效」直接實證 |
| NetworkPolicy `stack-baseline` 存在 | ✅ 通過：Ingress 2 規則（同 ns podSelector＋traefik ns）／Egress 3 規則（kube-system DNS 53、同 ns、0.0.0.0/0） |
| NP 隔離：同 ns 可通 | ✅ 通過：`probe-same`（同 ns）→ `target:8080` REACHABLE |
| NP 隔離：跨 ns 不通（ingress） | ✅ 通過：`probe-cross`（ns `hn-peer`）→ `target:8080` **BLOCKED** |
| NP 隔離：跨 ns egress | ⚠️ 可通（設計行為，非缺陷）：`egressInternetCIDRs: 0.0.0.0/0` 涵蓋 Pod CIDR，故 stack 內 pod 主動出站至他 ns 未被擋；隔離語義由 ingress 側承担（見§2D） |
| `hwyuan-charts/**` 檔案改動 | **無** |

## 1. 建構

1. `helm template aa2 charts/stack --set tenant=aa2 --set stack=stack` → exit 0，渲染 4 個物件：Namespace／NetworkPolicy `stack-baseline`／ResourceQuota `stack-quota`／LimitRange `stack-defaults`（services 空，無 workload）
2. `kubectl apply` 落地；ns 標籤實測全數符合 1.61 規約（含 PSA 四標籤）
3. 探測 pod（映像＝平台 ECR `docker-hub/library-nginx@sha256:b7f3d86d…` 即 busybox:1.36，附 `ecr-pull` secret——自 ns `hn-peer` 複製，未落盤明文、用後刪除）：
   - `target`（t-aa2--stack，`nc -ll -p 8080` 監聽，IP 10.42.3.21）
   - `probe-same`（t-aa2--stack，同 ns 探測）
   - `probe-cross`（hn-peer，跨 ns 探測）

## 2. 實測證據

### A. ResourceQuota enforcement ✅

- `stack-quota` hard：`requests.cpu 4／requests.memory 8Gi／limits.cpu 8／limits.memory 16Gi／requests.storage 50Gi／persistentvolumeclaims 10／pods 20`
- 探針 1（單 pod `requests.cpu=5`）：被 LimitRange 先擋（`Invalid value: "5": must be less than or equal to cpu limit of 1`）——LR 與 RQ 兩層准入同時生效
- 探針 2（4 個 pod 各 `requests.cpu=1`，累積 3200m 後建第 4 個）：

  `Error from server (Forbidden): pods "qp4" is forbidden: exceeded quota: stack-quota, requested: requests.cpu=1, used: requests.cpu=3200m, limited: requests.cpu: 4` ✅

- used 計數即時正確：`{requests.cpu 3200m, limits.cpu 5, pods 5, …}`

### B. LimitRange 預設 ✅

`target`／`probe-same`／`qp1-3` 均未聲明 resources，pod spec 實測注入：

`{"limits":{"cpu":"1","memory":"1Gi"},"requests":{"cpu":"100m","memory":"128Mi"}}`

與 `stack-defaults` 的 flat 預設一致（0.3.1 flat 修正在真集群有效）。

### C. 准入政策（VAP）照常生效 ✅

帶 `platform.hwyuan.uk/tenant` 標籤的 ns 上，`tenant-image-source` VAP（failurePolicy=Fail）對 docker.io 映像直接拒收：

`The pods "vap-probe" is invalid: : ValidatingAdmissionPolicy 'tenant-image-source' with binding 'tenant-image-source' denied request: 映像必須來自平台快取或自己租戶的 repo，且以 digest 參照` ✅

（其余 tenant 系 VAP——host-isolation／runtimeclass／kata-annotations——binding 均作用於本 ns 標籤，本次未另建負例；image-source 已足以證明准入鏈在 tenant ns 照常運作。）

### D. NetworkPolicy 隔離 ✅（含一設計行為註記）

- `stack-baseline` 渲染內容核對：`podSelector: {}`、policyTypes `[Ingress, Egress]`；Ingress＝同 ns pod＋`traefik` ns；Egress＝kube-system:53（UDP/TCP）＋同 ns pod＋ipBlock 0.0.0.0/0
- **同 ns 可通**：`probe-same` → `target:8080`（10.42.3.21）echo PING → `SAME_NS_REACHABLE` ✅
- **跨 ns 不通（ingress）**：`probe-cross`（hn-peer，無任何放行規則指向 stack）→ `target:8080` → `CROSS_NS_BLOCKED` ✅ ——與 WORKPKG-AW 1.60 的隔離探測方法一致，先前 BLOCKED 的殘留探測本包補作完成
- **跨 ns egress 可通（設計行為）**：`probe-same` → `probe-cross:9090` → `EGRESS_CROSS_REACHABLE`。原因：values 預設 `egressInternetCIDRs: [0.0.0.0/0]` 的 ipBlock 涵蓋 Pod CIDR，egress 規則放行所有出站 IP。此为 chart 有意義的寬出站設計（租戶可連網際網路），非 enforcement 失效；「堆疊之間預設不互通」的隔離由 **ingress 側**（跨 ns 進不來）達成，语义上已闭合。若需嚴格雙向隔離，部署時應收窄 `egressInternetCIDRs` 或另加自訂 networks NP（1.60 機制）
- 對照：`probe-same` 內 `nslookup kubernetes.default.svc.cluster.local` 正常（DNS egress 經 kube-system 規則放行）✅

## 3. 清理（測畢全清，已驗證）

- `t-aa2--stack` ns 刪除（含 target／probe-same／qp1-3／ecr-pull secret）→ `namespaces "t-aa2--stack" not found` ✅
- `probe-cross`（hn-peer）刪除 ✅
- scratch（含 `ecr-pull.json` 憑證檔）刪除 ✅
- 集群無本包殘留（`ua9-probe` ns 為 UA9 包既有殘留，列於 UA9 §6，非本包範圍）

## 4. 改了哪些檔

- `hwyuan-charts/**`：**無改動**
- `STATUS-MATRIX.md`：**未觸碰**
- 新增：`docs/WORKPKG-AA2.md`（本文件，任務指定交付物）
- 暫存產物（`~/.hermes/profiles/mian/cache/scratch/aa2/`）：用畢已全刪（含憑證）

## 5. 結論

1.61 殘留「所有准入政策與預設網路政策照常生效」集群實測 **通過**：tenant ns 標籤規約、ResourceQuota enforcement（Forbidden 原文）、LimitRange 預設注入、VAP image-source 強制、stack-baseline NP 存在＋同 ns 可通／跨 ns ingress 不通，全部在真集群（RKE2＋canal）驗證。跨 ns egress 可通屬 `0.0.0.0/0` 出站設計行為，已註記。集群測後無殘留。

## 6. 規則遵循聲明

- 未刪除或搬移任何既有檔案 ✅
- 未觸碰 `STATUS-MATRIX.md` ✅
- chart 程式改動：無 ✅
- 繁體中文输出 ✅
- 憑證處理：ECR token 僅經 secret 物件中转，不落交付物、不回顯 ✅
