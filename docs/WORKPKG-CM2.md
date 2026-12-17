# WORKPKG-CM2：Lab session 到期重開（2026-12-18 02:13 到期 → 02:35 全鏈路恢復）

- 執行者：sub-agent CM2
- 時間：2026-12-18 02:20–02:35 CST
- 流程依據：`docs/WORKPKG-CL1.md`、`docs/WORKPKG-BV1.md`
- 環境：本機（非 Lab IDE）；`AWS_PROFILE=hwyuan`、`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`

## 1. 事故背景

- CL1 於 2026-12-17 22:13 開啟的 4h session 於 **02:13 到期**（第四例：UE、BV1、CL1 之後）。
- 02:20 CU1 回報 kube API TLS timeout；6 台 EC2 全 stopped。
- **本次特殊性**：使用者已自行於 Vocareum 取得新憑證並貼入 `~/.aws/credentials`
  （`[default]` 與 `[hwyuan]` 兩個 profile），STS 驗證 OK（voclabs assumed-role，
  account 175827184138）。因此**跳過 `awsacademy start`**（再呼叫會換掉已就緒的
  creds），直接自 `aws ec2 start-instances` 開始。`awsacademy status` 因未跑
  setup 顯示「no configuration」，不影響本流程。

## 2. 執行步驟與實測數據

| # | 步驟 | 結果 |
|---|------|------|
| 1 | `aws sts get-caller-identity` | ✓ account 175827184138，assumed-role/voclabs |
| 2 | `describe-instances`（Name tag *hwyuan*） | 6 台全 stopped；私網 IP 與 CL1 比對未變；新增第 6 台 `hwyuan-worker-kvm-2`（i-00fd4da9064399d97，172.31.10.44） |
| 3 | `start-instances` ×6 | 全 pending |
| 4 | 等 80s → `describe-instances` | **6/6 running**；公網 IP 全換新（见 §3） |
| 5 | `ssm describe-instance-information` PingStatus=Online | **6/6 Online**（agent 3.3.4793.0）；kvm-2 具 `LabInstanceProfile`，SSM 正常 |
| 6 | `lab/ssm-k8s-tunnel.sh restart` | 就緒：`127.0.0.1:16443 → 172.31.8.178:6443 (via i-089739bd5c907ece9)`，pid 2380975 |
| 7 | `kubectl get nodes` | **6 nodes Ready**，v1.37.3+rke2r1；kvm-2（ip-172-31-10-44）已 join（Node AGE 113m，session 到期前已完成加入） |
| 8 | 更新 `hwyuan-site/tools/status_check.py` `_NODES_FALLBACK` | 5 筆新公網 IP（註解 02:25／WORKPKG-CM2）；kvm-2 **不列入**（維持 27 端點基準：7 固定＋5 節點×4 NodePort） |
| 9 | 重生成 `lab/site-status/tools-configmap.yaml` | PyYAML literal-block、round-trip 位元組驗證 ✓（status_check.py 12,920 chars／status_cron.py 10,586 chars）；`py_compile` ✓ |
| 10 | `kubectl apply` configmap | `configmap/hwyuan-status-tools configured` |
| 11 | 建立一次性 Job（由 cronjob jobTemplate 衍生） | **首次被 kyverno webhook 擋住**（见 §4）→ 排除後 `hwyuan-status-check-cm2-0232` created |
| 12 | `kubectl wait --for=condition=complete` | condition met（18:28:21Z 完成，succeeded=1） |
| 13 | 狀態頁驗證 | `http://cloud.hwyuan.uk/status` → **🟢 Operational｜最近檢查 2026-12-18 02:27:24 UTC+08:00｜健康 27／非預期 0／不可達 0（共 27）** |
| 14 | 端點健康 | console 200、`/api/health` 200、`/api/` 308（如設計） |

## 3. 節點權威值（AWS `describe-instances` 02:24）

私網 IP 四次未變；公網 IP 全換新：

