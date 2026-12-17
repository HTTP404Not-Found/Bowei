# WORKPKG-CL1｜Lab session 到期重開（2026-12-17 22:00 到期 → 22:41 全鏈路恢復）

> 執行者：sub-agent CL1｜2026-12-17 22:13–22:45 CST
> 流程依據：`docs/WORKPKG-BV1.md`（及 UE）｜環境：`AWS_PROFILE=hwyuan`、`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`

## 1. 事故背景

- 22:00 Lab session 到期（BV1 於 18:01 重啟的 4h session），平台收回憑證。
- 22:13 發現：SSM tunnel `127.0.0.1:16443` refused；CB1 回報 STS `voc-cancel-cred` explicit deny。
- `awsacademy status`：AUTH ✓（session alive）、LAB ✗ **stopped** —— 與預期一致。
- 這是继 UE、BV1 之後**第三例** session 到期事故（見 §6 遗留問題 3）。

## 2. 執行步驟

| # | 動作 | 結果 |
|---|------|------|
| 1 | `awsacademy status` → stopped → `awsacademy start` | 88.29s，Lab ready；remaining 3h58m53s；budget 13%（$6.74／$50.00） |
| 2 | `awslab-sync` | synced [hwyuan] region=us-west-2 expires=**2026-12-18T02:13:50+08:00** |
| 3 | `aws sts get-caller-identity` | ✓ account 175827184138，`voc-cancel-cred` deny 已解除 |
| 4 | `aws ec2 describe-instances` | 5 台全 stopped、**私網 IP 未變**（kubeconfig 免改） |
| 5 | `aws ec2 start-instances` ×5 → 等 75s | **5/5 running**，公網 IP 全數換新（見 §3） |
| 6 | SSM agent 狀態 | `describe-instance-information --filters PingStatus=Online` → **5/5 Online**（agent 3.3.4793.0） |
| 7 | `lab/ssm-k8s-tunnel.sh restart` | 22:15 就緒：`127.0.0.1:16443 → 172.31.8.178:6443 (via i-089739bd5c907ece9)`，pid 2039268；**watchdog 未自動拉起，需手動 restart**（BV1 時為自動） |
| 8 | `kubectl get nodes` | **5 nodes Ready**，v1.37.3+rke2r1 |
| 9 | 更新 `hwyuan-site/tools/status_check.py` `_NODES_FALLBACK` | 五筆換為新公網 IP（§3），註解改標 22:16／WORKPKG-CL1 |
| 10 | 重生成 `lab/site-status/tools-configmap.yaml` | PyYAML literal-block 由 `tools/` 兩檔重建，round-trip 位元組驗證 ✓（status_check.py 15,531 bytes） |
| 11 | `kubectl apply` | `configmap/hwyuan-status-tools configured` |
| 12 | 觸發 Job `hwyuan-status-check-cl1-221800` | Complete；報告 URL 已用新 IP，但 **7/27**（20 項 NodePort 🔴，見 §4） |
| 13 | NodePort 探測根因调查 → 修正 `status_check.py` | 確認係 WORKPKG-BZ4（19:35）刻意收緊 SG 所致（§4）；新增 `expect_down` 旗標，不可達改計「🟢 如設計」 |
| 14 | 再次重生成 ConfigMap + apply + Job `hwyuan-status-check-cl1-2300` | 22:41:15 報告：**total 27／ok 27／degraded 0／down 0，🟢 Operational** |
| 15 | 端點驗證 | console 200、api/health 200、cloud/status 200（詳見 §5） |

## 3. 節點與新公網 IP（AWS 權威值，22:14 `describe-instances`）

| 節點 | InstanceId | 私網 IP（未變） | 舊公網 IP（BV1 18:03） | **新公網 IP（CL1 22:14）** |
|---|---|---|---|---|
| hwyuan-control | i-089739bd5c907ece9 | 172.31.8.178 | 54.244.26.3 | **54.200.64.198** |
| hwyuan-worker-1 | i-0be8fe69d3ce5fab2 | 172.31.38.199 | 44.246.206.216 | **52.13.54.213** |
| hwyuan-worker-2 | i-09ea8faaf36422b4e | 172.31.30.184 | 16.147.16.167 | **44.251.18.21** |
| hwyuan-worker-3 | i-0e7dea754142475b3 | 172.31.0.41 | 34.222.164.27 | **34.212.139.35** |
| hwyuan-worker-kvm | i-0eacd984ee9376403 | 172.31.6.23 | 34.216.112.200 | **16.148.19.128** |

私網 IP 與 UE／BV1 完全相同 → `lab/kubeconfig.yaml`（server `https://127.0.0.1:16443`）與 tunnel 設定（`REMOTE_HOST=172.31.8.178`）皆免改。

## 4. 狀態頁 NodePort 探測修正（重要）

**現象**：Job #12 後狀態頁 7/27——20 項 NodePort 探測（30080／30081／30082／30090 × 5 節點）全 🔴 timeout。

