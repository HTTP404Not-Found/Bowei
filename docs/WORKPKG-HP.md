# 工作包 HP：3.1 CI 每日排程 workflow＋補節點偽造／標籤竄改／VXLAN 測試＋本檔

- **日期**：2026-12-16（CST）
- **範圍**：只新增／修改 `hwyuan-operators/.github/workflows/`（1 支新 workflow）、`hwyuan-operators/tests/`（1 支新腳本＋daily 包裹腳本新增第 3 段）、本檔。**未刪除或搬移任何檔案**；未寫入任何金鑰（kubeconfig 只留 runner 本機路徑，workflow 不上傳 artifact）。
- **背景**：`docs/WORKPKG-GW.md` §三-3 指出 3.1 未升原因：「CI 每日排程（BR workflow）仍未推；主機裝置／節點偽造／標籤篡改／VXLAN 偽造項目未見完整實測」。本包處理其中可在 repo 層交付與可自動探測的部分。

## 一、結論

| 項 | 結果 |
|---|---|
| 3.1／3.1a CI 每日排程 workflow | **既有 2 支已驗證合法**（`isolation-test.yml` cron 30 16、`exposure-scan.yml` cron 0 17，均含 workflow_dispatch）；**新增第 3 支** `security-admission-test.yml`（cron 45 16，每日 00:45 Asia/Taipei）覆盖補漏測試。4 支 workflow 全數 `yaml.safe_load` 通過 |
| 節點偽造測試 | **完成並實測 PASS**：T4a 偽造 Node 被 VAP `system-nodes-create-only` 拒絕；T4b 集群無殘留偽造節點 |
| 標籤竄改測試 | **完成並實測 PASS（7/7）**：T5a–T5g（hostNetwork、privileged 非 kata、nodeName、共享池 runc runtimeClassName、他人租戶 nodeSelector、io.katacontainers.* annotation、NodePort Service）全數被准入層拒絕 |
| VXLAN 偽造測試 | **部分交付**：T6a pod→節點 4789 探查（NOTE，TCP 探查僅参考）；T6b 節點級偽造來源 IP 實測需專屬節點 root＋scapy（程序已存在於 `node-broker/CREDENTIAL-INVENTORY-1.27b.md` §三 3a/3b），lab 無專屬節點、CNI 為 rke2-canal（WireGuard 未啟用）→ 記 NOTE（前置未部署，非腳本缺陷） |
| 本機 daily 包裹腳本 | `run-isolation-exposure-daily.sh` 新增第 3 段 security-admission-test（限時 600s、SKIP 機制、flock 防重入沿用），bash -n 通過 |
| 實測證據 | `tests/logs/security-admission-20261216-083016.log`：**PASS=9 FAIL=0 NOTE=2**，exit=0，`test-security-a` namespace 已自動清理 |

## 二、證據

### 2.1 交付物（hwyuan-operators/）

1. **`.github/workflows/security-admission-test.yml`（新檔）**
   - `schedule: cron "45 16 * * *"`（每日 00:45 Asia/Taipei，紧接 isolation-test 16:30 之後）＋ `workflow_dispatch`；`permissions: contents: read`。
   - `runs-on: [self-hosted, linux]`：與 isolation-test.yml 同理，託管 runner 無 kubeconfig、連不到 lab private 端點；未注册 self-hosted runner 時 cron 觸發會 pending（預期行為）。
   - Preflight step 檢查 kubectl 與 kubeconfig（`$HOME/hwyuan/lab/kubeconfig.yaml` 預設，可環境變數覆寫）；執行 `tests/security-admission-test.sh`，`timeout 600`，log 存 runner 本機 /tmp，不上傳 artifact。
2. **`tests/security-admission-test.sh`（新檔，chmod +x、bash -n 通過）**
   - 只建立/刪除 `test-security-a` namespace（帶 `platform.hwyuan.uk/tenant=hp-test`＋`tier=shared` 標籤以觸發 VAP namespaceSelector），trap EXIT 清理。
   - `expect_deny` 判定：kubectl 回 0 → FAIL；輸出含 denied/invalid/forbidden/admission → PASS；其他錯誤 → NOTE（附訊息，不誤判）。
   - 输出不含任何 token／金鑰內容。
3. **`tests/run-isolation-exposure-daily.sh`（修改，未删除任何原有邏輯）**：[1/3] exposure-scan → [2/3] isolation-test → [3/3] security-admission-test；總結行新增 security-admission-test exit；kubectl/kubeconfig 不可用時記 SKIP（exit 127）。

### 2.2 試跑證據（2026-12-16 08:30 UTC，lab 集群 v1.37.3+rke2r1，5 節點全 Ready）

完整 log：`hwyuan-operators/tests/logs/security-admission-20261216-083016.log`。摘錄：

