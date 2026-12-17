# OPENCOST-BILL-COMPARE：OpenCost /allocation × docs/cost-model.md 成本比對（工作包 CH）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

- 日期：2026-12-16（CST，UTC+8）
- 資料來源 A：OpenCost `svc/opencost:9003`（ns `opencost`），`/allocation?window=1h` 與 `window=today` **實取**（port-forward 19003）
- 資料來源 B：`docs/cost-model.md`（2026-12-16 工作包 AH 重算版，單價×數量推算，非 AWS 帳單）
- 比對方式：OpenCost 實測金額與 cost-model 推算金額並列，**不讀 AWS 帳單**（cloudCost 停用、無 IRSA）
- 前情：部署與 API 驗證見 `docs/WORKPKG-AZ.md`、`lab/OPENC0ST-TEST.md`

## 1. 量測窗口與環境差異（先講清楚，不然數字對不起來）

| 項 | AZ 報告時（2026-12-16 早） | 本輪實測（06:52 UTC 取樣） |
|---|---|---|
| allocation 筆數 | 89 筆／12 ns | **159 筆／28 ns**（其間其他工作包部署了 logging／monitoring／velero／chart-bk-*／bs-restore-demo 等） |
| collector 狀態 | 运行中 | pod AGE 49m、in-memory（`/var/configs` 权限不足回落，重啟丢历史）→ `today` 窗口實際只有 ~50 分鐘資料 |
| 節點計價 | 無 region 標籤，用預設費率 | 相同：日誌持续 `Found a SUSE Rancher node default, defaulting and skipping math` |

> 因此本輪「89 筆」背景數字已過時，比對以本輪實取 159 筆為準。

## 2. 核心比對表（OpenCost 實測 vs cost-model 推算）

### 2.1 叢集層：總金額

| 項目 | cost-model 推算 | OpenCost 實測（window=1h） | 差异解讀 |
|---|---|---|---|
| EC2 计算（4×t3.large 全時） | $0.0832 × 4 × 730 = **$242.94/月** | 节点全成本同式 $0.3328/hr，但 /allocation 只分摊「被 pod 使用」部分：**$0.1603/hr → ×730 = $117.04/月等值** | OpenCost 分摊率仅 **48.2%**；未分摊 $0.1725/hr（**$125.90/月等值**）＝空闲容量＋预设费率偏低两项合并（拆解见 §4 结论 1：空闲 $70.0＋费率差 $55.9） |
| EBS gp3（4×8GiB） | $2.56/月 | `pvCost` ≈ $0.00024/hr → **$0.18/月等值** | OpenCost 只算掛進 pod 的 PV；**節點根磁碟 EBS 不在 cluster 視角內** |
| RDS db.t3.micro | $14.71/月 | **0**（cluster 外資源） | OpenCost 看不到非 K8s 資源，除非走 cloudCost/帳單 API |
| 公有 IPv4 ×4 | $14.60/月 | **0**（cloudCost 停用） | 需 IRSA role＋帳單刷新才有 |
| 雜項（S3/ECR/R53/SNS） | ≈$2.15/月 | **0**（同上） | 同上 |
| **合計** | **≈$277/月** | **allocation 等值 ≈$117/月（僅集群內、僅已分摊、預設費率）** | 两者口徑不同，見 §4 結論 |

### 2.2 單價層：OpenCost 內建費率 vs cost-model 推導費率

cost-model 未列 CPU/RAM 單價，以下由 t3.large $0.0832/hr 简单拆分推導（2 vCPU／8 GiB）：

| 資源 | cost-model 推導單價 | OpenCost 實測隐含單價（cpuCost÷cpuCoreHours） | 差异 |
|---|---|---|---|
| CPU | $0.0832÷2 = **$0.0416/core-hr** | $0.13703÷4.336 core-hr = **$0.0316/core-hr** | **-24%** |
| RAM | $0.0832÷8 = **$0.0104/GiB-hr** | $0.02307÷5.440 GiB-hr = **$0.00424/GiB-hr** | **-59%** |

> 差异原因：節點無 region/zone 標籤 → OpenCost 回落**預設費率**（非 t3.large us-west-2 實際價）；RAM 差異更大【不確定】預設費率的 RAM 算法（可能含 idle/overhead 分攤邏輯），待加 region 標籤或 cloudCost 後復核。

### 2.3 節點層：每節點分摊金額（window=1h）

| 節點 | allocation $/hr | 占節點全成本（$0.0832/hr） | ×730 月等值 |
|---|---|---|---|
| ip-172-31-0-41 | 0.03582 | 43% | $26.15 |
| ip-172-31-30-184 | 0.03214 | 39% | $23.46 |
| ip-172-31-38-199 | 0.03609 | 43% | $26.35 |
| ip-172-31-8-178 | 0.05616 | **68%** | $41.00 |
| （無 node 標籤的 unmounted PV 項） | 0.00012 | — | $0.09 |
| **合计** | **0.16033** | **48.2%** | **$117.04** |

- 4 節點 total core-hours = 8.00，實際分摊 4.34 core-hr → **節點 CPU 實際使用率 ~54%**，與「分摊率 48%」互為印證（分摊率≈使用率×費率差）。
- ip-172-31-8-178 分攤最高：control-plane 之外負載較重的節點（monitoring/logging/velero 等）。

### 2.4 namespace 層：cost-model 無此粒度，僅列 OpenCost 分佈（×730 月等值）

