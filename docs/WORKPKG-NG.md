# WORKPKG-NG：1.58／1.61 stack chart 唯讀稽核（2026-12-16）

> 工作包 NG。範圍：**唯讀稽核**——因 IQ 正在改 `hwyuan-charts/charts/stack`（1.59／1.60／1.64；`templates/deployment.yaml`、`_helpers.tpl` mtime 18:30，稽核時點 18:33），本包**未修改任何 chart 檔**，只寫本檔。未改 `STATUS-MATRIX.md`。
> 方法：讀 `STATUS-MATRIX.md` 1.58／1.61 兩列＋`charts/STATUS-tenant-stack.md`＋`docs/WORKPKG-{G,AW,AN,BK,HA,IE,LB,LX,AD}.md`，逐條 DoD 對現況；並重跑唯讀驗證（helm lint／template／unittest）確認 chart 現況。

## 一、1.58 stack chart 與部署順序 — 逐條 DoD

DoD 原文：generic-app 拆出可重用的範本；stack chart 逐服務產生資源與同名 headless Service；depends_on 轉成 sync wave（循環依賴被拒）與等待依賴的 initContainer；service_completed_successfully 依賴轉成 Job；Argo CD 依 wave 部署，前一個 wave 未 Healthy 時不部署下一個。

| DoD 條目 | 判定 | 已覆蓋證據（引 WORKPKG） | 仍缺 |
|---|---|---|---|
| generic-app 拆出可重用的範本 | ❌ 未做（偏離未解） | WORKPKG-G 記載偏離：stack 自帶 Deployment/Service/PVC 等價實作，未共用 generic-app 範本；`STATUS-tenant-stack.md` 未解決事項 #1 待主代理裁決 | generic-app 已完成（WORKPKG-IE：12 templates、type: application），但**未改成 library chart／子 chart 供 stack 复用**；stack `Chart.yaml` 無 dependencies。需主代理裁決後由可改 chart 的包處理 |
| 逐服務產生資源＋同名 headless Service | ✅ 已覆蓋 | WORKPKG-G（chart 層）、WORKPKG-AW／BK（集群實測：db/seeder/web 三 headless CLUSTER-IP None）；`templates/service.yaml` `clusterIP: None` 現存 | 無 |
| depends_on → sync wave | ✅ 已覆蓋 | WORKPKG-G（`stack.wave` 拓撲計算，unittest）、WORKPKG-AW／BK（集群實測 wave 1→2→3 依序部署）；`_helpers.tpl` `stack.wave` 現存 | 無 |
| 循環依賴被拒 | ✅ 已覆蓋 | WORKPKG-G／AW／BK（`examples/cycle.yaml` exit 1）、WORKPKG-HA（QA 重跑 rc=1）；**本包 18:33 重跑確認**：`helm template` cycle rc=1、訊息「偵測到循環依賴（服務 "web"）」 | 無 |
| 等待依賴的 initContainer | ✅ 已覆蓋 | WORKPKG-G（wait-for-deps nc/nslookup 探測）、WORKPKG-AW／BK（集群實測 `until nc -z` 等待生效） | `dependencyWait.image` 預設仍為佔位 `platform-helpers/wait-toolbox:latest`（WORKPKG-G 移交、AW 問題 C：集群以 busybox 覆寫驗證）——production 需換平台 ECR digest 映像，**未解** |
| service_completed_successfully → Job | ✅ 已覆蓋 | WORKPKG-G（`stack.isJob` 自動偵測→`job.yaml`）、WORKPKG-AW／BK（集群實測 seeder Job SuccessCriteriaMet／Pod Completed） | 無 |
| Argo CD 依 wave 部署，前 wave 未 Healthy 不部署下一 wave | ⚠️ 部分 | chart 側 `argocd.argoproj.io/sync-wave` 注解已产生（Deployment/Job wave N、Service wave 1）；WORKPKG-BK 未解事項 #5：集群有 Argo CD CRD 但無 Application，wave 門控行為未實測；WORKPKG-LX 未解事項 #3 同 | **Argo CD 實際 wave 門控集群實測**（需 git repo 來源之 Application；hwyuan-charts 非 git repo）——1.58 唯一未閉環項 |

**1.58 小结：7 條中 5 條已覆蓋、1 條偏離未解（generic-app 共用範本）、1 條集群未實測（Argo CD wave 門控）＋dependencyWait 佔位映像。**

## 二、1.61 堆疊 namespace 與配額 — 逐條 DoD

DoD 原文：t-<用戶>--<堆疊> namespace 帶租戶標籤；所有准入政策與預設網路政策照常生效；每個 namespace 有 ResourceQuota，portal-api 檢查租戶總量；每個堆疊最多 10 個服務 [待確認]。

