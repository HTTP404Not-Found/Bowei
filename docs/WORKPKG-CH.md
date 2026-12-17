# 工作包 CH：1.44 OpenCost /allocation × cost-model 成本比對表

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

- 執行日期：2026-12-16（CST）
- 執行環境：RKE2 4 節點（t3.large×4），OpenCost helm release `opencost`（ns `opencost`，2/2 Running）
- 前置：WORKPKG-AZ（OpenCost 部署、collectorDataSource）、`docs/cost-model.md`（工作包 AH 重算版）
- 產出（皆新檔）：
  - `lab/OPENCOST-BILL-COMPARE.md` — 完整比對表（叢集層／單價層／節點層／namespace 層／情境層）＋可重跑指令
  - `docs/WORKPKG-CH.md` — 本檔
- 安全：全程唯讀（port-forward＋GET /allocation），未改任何集群資源、未碰金鑰；未刪除或搬移任何檔案。
- 任務對應：1.44（OpenCost 成本比對；AWS 帳單比對依指示以成本模型推算代替）

## 結論摘要

| 項 | 結果 |
|---|---|
| /allocation 實取 | **完成**：`window=1h` **159 筆／28 ns**（AZ 報告的 89 筆／12 ns 其間已被其他工作包部署超越）；`window=today` 同取（collector in-memory 僅 ~50 分鐘历史） |
| 比對表 | **完成**（`lab/OPENCOST-BILL-COMPARE.md` §2，五層表格） |
| 核心數字 | OpenCost 分摊 **$0.16033/hr → ×730 ≈ $117.04/月等值**；cost-model EC2 全時 **$242.94/月**；集群合計 cost-model **≈$277/月** |
| 口徑判定 | **两者不可直接互验**：OpenCost＝集群内×已分摊×预设费率；cost-model＝全账单容量（含 idle 节点、RDS、IPv4、EBS 根磁盘）。差异可完整拆解（见下） |
| 数据自洽性 | **PASS**：分摊率 48% ↔ 节点 CPU 实际使用率 54%，互为印证 |

## 1. 做法

1. 读 `docs/WORKPKG-AZ.md`、`lab/OPENC0ST-TEST.md`、`docs/cost-model.md`，确认 OpenCost 部署方式与 cost-model 算式（730 hr、t3.large $0.0832/hr 等）。
2. `kubectl port-forward -n opencost svc/opencost 19003:9003`，GET `/healthz`（200）、`/allocation?window=1h`、`/allocation?window=today`，原始 JSON 存 scratch。
3. Python 聚合：totalCost／cpuCost／ramCost／cpuCoreHours／ramByteHours，按 namespace 与 node 分组，×730 换月等值，与 cost-model 各单项并排。
4. 从 OpenCost 输出反推隐含单价（cpuCost÷cpuCoreHours、ramCost÷ramByteHours），与 cost-model 由 t3.large 拆出的推导单价对比。

## 2. 关键发现（详见 lab/OPENCOST-BILL-COMPARE.md）

### 2.1 金额比对（window=1h，2026-12-16 06:00–07:00 UTC）

| 维度 | cost-model 推算 | OpenCost 实测 | 差异解读 |
|---|---|---|---|
| EC2 计算 | $242.94/月（4×$0.0832×730） | 分摊 $117.04/月等值（48.2%） | 未分摊 $125.90/月＝空闲容量，allocation 本来就不含 |
| CPU 单价 | $0.0416/core-hr（推导） | **$0.0316/core-hr（-24%）** | 节点无 region 标签→OpenCost 用预设费率 |
| RAM 单价 | $0.0104/GiB-hr（推导） | **$0.00424/GiB-hr（-59%）** | 同上；RAM 差异逻辑【不確定】 |
| EBS | $2.56/月 | pvCost ≈$0.18/月等值 | 根磁盘不在 K8s 视角 |
| RDS＋IPv4＋杂项 | $31.46/月 | $0 | cloudCost 停用，cluster 外资源不可见 |

**差异拆解**（$277 → $117 等值，总差 $160.0）：空闲未分摊 **$70.0**（$242.94−若按 t3 推导费率分摊应为 $173.0）＋预设费率偏低 **$55.9**（$173.0−$117.0）＋cluster 外资源 **$31.5**（RDS+IPv4+杂项）＋EBS 口径差 **$2.4**＝$159.7，与实测差吻合（各分项含推定误差，见 lab 档 §2）。

### 2.2 结构发现

- **kube-system 独占分摊 66%**（$77.18/月等值）：平台元件是成本大宗，支持 cost-model「固定成本在平台、租户边际成本趋零」的定价假设。
- 分摊最高节点 ip-172-31-8-178（68% 利用率），其余 39–43%。
- namespace 粒度是 OpenCost 相对 cost-model 的**增量价值**（cost-model 无此层）。

## 3. 验证（可重跑）

```bash
export KUBECONFIG=~/hwyuan/lab/kubeconfig.yaml
kubectl get pods -n opencost                        # 2/2 Running
kubectl port-forward -n opencost svc/opencost 19003:9003 &   # 背景
curl -s "http://localhost:19003/allocation?window=1h" -o alloc-1h.json
# 聚合脚本与预期输出见 lab/OPENCOST-BILL-COMPARE.md §3
# 实测：entries=159 total=$0.16033/hr cpuRate=$0.03160/core-hr ramRate=$0.00424/GiB-hr
#       x730=$117.04/mo vs cost-model EC2 $242.94 (alloc ratio 48%)
```

比對表脚本本輪已实际執行过，输出与两檔所载数字一致。

## 4. 遇到的问题与处置

| # | 问题 | 处置 |
|---|---|---|
| 1 | AZ 报告的「89 笔」已过时（集群增至 159 笔／28 ns） | 以本轮实取为准，lab 档 §1 明记环境差异 |
| 2 | collector in-memory（pod AGE 49m），`today` 窗口实质仅 ~50 分钟 | 如实标注，不做长期趋势比对 |
| 3 | `hpa-test`／`dind-test`（AZ 称已清理）仍在 1h 窗口 | 判为历史分摊/collector 窗口残留【不確定】，当前 ns 已不存在 |
| 4 | 无 Prometheus／cloudCost → 只有预设费率＋无账单层 | 符合任务范围（不读 AWS 帐单），前置条件列入 1.45 建议 |

## 5. 未解决事项

1. **真正对账（1.45）前置**：① 节点加 region/zone 标签（消预设费率误差）；② cloudCost＋IRSA role（RDS/IPv4/EBS/杂项可见）；③ collector 持久化（gp3 SC 已就绪）。
2. OpenCost 预设费率 RAM 计算逻辑（-59% 偏差远大于 CPU -24%）【不確定】，加标签后复核。
3. cost-model 自身单价多为【推定】（未向 AWS API 查证），本比对误差含双向不确定。
4. `hpa-test`／`dind-test` 残留分摊归属【不確定】（不影响总量结论）。