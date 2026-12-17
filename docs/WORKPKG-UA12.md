# WORKPKG-UA12 — docs/phase3 測試 7 項補做包（3.1／3.1a／3.2／3.3／3.4／3.7／3.12）

- **日期**：2026-12-17（Asia/Taipei；叢集侧證據時間戳為 2026-12-16 UTC 夜間）
- **範圍**：`docs/phase3/**`、`docs/pentest/**`、本檔；**未改** `STATUS-MATRIX.md`；**未刪未搬檔**
- **環境**：`KUBECONFIG=lab/kubeconfig.yaml`（SSM 隧道 `127.0.0.1:16443`）；掃描機 140.245.120.154
- **模型呼叫預算**：本包約 45／100 次

## 0. 環境事件（先讀）

2026-12-16 21:0xZ 起：Lab AWS 憑據撤銷（IAM policy `voc-cancel-cred` explicit deny，含 `ec2:DescribeInstances`、`ssm:StartSession`、`ssm:DescribeInstanceInformation`），SSM 隧道中斷且 3 次重建失敗（`restart` → explicit deny；`awslab-sync` 刷新憑據＋`restart` → 仍 403 Forbidden；診斷確認 deny 來源）；其後執行個體停止（NodePort 30080 連線逾時、`console.hwyuan.uk` 502、k6 全請求 timeout；出站網路正常）。**本包所有叢集侧證據皆取得於 21:06Z 之前**，各節已標時間戳；終止後無可比事項一律標「待處理」。

## 1. 逐項補做結果

### 3.1 隔離自動化測試 — 維持「部分」（GNP-enforced 重測半完成、探針測試組待處理）

**已完成**：

- `isolation-test.sh` 重跑（2026-12-17，第二次）：exit 0，`PASS=*** FAIL=0 NOTE=10`。逐項：T1a 跨 ns service DNS **被擋**（HTTP 000／curl exit 6）；T1b 跨 ns 直連 pod IP 200（NOTE：測試 ns 無租戶標籤，GNP 不適用——預期行為）；T2a IMDS 401 可達（NOTE：腳本舊假設「1.19a 未部署」已過時——GNP 實已部署）；T3 API 匿名 401；6 項未測（腳本假設 Kyverno／VAP 未部署——實查集群有 8 條叢集級 VAP，`namespaceSelector` 全空）；CI 每日執行未做（workflows 未推送）。
- **tenant chart＋Calico GNP 部署實測**：`helm install ua12t hwyuan-charts/charts/tenant --set tenant=ua12 --set calicoGlobalPolicy.apiGroup=crd.projectcalico.org/v1 --set calicoGlobalPolicy.deniedNets[0..3]=169.254.0.0/16,10.42.0.0/16,10.43.0.0/16,172.31.0.0/16` → `REVISION: 1`／`Install complete`。ns `t-ua12` 標籤 `platform.hwyuan.uk/tenant=ua12`；GNP `t-ua12-deny`（order 100）spec 實證：nsSelector 租戶匹配、Ingress Allow traefik＋own-tenant、Egress 含 **Deny 169.254／10.42／10.43／172.31 網段且排在 internet Allow 之前** → 政策側就緒、canal apiGroup 注入正確、優先序正確。

**待處理（憑據撤銷）**：

- `t-ua12` 內探針 Pod 實測電台（IMDS／172.31.0.0/16／podCIDR／跨 ns 阻擋）＋ VAP admission 負向測試（hostPath／非 ECR 映像／privileged）——環境恢復後重跑。
- **殘留清理待處理**：`helm uninstall ua12t`＋`kubectl delete ns t-ua12`（GNP `t-ua12-deny`、NP `tenant-baseline` 隨 ns 刪除）。探針 Pod 未及建立（apply 時隧道已斷），無其他殘留。

### 3.1a 外部暴露掃描 — 複掃完成（鄰升候選）

