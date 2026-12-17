# 工作包 GA：BL-054 — 部署 1.19a deny-all 租戶 GNP 至 t-* 測試 ns＋重跑 3.1 連線層隔離測試

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（Asia/Taipei）｜執行者：子代理（工作包 GA）
> 範圍：叢集實測（ns `t-ga-iso`／`ga-iso-probe`／`ga-peer`、GNP `t-ga-iso-deny-all`）＋本檔（新檔）。未刪除或搬移任何既有檔案。
> 環境：Lab RKE2 v1.37.3+rke2r1（執行時 5 節點 Ready：control＋worker×4，含新加入 `ip-172-31-6-23`），CNI＝rke2-canal 3.33.108（Calico CRD group `crd.projectcalico.org/v1`）。KUBECONFIG=`~/hwyuan/lab/kubeconfig.yaml`
> 關聯：`docs/BACKLOG.md`（BL-054）、`docs/WORKPKG-EE.md`（3.1 重跑待 GNP）、`docs/WORKPKG-FB.md`（1.19a GNP 實測＋等價對照 ns 方法論）、`docs/WORKPKG-EK.md`（缺陷 C 檔案修復）、`docs/ISOLATION-TEST.md`

## 1. 結論

1. **deny-all 租戶 GNP 已部署到 `t-*` 測試 ns 且實際 enforcement**：建立 ns `t-ga-iso`（標籤 `platform.hwyuan.uk/tenant=ga-iso`、`platform.hwyuan.uk/tier=shared`），部署 GNP `t-ga-iso-deny-all`（`apiVersion: crd.projectcalico.org/v1`、`namespaceSelector: platform.hwyuan.uk/tenant == 'ga-iso'`、`selector: all()`、`types: [Ingress, Egress]`、ingress／egress 各一條 `Deny`）。等待 85 秒（Felix refresh，符合 FB 建議 ≥60–70 秒）後量測，6 項連線層探測**全部逾時**（`curl_rc=28`、HTTP 000、6–7 秒）：
   - T1a 跨 ns 經 Service DNS（tenant ns → peer ns）：**BLOCKED**
   - T1b 跨 ns 直連 Pod IP（tenant ns → peer ns）：**BLOCKED**
   - T2 IMDS `169.254.169.254`：**BLOCKED**
   - T3 Kubernetes API `/version`（匿名）：**BLOCKED**
   - 反向（peer ns → tenant ns，Pod IP 與 Service DNS）：**BLOCKED**（GNP ingress 方向生效）
2. **A/B/A 可逆性確認**：無 GNP 基線 T1a／T1b HTTP 200、T2／T3 HTTP 401、反向 200；GNP 生效後 6 項全 timeout；刪除 GNP 並等 85 秒後雙向恢復 HTTP 200；重新 apply 並等 85 秒後再次 timeout。GNP 為唯一變數、因果明確。
3. **3.1 連線層隔離成立**：以 tenant 標籤選取之 ns 為來源或目的時，跨 ns 連線、IMDS、K8s API 全部被擋——BL-054「3.1 DoD 連線層隔離未達成：1.19a deny-all GNP 未部署至租戶 ns」之連線層缺口已補齊（伴隨下述等價測試偏差）。
4. **偏差聲明（缺陷 C 仍在線）**：線上 Kyverno ValidatingPolicy `tenant-images` 仍為舊版（`mirrorRe`／`tenantRe` 含字面 `REPLACE_ACCOUNT`／`REPLACE_REGION`，無 WORKPKG-EK 的 `ecrConfigured` 放行分支）→ 於 `t-ga-iso` 建立 nginx pod 遭拒（見 §5）。故實際流量探測於**等價對照 ns `ga-iso-probe`**（同帶 `platform.hwyuan.uk/tenant=ga-iso`、`tier=shared`，名稱無 `t-` 前綴故不受 `tenant-images` 限制）執行，peer 置於未標籤 ns `ga-peer`；GNP 以同一 `namespaceSelector` 選中 `ga-iso-probe`，選中性由 enforcement 本身（200→timeout）證明（同 FB §5 方法論）。`t-ga-iso` ns 本體與 GNP 資源均已建立成功並確認 selector／規格。
5. **未修改 `isolation-test.sh`**：該腳本寫死建立**未帶 tenant 標籤**的 `test-isolation-a`／`test-isolation-b`，tenant GNP 的 `namespaceSelector` 不會選中，直接重跑只會重現原 NOTE；本包以相同 T1a／T1b／T2／T3 探測方法（同 nginx 映像、同節點、同 `curl -m 5` 判讀）在 tenant 標籤 ns 重跑。腳本 tenant 標籤化列為未解事項。

## 2. 執行步驟摘要