| DoD 條目 | 判定 | 已覆蓋證據（引 WORKPKG） | 仍缺 |
|---|---|---|---|
| t-<租戶>--<堆疊> namespace＋租戶標籤 | ✅ 已覆蓋 | WORKPKG-G（`stack.nsName` helper＝`t-<tenant>--<stack>`＋`platform.hwyuan.uk/tenant` 標籤）、WORKPKG-AW（集群實測 ns 带 PSA 三級標籤）；`templates/namespace.yaml` 現存 | 無（AW 因 VAP placeholder 当时需移除標籤安裝；VAP 佔位字已由 WORKPKG-LB 回填真實 ECR host 並實測 enforcement，此障碍已除） |
| 准入政策與預設網路政策照常生效 | ⚠️ 部分 | chart 側：ns 带租戶標籤→Kyverno／VAP／Calico GNP 选择器命中（`STATUS-tenant-stack.md` 1.61）；基准 NetworkPolicy＋PSA 自带（G）。政策本身生效已他包實測：WORKPKG-HN（tenant GNP enforcement A/B 實測）、WORKPKG-LB（tenant-image-source VAP enforcement 9 情境） | **stack ns 带租戶標籤＋真實 ECR digest 映像的端到端集群實測**：AW 当时因 VAP placeholder 只能移除標籤安裝；examples 的佔位 digest（123456789012…）在 LB 後的 VAP 下會被拒。需一個「stack chart 全資源在租戶標籤 ns 下被准入政策接受／不合規被拒」的實測 |
| 每個 namespace 有 ResourceQuota | ✅ 已覆蓋（chart 層＋enforcement） | WORKPKG-G／AN（`resourcequota.yaml`，hard 全由 values 注入、chart 不寫死）、WORKPKG-AW（集群實測：未声明 resources 的 pod 被 quota 拒、計數正常）、`stack_an_test.yaml`（quota 數值由 values 控制） | 數值為【推定】佔位，**由 portal-api 依方案注入（1.53）未做**——見下條 |
| portal-api 檢查租戶總量 | ❌ 未做 | WORKPKG-AN 明示：租戶總量檢查屬 portal-api（1.53），chart 只負責單堆疊配額；STATUS-MATRIX 1.61 列「portal-api 租戶總量檢查未做」 | **本包現況查證**：`hwyuan-portal/backend/app/routers/stacks.py` 的 `_validate_services` 只查名稱重複與 depends_on 存在性，**無租戶總量／stack 數／配額檢查**；`quotas.py` 只有映像／卷大小檢查（`check_image_size`／`check_volume_size`），無 stack 部署前總量驗証。屬 1.53／1.62（MU／NF 包範圍），非 chart 缺陷 |
| 每個堆疊最多 10 個服務 [待確認] | ✅ 已覆蓋（chart 層） | WORKPKG-G／AN（`maxServices: 10`，超過 fail）、WORKPKG-AW（集群端 11 服務 helm template exit 1：「11 個服務超過上限 maxServices=10」）、`stack_test.yaml` 覆蓋 | `10` 是否為最終決策值仍標 **[待確認]**（tasks.md／architecture.md，WORKPKG-AN 未解事項 #7）——屬 owner 裁決，非工程缺口 |

**1.61 小结：5 條中 3 條已覆蓋、1 條部分（准入政策端到端集群實測）、1 條未做（portal-api 租戶總量檢查，属 1.53）。**

## 三、本包重跑的唯讀驗證（18:33，chart 現況含 IQ 進行中改動）

| 指令 | 結果 |
|---|---|
| `helm lint charts/stack` | 0 failed（仅 icon INFO） |
| `helm template s-demo -f examples/default.yaml` | exit 0 |
| `helm template s-cycle -f examples/cycle.yaml` | exit 1（循環依賴負例如預期） |
| `helm unittest charts/stack` | **32 passed／32 total**（stack_test 14＋stack_an_test 7＋stack_bd_test 5＋stack_iq_test 6；IQ 之 1.59 dind／volume-seed 測試已入且全過） |

## 四、移交與建議（本包不改，僅記錄）

1. **建議升「完成（chart 層）」但保留兩項集群尾跡**：1.58／1.61 的 chart 層 DoD 已全部有 WORKPKG 證據＋本包重跑確認；STATUS-MATRIX 若要升等，應註明残留：①Argo CD wave 門控未集群實測（BK#5／LX#3）；②generic-app 共用範本偏離待主代理裁決（G／STATUS-tenant-stack #1）；③portal-api 租戶總量檢查未做（属 1.53）；④dependencyWait.image 佔位（AW 問題 C）；⑤准入政策端到端（租戶標籤＋真實 ECR digest）未實測（LB 後新情境）。
2. **IQ 完成後**（stack chart 解凍）：上述 ①④⑤ 與 library chart 改造方可由可改 chart 的包（MQ／NC 範疇）處理；本包全程唯讀。
3. `traefikNamespaces` 預設 `[traefik]` 與集群實際（kube-system，WORKPKG-G 移交項）仍未回補 values——属 chart 預設值修正，留待 IQ 後。

## 五、限制遵守

- 未修改／刪除／搬移任何 chart 檔或 `STATUS-MATRIX.md`；僅新增本檔。
- 未呼叫集群（AKS／RKE2 API 未動）；驗證全為本機 helm 唯讀指令。
- 未寫入任何金鑰；same-step 失敗未超過 3 次（無失敗）。