- `exposure_probe.sh` 更新（NODES 換 2026-12-17 權威 5 IP 含 worker-kvm、`6443` expect 改「封鎖」、基線補 30082）＋ `run_all.sh --with-exposure` 複掃：22／8443／**6443 CLOSED 5/5**；9345 僅掃描機 OPEN（control，SG 允許清單 140.245.120.154/32）、worker CLOSED；80／443 → 404（Traefik）；30080／30081／30090 OPEN 200 5/5。
- **舊缺口解除**：6443 已由 SG 層移除（原 E3「control OPEN、待清單外複掃」不再適用）；9345 清單外複掃仍待 CI 生效。
- E5／E6 發現仍在（nginx 預設頁、whoami 公開暴露）——歸 3.2／pentest 發現追蹤。

### 3.2 滲透測試 — 修完後重測完成（高風險重驗 PASS），維持「部分」

- `run_all.sh --with-exposure` 全套 **exit 0**：S `PASS=7／FAIL=0／ERROR=0／FINDING=3`、N `PASS=10／FAIL=0／ERROR=0`、A `PASS=9／FAIL=0／ERROR=0／FINDING=1`（原表 S 6P／4F、A 8P／2F，F＝FAIL）。
- **S7-1（高）DO 修復重驗 PASS**：importer `assert_public_host` 拒絕 IMDS `169.254.169.254`。
- **A9／JG-01（高）MD 修復重驗 PASS**：偽造 XFF 未繞過限流，實測 `[200,200,200,429,429,429,429]`。
- 探測腳本 assertion 同步（`test_ssrf.py` s7()、`exposure_probe.sh`）——RESULTS.md 尾註移交事項完成。
- 仍未達：外部第三人滲透測試未執行、JG-03（低）待確認 → 維持「部分」（與 pentest-scope §9 一致）。

### 3.3 映像相容性 — 現況復確認，維持「部分」

- `img-compat` 5 pod（busybox:1.36／memcached:1.6-alpine／mongo:7／postgres:16-alpine／redis:7-alpine）全 Running 復確認。
- 重啟根因判明：busybox exit 0「Completed」正常；其餘 exit 255／"Unknown" @17:11:09Z 與 traefik 重啟同時戳 → **節點級事件**（DiskPressure 解除時間線），非映像不相容。
- `kw_results.jsonl` 未於本機找到；`crane` 未安裝 → 1.2-C 100/100 引用 image-compat-plan §5 記錄，未重跑。
- DoD 殘餘缺口未變（部署抽樣成功率、R4 自架 registry、R5 僅 describe）。

### 3.4 特殊映像 — jenkins 持久化叢集復驗完成（§5 所差 1 項已補；鄰升候選）

證據七項（詳 `image-compat-plan.md` §6）：①helm 部署成功（第一次遭孤立 ALB webhook 擋、卸載重裝後成功——間歇性）；②seed initContainer exit 0；③Ready＋`/login` 200；④`uid=1000(jenkins)`；⑤**marker 跨 pod 重啟保留**（`MARKER-SURVIVED`）；⑥**BUG-IE-5 復驗 PASS**（`NO-2376-LISTEN`）；⑦資源全清理（release＋PVC＋ns）。
殘餘：BUG-IE-6（Kata dind socket）未解（集群無 kata RuntimeClass）；G2 GPU 不可測。

### 3.7 壓力測試 — 標「待處理」（4 次 k6 嘗試失敗；詳 stress-test-plan §8）

根因链：arm64 宿主＋amd64 k6（qemu `lfstack.push` 崩潰）→ 映像名筆誤 → `k6/net` 不相容 v2.4.0（exit 107）→ 掛載目錄 700 permission denied → **Lab 終止、壓測標的消失**（全請求 timeout）。
Lab 終止前取得之擴容鏈路證據：HPA 實測生效（whoami 4→5→4→2，`All metrics below target`）；whoami 已補 `cpu 100m` request（舊 `FailedGetResourceMetric` 解除）；CA 已部署但 ASG＝0、attestor 未部署 → 擴縮链仍不可測。重跑路徑已寫入 §8（stub 副本 `/tmp/ua12-k6/`＋755 掛載＋HTTP 模式）。

### 3.12 上線檢查 — 抽查複驗（2026-12-16 20:51Z），維持「部分」

- monitoring 10 pods Running；Velero `daily-backup` Enabled `0 3 * * *`＋2 份 backup；SNS→SQS 已確認、email PendingConfirmation；RDS `hwyuan-portal-db`；console 200（HTTP/2、TLS 至 2027-07-02）；NodePort 30080／30090 公網 200（詳 `launch-checklist.md` §8）。
- 法務 4 項全 ❌ 未變；「31 項全部 ✅」未達（JK 基準 7✅／12🟡／12❌）→ **不得簽署正式對外開放**。
- 21:0xZ 後 Lab 終止（console 502）——抽查結果一律以 20:51Z 為準。