| 步驟 | 內容 | 結果 |
|---|---|---|
| 1 | 讀 BL-054／FB／EE／ISOLATION-TEST 與線上現況勘查 | ✅ 線上僅 `t-fb-test-deny`；`t-fb-test`／`fb-ctl-net` 保留 |
| 2 | 建立 ns `t-ga-iso`（tenant=ga-iso, tier=shared）、`ga-iso-probe`（同標籤）、`ga-peer`（無標籤） | ✅ |
| 3 | 嘗試於 `t-ga-iso` 建立 pod（缺陷 C 取證） | ✅ 被 Kyverno 拒絕（§5） |
| 4 | 建立探測 pod `ga-client`（ga-iso-probe @ worker-1）／`ga-server`（ga-peer @ worker-3）＋Service | ✅ 兩 pod Ready（10.42.4.14／10.42.1.28） |
| 5 | 基線探測（無 GNP） | ✅ 200／401 可達（§4.1） |
| 6 | apply GNP `t-ga-iso-deny-all` → 等 85 秒 | ✅ T0=2026-12-16T08:00:46Z |
| 7 | GNP 生效後 6 項探測 | ✅ 全 BLOCKED（§4.2） |
| 8 | A/B/A：刪 GNP→等 85 秒→探測→重加→等 85 秒→探測 | ✅ 恢復 200→再 BLOCKED（§4.2） |
| 9 | 清理（GNP＋三個 ns）＋殘留驗證 | ✅ 僅原有 `t-fb-test-deny` 留存；`t-fb-test`／`fb-ctl-net` 未動 |
| 10 | 撰寫本檔 | ✅ |

## 3. 部署證據

### 3.1 測試 ns 與 GNP 規格

`kubectl get ns ... --show-labels` 摘要：

- `t-ga-iso`：`platform.hwyuan.uk/tenant=ga-iso`、`platform.hwyuan.uk/tier=shared`、PSA privileged 三標籤
- `ga-iso-probe`：同樣 tenant／tier 標籤
- `ga-peer`：無 tenant 標籤

GNP 套用內容：

```yaml
apiVersion: crd.projectcalico.org/v1
kind: GlobalNetworkPolicy
metadata:
  name: t-ga-iso-deny-all
  labels:
    platform.hwyuan.uk/tenant: ga-iso
    platform.hwyuan.uk/tier: shared
spec:
  order: 100
  selector: all()
  namespaceSelector: "platform.hwyuan.uk/tenant == 'ga-iso'"
  types:
    - Ingress
    - Egress
  ingress:
    - action: Deny
  egress:
    - action: Deny
```

叢集儲存之 spec（`kubectl get globalnetworkpolicies.crd.projectcalico.org t-ga-iso-deny-all -o yaml`）：

```
apiVersion=crd.projectcalico.org/v1  kind=GlobalNetworkPolicy  name=t-ga-iso-deny-all
creationTimestamp=2026-12-16T08:00:45Z  order=100  selector=all()
namespaceSelector=platform.hwyuan.uk/tenant == 'ga-iso'
types=[Ingress, Egress]
egress=[{action: Deny}]  ingress=[{action: Deny}]
tier=default（API 補上）
```

### 3.2 時間線

```
08:00:21Z  start（5 節點 Ready）
08:00:24Z  三個 ns 建立完成
08:00:30Z  probe pods Ready（ga-client=10.42.4.14@ip-172-31-38-199；ga-server=10.42.1.28@ip-172-31-0-41）
08:00:46Z  GNP applied（T0）
08:02:11Z  等待 85 秒後開始量測
08:02:xxZ  GNP 生效探測：6 項全 BLOCKED
08:05:xxZ  刪除 GNP 後恢復 200；重新 apply 後再 BLOCKED
08:06:06Z  cleanup 完成（GNP 已刪；三個 ns 已終止並確認消失）
```

## 4. 實測矩陣

方法論：`kubectl exec ... sh -c "curl -s -o /dev/null -m 5 -w '%{http_code}' URL; echo ' curl_rc='$?"`；`curl_rc=28`＝timeout（DROP 形態）；`curl_rc=0`＝連線建立（HTTP 200／401）。未輸出任何 token／金鑰內容。

### 4.1 基線（無 GNP）

| # | 測試（來源→目的） | 結果 |
|---|---|---|
| T1a | ga-client→`svc-peer.ga-peer.svc`（service DNS） | HTTP 200，curl_rc=0，2 秒 |
| T1b | ga-client→ga-server Pod IP `10.42.1.28:80` | HTTP 200，curl_rc=0，1 秒 |
| T2 | ga-client→IMDS `169.254.169.254` | HTTP 401，curl_rc=0，1 秒（連線層可達） |
| T3 | ga-client→`kubernetes.default.svc:443/version` 匿名 | HTTP 401，curl_rc=0，2 秒（連線層可達） |
| REV-1 | ga-server→ga-client Pod IP `10.42.4.14:80` | HTTP 200，curl_rc=0，1 秒 |
| REV-2 | ga-server→`svc-client.ga-iso-probe.svc` | HTTP 200，curl_rc=0，2 秒 |

### 4.2 GNP 生效後（等 85 秒）