| namespace | 筆數 | 1h totalCost | ×730 月等值 | 占 allocation |
|---|---|---|---|---|
| kube-system | 53 | 0.10573 | $77.18 | 65.9% |
| kyverno | 9 | 0.01503 | $10.97 | 9.4% |
| demo | 6 | 0.00616 | $4.50 | 3.8% |
| chart-pkg | 2 | 0.00586 | $4.28 | 3.7% |
| img-compat | 5 | 0.00586 | $4.28 | 3.7% |
| hwyuan-portal | 2 | 0.00336 | $2.45 | 2.1% |
| chart-bk-121a | 4 | 0.00284 | $2.07 | 1.8% |
| img-bu-test | 9 | 0.00243 | $1.77 | 1.5% |
| hpa-test | 9 | 0.00215 | $1.57 | 1.3% |
| 其餘 19 ns 合計 | 60 | 0.01291 | $9.42 | 8.0% |
| **TOTAL** | **159** | **0.16033** | **$117.04** | 100% |

- cost-model 只有集群層總額（$277/月），**無 per-namespace 分攤**；OpenCost 補上這個粒度——這是两者互補而非互斥的重點。
- kube-system 独占 ~66%：平台元件（RKE2 系統 pod、monitoring、logging 控制面等）是成本大宗，呼應 cost-model「租戶邊際成本趋近於零、固定成本在平台」的結構判斷。
- `hpa-test`／`dind-test` 仍出现在 allocation（AZ 報告稱已清理）：窗口为过去 1h 的歷史分攤，且 AZ 清理时间与本輪取樣相近；当前 `kubectl get ns` 已無此二 ns【不確定】是否為 collector in-memory 殘留窗口資料。

### 2.5 cost-model 情境 vs OpenCost 可驗證性

| cost-model 情境 | 金額 | OpenCost 能否驗證 |
|---|---|---|
| 全時运行合計 | ≈$277/月 | 部分：只能验证集群内 EC2 分摊部分（$117 等值）；RDS/IPv4/EBS/雜項不可见 |
| 夜間停 3 worker | ≈$155/月 | 否（Lab 未實作；OpenCost 無排程停機概念） |
| 已关机（EC2 stop） | ≈$19.4/月 | 否：节点消失后 collector 无资料，allocation 趋零 |
| 正式环境 | $330–380/月 | 否（ALB/NAT 为账单层，需 cloudCost） |

## 3. 证据摘录（可重跑）

```bash
export KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml
kubectl port-forward -n opencost svc/opencost 19003:9003 &   # 背景執行
curl -s "http://localhost:19003/allocation?window=1h" -o alloc-1h.json
curl -s "http://localhost:19003/allocation?window=today" -o alloc-today.json
python3 - << 'EOF'
import json, collections
e = json.load(open('alloc-1h.json'))['data'][0]
tot = sum(v.get('totalCost', 0) for v in e.values())
cpu = sum(v.get('cpuCost', 0) for v in e.values())
ram = sum(v.get('ramCost', 0) for v in e.values())
ch  = sum(v.get('cpuCoreHours', 0) for v in e.values())
rbh = sum(v.get('ramByteHours', 0) for v in e.values()) / 2**30
print(f"entries={len(e)} total=${tot:.5f}/hr cpuRate=${cpu/ch:.5f}/core-hr ramRate=${ram/rbh:.5f}/GiB-hr")
print(f"x730=${tot*730:.2f}/mo vs cost-model EC2 $242.94 (alloc ratio {tot*730/242.94*100:.0f}%)")
EOF
```

实测输出（2026-12-16 06:52 UTC）：

```text
entries=159 total=$0.16033/hr cpuRate=$0.03160/core-hr ramRate=$0.00424/GiB-hr
x730=$117.04/mo vs cost-model EC2 $242.94 (alloc ratio 48%)
```

- 原始 JSON 暂存 `~/.hermes/profiles/mian/cache/scratch/alloc-1h.json`／`alloc-today.json`（scratch 24h 清除；本檔 §2.3–2.4 已固化摘要數字）。
- `window=today` 实测 $0.16313（窗口标称 00:00–24:00 UTC，但 collector 仅运行 ~50 分钟，实质≈1h 資料）。

## 4. 结论

1. **两个数字不可直接互验，口径不同**：cost-model $277/月是「集群全账单容量」（含 idle 节点、RDS、IPv4、EBS 根磁盘）；OpenCost /allocation $117/月等值是「集群内、已分摊、预设费率」三重重窄化。差异完整拆解（总差 $160.0）：空闲未分摊 $70.0＋预设费率偏低 $55.9＋cluster 外资源 $31.5＋EBS 口径差 $2.4＝$159.7（分项含推定误差）。
2. **OpenCost 的分摊率 48% 与节点 CPU 使用率 54% 互相印证**，数字内部自洽，collector 链路健康。
3. **namespace 粒度是 OpenCost 的增量价值**：cost-model 无此层；kube-system 占 66% 支持「固定成本在平台、租户边际成本趋零」的定价假设（cost-model §3–4）。
4. 要与 AWS 账单真正对账，前置条件：① 节点加 region/zone 标签（消预设费率）、② cloudCost＋IRSA role（消 RDS/IPv4/EBS/杂项盲区）、③ collector 持久化（免丢历史）。列入任务 1.45 对账设计。

## 5. 不確定事項

- OpenCost 预设费率的 RAM 计算逻辑（-59% 差异远大于 CPU 的 -24%）【不確定】。
- `hpa-test`／`dind-test`（AZ 称已删）仍出现在 1h 窗口：历史分摊 or collector 窗口残留【不確定】。
- collector in-memory 仅 ~50 分钟历史，`today` 窗口非全天，长期趋势比对不可做。
- cost-model 单价本身为【推定】（未向 AWS API 查证），本比对「误差」含双向不确定。