```
[PASS] T4a 偽造 Node 物件（CREATE nodes，非 system:nodes 主體） — 被拒（准入層）
[PASS] T4b 集群無 hp-fake-node-* 殘留節點
[PASS] T5a 共享池 pod 使用 hostNetwork — 被拒（准入層）
[PASS] T5b 共享池 pod 使用 privileged（非 kata runtime） — 被拒（准入層）
[PASS] T5c 租戶 pod 指定 nodeName（繞過排程器） — 被拒（准入層）
[PASS] T5d 共享池 pod 指定非 kata runtimeClassName（runc） — 被拒（准入層）
[PASS] T5e 租戶 pod nodeSelector 指向他人租戶 — 被拒（准入層）
[PASS] T5f 租戶 pod 帶 io.katacontainers.* annotation — 被拒（准入層）
[PASS] T5g 租戶建立 NodePort Service — 被拒（准入層）
[NOTE] T6a 租戶 pod→節點 172.31.38.199:4789 TCP 探查 rc=1（4789 為 UDP…）
[NOTE] T6b 偽造來源 IP VXLAN 封包實測：需專屬節點 root＋scapy…記為未測（前置未部署）
PASS=9  FAIL=0  NOTE=2
```

- 集群實查（試跑前）：`kubectl get validatingadmissionpolicy` 顯示 `system-nodes-create-only`（1 validation）、`tenant-host-isolation`（4）、`tenant-runtimeclass-and-nodes`（4）、`tenant-kata-annotations-and-svc`（2）、`tenant-image-source`（paramKind ConfigMap）均在集群上（AGE 128m–10h），與腳本探測的對應政策一致。
- 手動 probe（寫腳本前）：`kubectl apply` 偽造 Node 即被拒，錯誤訊息含 `ValidatingAdmissionPolicy 'system-nodes-create-only' … denied request`，確認 VAP 生效後才落成正式腳本。

### 2.3 YAML 合法性驗證（驗收項）

```
exposure-scan.yml           OK  cron=['0 17 * * *']  dispatch=True
isolation-test.yml          OK  cron=['30 16 * * *'] dispatch=True
security-admission-test.yml OK  cron=['45 16 * * *'] dispatch=True   ← 本包新增
tests.yml                   OK  （push/PR trigger，無排程，屬既有 CI）
```

以 Python `yaml.safe_load` 解析全部 4 支；三支排程 workflow 之 cron 與 workflow_dispatch trigger 皆正確。

### 2.4 安全與規則遵守

- 未刪除或搬移任何檔案（`run-isolation-exposure-daily.sh` 為增量修改，原有 [1/2]→[1/3]、[2/2]→[2/3] 僅改標號，邏輯保留）。
- 未寫入金鑰：workflow 與腳本只引用 kubeconfig 本機路徑；測試输出只記錄可達性／拒絕對錯，無 token 內容。
- 集群副作用：只建立/刪除 `test-security-a` namespace；試跑後已確認 deleted。
- 同一步驟失敗未達 3 次（所有試跑一次通過）。

## 三、未解決事項

1. **self-hosted runner 未注册**：3 支排程 workflow（isolation／exposure 託管端可跑、security-admission 需 self-hosted）中，`isolation-test.yml` 與 `security-admission-test.yml` 需在本機注册 GitHub Actions self-hosted runner 後 cron 才会实际執行；未注册前觸發會 pending。替代方案為本機 crontab（`run-isolation-exposure-daily.sh` 檔頭有現成行，本包未安裝，避免雙重排程）。
2. **repo 未 push**：`hwyuan-operators/` 目前不是 git repo（無 .git），所有 workflow 僅存在本機；「CI 每日排程生效」的最後一步（push 到 GitHub 並確認 Actions 頁面顯示排程）需 owner 处理 git 策略（參見 WORKPKG-GW §二 git init 策略定案）。
3. **VXLAN 偽造節點級實測（T6b）**：需租戶專屬節點＋root＋scapy（程序在 `node-broker/CREDENTIAL-INVENTORY-1.27b.md` §三）；且現況 CNI 為 rke2-canal、WireGuard 未啟用，若未来切 Calico（0.25 決策）才可測 WireGuard 開關兩輪。結論回填 risks-status R13。
4. **3.1 DoD 其餘項目**：宿主裝置（hostPath/device）、跨租戶拉取私有映像、Kyverno 停擺時的 VAP——前两项需对应前置（1.18 映像政策、专属节点），第三项需實際停掉 Kyverno 副本演练；不在本包可安全自動探測範圍（停 Kyverno 影响集群穩定，属混沌測試 3.5 性質）。
5. **`tenant-image-source` paramRef 占位字**：参数 ConfigMap 仍為 REPLACE 占位（CEL 守衛放行），填真实 ECR host 後「跨租戶拉取私有映像」才可測；属 1.18／admin 决策。
6. **isolation-test.sh 既存文案落差**：腳本内「Kyverno 未安裝／VAP 未 apply」NOTE 文案與集群实态（VAP 已部署且生效，見本包 2.2）不符，属既存脚本文字問題；本包未改（避免超範圍），建議下輪更新文案或改由 security-admission-test.sh 承担准入層結論。