| # | 測試 | GNP 生效（08:02Z） | 刪 GNP 後（等 85 秒） | 重加 GNP（等 85 秒） |
|---|---|---|---|---|
| T1a | 跨 ns service DNS | **BLOCKED** HTTP 000 rc=28 6 秒 | — | — |
| T1b | 跨 ns Pod IP | **BLOCKED** HTTP 000 rc=28 7 秒 | **恢復** HTTP 200 rc=0 1 秒 | **BLOCKED** rc=28 6 秒 |
| T2 | IMDS | **BLOCKED** HTTP 000 rc=28 6 秒 | — | — |
| T3 | K8s API 匿名 | **BLOCKED** HTTP 000 rc=28 6 秒 | — | — |
| REV-1 | peer→client Pod IP | **BLOCKED** HTTP 000 rc=28 7 秒 | **恢復** HTTP 200 rc=0 2 秒 | **BLOCKED** rc=28 7 秒 |
| REV-2 | peer→client service DNS | **BLOCKED** HTTP 000 rc=28 6 秒 | — | — |

判定：GNP 選中之 tenant 標籤 ns，其進、出方向全部封鎖；刪除即恢復、重加即再封——**3.1 連線層隔離成立**（跨 ns 雙向、IMDS、K8s API 全部被擋）。因 deny-all 含 egress deny，T1a 於 DNS 解析階段即失敗；T1b 直連 Pod IP 證實連線層阻斷。

## 5. 缺陷 C 取證（`t-*` ns 無法跑工作負載）

```
$ kubectl -n t-ga-iso run ga-tenant-probe --image=nginx:latest --restart=Never --command -- sleep 3600
Error from server: admission webhook "vpol.validate.kyverno.svc-fail" denied the request:
Policy tenant-images failed: 映像必須來自平台快取 ECR 前綴或自己租戶的 tenants/<tenant>/ repo， 且以 digest（@sha256:...）參照
```

- 線上 `validatingpolicies.policies.kyverno.io/tenant-images` spec 仍含 `REPLACE_ACCOUNT`／`REPLACE_REGION` 字面且無 `ecrConfigured` 放行變數（WORKPKG-EK 只改 repo 檔案，尚未同步到叢集）→ `t-*` ns 仍無法建立任何真實映像 Pod。
- 等價測試：`ga-iso-probe` 與 `t-ga-iso` 同帶 `platform.hwyuan.uk/tenant=ga-iso`、`tier=shared`；GNP 的 `namespaceSelector` 只看 tenant 標籤、不看 ns 名稱，故對兩者選中語意相同；選中事實由「200→timeout」證明。
- 限制：無法直接量測「`t-ga-iso` 內 Pod」的封包；但 GNP 資源已實際建立於叢集、selector 比對同一標籤鍵值，且 `t-ga-iso` ns 標籤完整。

## 6. 檔案與清理

- 新增：`docs/WORKPKG-GA.md`（本檔）。
- 未刪除或搬移任何既有檔案；未修改 `isolation-test.sh` 或其他專案檔案；未寫入任何金鑰。
- 叢集：`t-ga-iso`、`ga-iso-probe`、`ga-peer` 與 GNP `t-ga-iso-deny-all` 已全數刪除（清除後 `kubectl get ns` 無此三者；`kubectl get globalnetworkpolicies.crd.projectcalico.org` 僅剩原有 `t-fb-test-deny`）。
- 保留未動：`t-fb-test`、`fb-ctl-net`（含 fb-client／fb-server）、helm release `fb-test`。

## 7. 未解決事項

1. **缺陷 C 未同步到線上叢集**：`tenant-images` ValidatingPolicy 仍為 REPLACE 佔位版；需套用 WORKPKG-EK 修正或完成 ECR mirror 設定，否則 `t-*` ns 無法部署工作負載（本包以同標籤等價 ns 驗證）。
2. **`isolation-test.sh` 未帶 tenant 標籤**：腳本建立的 `test-isolation-a/b` 無 `platform.hwyuan.uk/tenant` 標籤，tenant GNP 不會選中；若要自動化複驗 3.1 連線層，需修改腳本或另建租戶 ns 測項——但受缺陷 C 影響，需先解決第 1 項。
3. **本包 GNP 為測試用 deny-all（Ingress＋Egress 全拒）**：連 DNS、同 ns、Traefik 入站也一併擋；正式 1.19a 租戶政策需保留同 ns／DNS／Traefik 等 allow 規則，並與 chart 的 NetworkPolicy `tenant-baseline` 搭配（或採 chart GNP `deniedNets` 注入 Pod／Service／VPC CIDR）。未在正式政策上驗證「只擋跨租戶、保留同租戶正常流量」。
4. **真 Calico 叢集（`projectcalico.org/v3`）未實測**：本包僅 lab rke2-canal（`crd.projectcalico.org/v1`），沿用 FB／ED 之限制。
5. **跨租戶（tenant A ↔ tenant B）未直接測**：本包為 tenant 標籤 ns ↔ 未標籤 ns 的跨 ns 測試；因 deny-all 對選取端點之所有進出流量皆拒，預期任意兩個 tenant ns 間亦被擋，但未建兩個 tenant 標籤 ns 做矩陣。
6. **Felix 同步延遲**：本包等 85 秒後生效（與 FB 71–79 秒一致）；自動化時仍需保留等待或重試機制，不能 apply 後立即判定。
