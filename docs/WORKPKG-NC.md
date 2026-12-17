# WORKPKG-NC：charts generic-app＋tenant 未完 10 項（1.19–2.19）對照、補缺口

- **日期**：2026-12-16（Asia/Taipei）
- **範圍**：`hwyuan-charts/charts/generic-app/`、`hwyuan-charts/charts/tenant/`＋本檔。未碰 `charts/stack`、`hwyuan-portal`、`STATUS-MATRIX.md`。
- **上游證據**：STATUS-MATRIX 10 列（1.19、1.19a、1.21、1.21a、1.21b、1.22、1.22a、1.23、1.52、2.19）；WORKPKG-BK（16:19，chart 層集群實測）、WORKPKG-LT（IE 6 bug 修正）、WORKPKG-GW（第九版審核）、WORKPKG-AM／ED／EK／FB／GA／GB／GC。
- **DoD 來源**：`plan/docs/tasks.md` 各任務 DoD 原文。

## 一、結論

10 項逐項對照 DoD 與最新 WORKPKG 後：**9 項 chart 層已覆蓋**（缺口全在集群端重測、OCI push、gitops 範圍或環境無節點，非 chart 程式碼缺口），**1 項有 chart 層缺口已修**（2.19 Windows healthcheck wrapper）。本包無集群操作（環境不保證 API 可達），验证以 helm unittest／lint --strict／template 為準。

## 二、逐項判定

| 項 | chart 層判定 | 剩餘缺口（非 chart 範圍） | 建議 |
|---|---|---|---|
| 1.19 tenant chart | 覆蓋：namespace PSA privileged／ResourceQuota／LimitRange（扁平）／NP／GNP／tier 標籤全部就位；unittest 35 過 | GW：修復後「同 ns 互通、DNS、Traefik 入站」集群重測未做 | chart 層**建議升完成**；集群重測屬 1.19 集群端收尾 |
| 1.19a GNP | 覆蓋：deny 169.254.0.0/16＋TCP 25/465/587＋UDP 放大埠、apiGroup 可配置（canal v1）、FB／BZ／GA enforcement 實測通過 | 租戶政策無法覆蓋、真 Calico 叢集、Ingress 方向未測（集群端） | chart 層**建議升完成**；上列三項屬集群端 |
| 1.21 基本資源 | 覆蓋：Deployment／Service／IngressRoute／PDB、enableServiceLinks／automountServiceAccountToken=false、ephemeral-storage 注入、快照測試（deployment_test.yaml.snap 等 5 份） | GW：OCI 重推遭 voc-cancel-cred 阻擋（基建外部因素）；殘留物件清理待 owner 核准 | chart 層**建議升完成**；OCI push 解鎖後可結案 |
| 1.21a values 擴充＋健康檢查 | 覆蓋：BK 真集群逐項實測通過（bk121a／bk121acmd／bk121ahc，含多埠 UDP、無 HEALTHCHECK 不設探針） | 無 | **建議升完成** |
| 1.21b HPA | 覆蓋：autoscaling.enabled 產生 HPA（hpa_test 5 過＋真集群建立成功） | Argo CD ignoreDifferences 屬 hwyuan-gitops 範圍；擴縮端到端待 metrics-server 修復（BK 集群端觀察） | chart 層**建議升完成**；ignoreDifferences 移交 gitops 包 |
| 1.22 持久化與 Job | 覆蓋：IE 實測持久性 4/4（pg／mysql／mariadb／mongo 重啟資料仍在）；BUG-IE-1..4 已由 LT 模板層修復＋回規測試 | LT 未解決 #2：修复後集群端到端重驗未做；jenkins 首啟修復後未集群重驗 | chart 層**建議升完成**；集群重驗建議排下一包 |
| 1.22a cronjob／interactive | 覆蓋：BK 真集群通過（bkcron 排程 tick→Job Complete；bkinteractive exec 餵入回显） | 無（attach 限制為 kubectl 已知行為，非 chart） | **建議升完成** |
| 1.23 dind | 覆蓋：DOCKER_TLS_CERTDIR=""（BUG-IE-5 修復＋回規）、unix socket、不 exposed 2375/2376、linux runtimeClassName | BUG-IE-5 集群重驗（ss -lnt 無 2376）未做；BUG-IE-6 Kata virtiofs 限制需 owner 裁決 | chart 層**建議升完成**；集群重驗＋IE-6 裁決屬後續 |
| 1.52 分佈與搬移 | 覆蓋：BK 真集群通過（3 副本分屬 3 節點、PDB、rebalance 標籤對齊契約、rolling update 0/0 修復實測） | 無 | **建議升完成** |
| 2.19 Windows 模式 | **本包修缺口**（見三）：os.name／RuntimeClass／toleration／不產生 dind 原已覆蓋；healthcheck 在 Windows 下渲染 `/bin/sh -c`（Windows 容器不存在）→ 改 `powershell -Command` | 集群無 Windows 節點，排程不可測（環境因素，承 WORKPKG-H／BK） | chart 層**建議升完成**（含本包修复） |

## 三、本包修改（chart 層缺口：2.19 Windows healthcheck）

- **根因**：`generic-app.probeCommandList`（`templates/_helpers.tpl`）對 `CMD-SHELL` 一律包 `/bin/sh -c`；`os: windows` 時容器內無 `/bin/sh`，探针必失敗，違反 2.19 DoD「健康檢查」。
- **修法**：`os == windows` 時 CMD-SHELL wrapper 改 `powershell -Command`；CMD 模式两种皆直接 exec 不加 wrapper；linux 路徑不變。
- **回規測試**：`tests/windows_test.yaml` ＋2 案例（CMD-SHELL→powershell、CMD→直接 exec），windows suite 9→11。
- **文档同步**：`README.md` healthcheck 節加 wrapper 說明；`VERIFY-UNITTEST.md` 計數 57→59、windows_test 9→11。

## 四、驗證（本包實際執行）

```
helm unittest generic-app     → 16 suites／59 tests／5 snapshots 全 PASS（基線 57＋本包 2）
helm unittest tenant          → 1 suite／35 tests 全 PASS
helm lint --strict 兩 chart   → 0 failed
helm template 5 個 examples   → 全部渲染成功（basic／dind／job／persistent／windows）
linux CMD-SHELL 回归抽查      → 仍渲染 ["/bin/sh","-c",...]（不受影响）
```

## 五、未解決事項（移交）

1. 1.19／1.22／1.23 的集群端重測（同 ns 互通、DNS、Traefik 入站、IE 修復端到端、ss -lnt）需集群可達時排下一包。
2. 1.21 OCI push 仍遭 voc-cancel-cred 阻擋；殘留物件（BL-064）清理待 owner 核准。
3. 1.21b Argo CD `ignoreDifferences` 屬 hwyuan-gitops 範圍，本包未碰。
4. BUG-IE-6（Kata virtiofs socket）需 owner 裁決（LT 未解決 #1）。
5. Chart 版本維持 0.1.0 未 bump（LT 未解決 #4 建議，快照與 OCI tag 策略牽动，留 owner 決定）。