| 節點 | InstanceId | 私網 IP | CL1 舊公網（22:14） | CM2 新公網（02:24） |
|---|---|---|---|---|
| hwyuan-control | i-089739bd5c907ece9 | 172.31.8.178 | 54.200.64.198 | **44.255.78.177** |
| hwyuan-worker-1 | i-0be8fe69d3ce5fab2 | 172.31.38.199 | 52.13.54.213 | **34.210.13.1** |
| hwyuan-worker-2 | i-09ea8faaf36422b4e | 172.31.30.184 | 44.251.18.21 | **35.165.176.222** |
| hwyuan-worker-3 | i-0e7dea754142475b3 | 172.31.0.41 | 34.212.139.35 | **184.36.72.83** |
| hwyuan-worker-kvm | i-0eacd984ee9376403 | 172.31.6.23 | 16.148.19.128 | **44.243.71.111** |
| hwyuan-worker-kvm-2（新） | i-00fd4da9064399d97 | 172.31.10.44 | —（新節點） | **35.90.107.92** |

## 4. 插曲：kyverno admission-controller 卡死（已排除）

- 现象：建立 Job 時 `InternalError: failed calling webhook "vpol.validate.kyverno.svc-fail-e94d8fa6" … kyverno-svc: no endpoints available`。
- 根因：`kyverno-admission-controller` 兩隻 pod（原於 ip-172-31-0-41、ip-172-31-38-199）因節點停機落入 **Unknown** 狀態，ReplicaSet 未自動重建；`kyverno-svc` endpoints 為空。
- 處置：`kubectl delete pod`（兩隻 Unknown pod）→ ReplicaSet 重建（4mfpr、4q6l8）→ 約 40s 後 1/1 Running、endpoints 註冊（10.42.5.59）→ Job 建立成功。
- 教訓：Lab 重啟後若 webhook 报 `no endpoints available`，先查 kyverno pod 是否 Unknown，刪 pod 觸發重建即可，**不需改 webhook 設定**。

## 5. 驗證結果（全數通過）

- EC2：6/6 running；SSM：6/6 Online。
- Tunnel：16443 就緒；`kubectl get nodes`：6/6 Ready。
- 狀態頁：**27/27 🟢 Operational**（total 27／ok 27／degraded 0／down 0）。
- `http://cloud.hwyuan.uk/status` → 200；console `https://console.hwyuan.uk/` → 200；`/api/health` → 200；`/api/` → 308（如設計）。
- 注意：`https://cloud.hwyuan.uk/*` 回 404 屬**既有設計**——IngressRoute `hwyuan-site-cloud` 僅掛 `web`（80）entrypoint，無 TLS 路由；狀態頁之對外驗證以 HTTP 為準。

## 6. 遗留問題

1. `kubectl get nodes` 之 control EXTERNAL-IP `44.247.27.229` ≠ AWS 權威值 `44.255.78.177`（CL1 §7③ 同象，kubelet metadata 未刷新，不影響運作）。
2. kvm-2（i-00fd4da9064399d97）未列入 `_NODES_FALLBACK`／狀態頁 NodePort 組（維持 27 端點基準）；若上游要納管，端點總數會變 31，需先確認 FINAL-URLS.md 基準。
3. `.upload-bowei/` 鏡像仍未同步（CL1 §7④ 同）。
4. kyverno admission-controller 已重建恢復，但 RESTARTS 記錄顯示此前多次重啟；建議上游留意其健康。
5. session 每 4h 到期為常態（已第四例）；`lab_start_every3h.sh` watchdog 是否存在／有效，建議上游重新評估（CL1 §7② 同）。

## 7. 合規聲明

- 未呼叫 Vocareum `endaws`；本次憑證由使用者自行貼入 `~/.aws/credentials`，未執行 `awsacademy start`（避免換 creds）、未印出任何金鑰或 cookie 內容。
- 未重新開啟任何 SG 入站規則（尊重 BZ4 安全收緊）；NodePort 20 項 `expect_down` 語意維持。
- 未刪除或搬移檔案；`status_check.py` 僅改 `_NODES_FALLBACK` 五筆 IP 與對應註解；configmap 由 `tools/` 來源檔重生成並 round-trip 位元組驗證；status-check Job 為一次性。
- 未修改 STATUS-MATRIX.md。