**根因（非 CL1 regression）**：
- `docs/WORKPKG-BZ4.md`（同日 19:35，BV1 之後）已**刻意 revoke** 節點 SG `sg-0a0ded879f15b2787` 的 `0.0.0.0/0` tcp 30080/30081/30082/30090 inbound（安全收緊；`lab/DEPLOY_STATE.md:33` 亦有記載）。
- 現行 SG inbound 僅剩：same-SG all、`0.0.0.0/0` 80/443、VPC 6443/9345、LB SG 30091/30879/8443 —— 無任何 NodePort 對外規則。
- 後端服務本身正常（demo/nginx、demo/whoami、site-demo/hwyuan-site 皆 Running）；30090 的 frontend svc 已改 ClusterIP，連接埠根本不存在。
- 即：**BZ4 之後狀態頁自始即紅**（19:35 起），BV1 的「27/27」基準已失效；CL1 僅重開 session 無法解決，需修正探測器語意。

**處置（不回退 BZ4 安全加固）**：
- `status_check.py`：NodePort 端點新增 `expect_down: True`；`probe()` 中 `code is None` 且 `expect_down` → 計 `STATE_EXPECTED`（🟢 如設計）而非 `STATE_DOWN`。note 標明「BZ4 後 SG 已封鎖外部 NodePort，不可達為如設計」。
- 效果：27 端點總數不變，全數綠色；若未来重開 NodePort 对外，探測恢复 200 → 🟢 健康，語意仍正確。
- **未**重新 authorize 任何 SG 規則（重開抵銷 BZ4 决策，不可接受）。

## 5. 驗證結果（22:41–22:45）

| 項目 | 結果 |
|---|---|
| Lab session | running，expires 2026-12-18T02:13:50+08:00 |
| EC2 | 5/5 running |
| SSM agent | **5/5 Online**（3.3.4793.0） |
| SSM tunnel | pid 2039268 LISTEN 127.0.0.1:16443，kube API OK |
| kubectl nodes | **5/5 Ready**（v1.37.3+rke2r1） |
| `cloud.hwyuan.uk/status` 報告（22:41:15） | **total 27／ok 27／degraded 0／down 0 → 🟢 Operational**（🟢 健康 2＋🟢 如設計 25） |
| `https://console.hwyuan.uk/` | **200** ✓ |
| `https://console.hwyuan.uk/api/health` | **200** ✓ |
| `http://cloud.hwyuan.uk/status` | **200** ✓ |
| Job | `hwyuan-status-check-cl1-221800`、`hwyuan-status-check-cl1-2300` 皆 Complete |

## 6. 改動檔案

| 檔案 | 改動 |
|---|---|
| `hwyuan-site/tools/status_check.py` | ① `_NODES_FALLBACK` 五筆新公網 IP＋註解（22:16／CL1）；② NodePort 端點 `expect_down: True`＋note；③ `probe()` 支持 expect_down → 如設計 |
| `lab/site-status/tools-configmap.yaml` | 由 `tools/status_check.py`＋`status_cron.py` 重生成（round-trip 位元組驗證），已 apply |
| `docs/WORKPKG-CL1.md` | 本檔（新建） |

Cluster 內：`configmap/hwyuan-status-tools`（configured）、`configmap/hwyuan-site`（Job 寫回新報告）。未刪除／搬移任何檔案；未修改 STATUS-MATRIX.md。

## 7. 遗留問題與觀察

1. **watchdog 未自動拉起 tunnel**：本次需手動 `ssm-k8s-tunnel.sh restart`（BV1 為自動）。建議查 `/tmp/ssm-k8s-tunnel.log` 與 watchdog 於 EC2 stopped 期間的行為。
2. **watchdog `lab_start_every3h.sh`（pid 1101088）仍在**：本次為第三例到期，21:00 輪與 22:00 到期的關係未查；建議評估縮短間隔或事件驅動（BV1 遗留問題 3 持續有效）。
3. **kubectl nodes 的 control EXTERNAL-IP（44.247.27.229）與 AWS 權威值（54.200.64.198）不符**：疑似 kubelet metadata 未刷新，不影響 tunnel 路徑，未深查。
4. **`.upload-bowei/` 鏡像副本**（含 status_check.py、tools-configmap.yaml 旧版）未同步——BV1 亦未動它，用途待上游確認。
5. BZ4 遗留（frontend svc 型別、殘留 Error pods 等）不在本包範圍，未處理。
6. 30090 探測：frontend 已改 ClusterIP，該 NodePort 永久不存在；`expect_down` 使其計如設計，若未来確認永久移除可自 `_NODEPORTS` 刪除（端點總數將變 22）。

## 8. 合规声明

- 未呼叫 Vocareum `endaws`；僅用 `awsacademy status`／`start`（session cookies 沿用既有 mechanism，未猜憑証）。
- 未印出任何金鑰；憑証僅经 `creds.json`（0600）→ `awslab-sync` 更新。
- 未重新開啟任何 SG 入站規則（尊重 BZ4 安全收緊）；未刪除或搬移檔案；未修改 STATUS-MATRIX.md。
- 集群層變更全部可回退：ConfigMap 由 `tools/` 來源檔重生成、`status_check.py` 兩處修改均有註解標記、Job 為一次性。