## 2. 修改檔案清單

| 檔案 | 修改 |
|---|---|
| `docs/pentest/test_ssrf.py` | `s7()` assertion 同步 DO 修復（S7-1 改「必須拒絕＝修復重驗」）；重測 exit 0 |
| `docs/pentest/exposure_probe.sh` | NODES 權威 5 IP；`6443` expect＝封鎖；基線補 30082 |
| `docs/pentest/RESULTS.md` | 追加 UA12 重測節（S／A／N／E＋發現狀態表＋腳本修正＋DoD）＋尾註移交完成註記 |
| `docs/phase3/pentest-scope.md` | 追加 §10（重測結果＋環境事件＋DoD 判定） |
| `docs/phase3/image-compat-plan.md` | 追加 §6（3.4 jenkins 復驗七證據＋3.3 復確認＋環境事件） |
| `docs/phase3/stress-test-plan.md` | 追加 §8（4 次 k6 嘗試記錄＋待處理判定＋重跑路徑＋HPA 證據） |
| `docs/phase3/launch-checklist.md` | 插入 §8（UA12 抽查複驗表，簽署節前） |
| `docs/WORKPKG-UA12.md` | 本檔（新建） |

未動：`STATUS-MATRIX.md`、`hwyuan-operators/**`、`hwyuan-charts/**`、`docs/ISOLATION-TEST.md`、`docs/EXPOSURE-SCAN.md`（範圍外）。

## 3. 待處理清單（移交後續工作包）

1. **3.1 探針測試組＋VAP 負向測試**（`t-ua12` GNP-enforced 實測）＋殘留清理：`helm uninstall ua12t`、`kubectl delete ns t-ua12`。
2. **3.7 k6 壓測**：標的恢復後依 `stress-test-plan.md` §8 重跑路徑執行。
3. **E5／E6／E7 回應標頭複採**：Lab 恢復後。
4. **孤立 ALB webhook**：`aws-load-balancer-webhook` MWC（controller 0 pods、selector `instance=alb` 與 labels `instance=platform-alb-controller` 不符、5/7 webhooks `failurePolicy=Fail`）——間歇性阻擋 Service／Pod 建立（本輪 jenkins 首次安裝失敗實例），叢集層修正不在本包範圍。
5. **SSM 隧道／憑據**：Lab 重建後 `awslab-sync`＋`bash lab/ssm-k8s-tunnel.sh restart`（instance ID 若變需同步更新腳本）。
6. **CI 每日執行**：isolation-test／exposure-scan／security-admission-test workflows 未推送。
7. **email 告警訂閱確認**（PendingConfirmation）＋法務 4 項（3.12 簽署前提）。

## 4. 驗證結論（三段回報用）

- **PASS**：3.2（重測全套 exit 0、高風險 0、發現全追蹤）；3.1a（複掃完成、6443 缺口解除）；3.4（jenkins 持久化叢集復驗七證據＋BUG-IE-5 復驗 PASS＋資源清理）。
- **部分維持（補到可補的證據）**：3.1（腳本重跑 exit 0＋GNP 部署實證；探針測試組待環境恢復）；3.3（現況復確認；DoD 缺口未變）。
- **待處理**：3.7（4 次失敗＋標的消失；重跑路徑已寫死）。
- **不可簽署**：3.12（法務 4 項 ❌；抽查未見新增 ❌）。
- 鄰升候選（留待 owner 決定，本包不改矩陣）：3.1a、3.4。

## 5. 規則遵循

- 不刪不搬檔：✅（僅新增小节／新建 WORKPKG-UA12.md；修改僅限 assertion／IP 更新類行內修正）。
- 不改 STATUS-MATRIX.md：✅。
- 失敗 3 次標「待處理」：✅（3.7 四次 k6 嘗試後標待處理；E 標頭複採、探針測試組同標）。
- 繁體中文：✅（新增内容已做簡繁校正；引文保留原文）。
- ≤100 次模型呼叫：✅（約 45 次）。