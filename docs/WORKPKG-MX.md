# WORKPKG-MX — lab/** 13 項收斂（對照最新證據＋補缺口）

- 工作包：MX｜目錄：lab/**｜日期：2026-12-16
- 項目：0.3、0.20、1.11、1.11a、1.13、1.13a、1.13b、1.13d、1.14、1.15、1.25、1.27b、1.55（13 項）
- 做法：讀 STATUS-MATRIX 13 列（17:53 v10 快照）＋最新 WORKPKG 證據（FR／HY／HZ／JU／IV／KG／II／LJ／LP／JM／ET 等）→ 已覆蓋者註「建議升完成」；仍有缺口者於集群實測補缺口（只動 lab/**）
- 限制遵守：**未改 STATUS-MATRIX.md**；只新增 `lab/MX-LAB-VERIFY.md` 與本檔；模型呼叫 ≤50

---

## 一、逐項裁決

| # | 項目 | 矩陣現況 | 最新證據 | 本包動作 | 裁決 |
|---|---|---|---|---|---|
| 1 | 0.3 RKE2 細節定案 | 部分（6 項待實測） | WORKPKG-C／RKE2-FINAL-DECISION | **本輪 SSM 實測**：版本 v1.37.3+rke2r1 ✅、etcd-s3 無金鑰＋S3 快照實寫 ✅、NodeRestriction 在 apiserver 參數 ✅、canal HelmChart values 路徑 ✅；SA-issuer S3／system-default-registry 記錄為正式環境範疇偏差 | **建議升完成**（附偏差註記） |
| 2 | 0.20 控制節點 LT／etcd 卷／user-data | 部分（未 apply） | WORKPKG-LJ（token 注入工業化） | 無（apply＝重建控制平面，超出 lab/** 且高風險） | 維持部分（備註：LJ 已強化 userdata 契約） |
| 3 | 1.11 三台工作節點 | 部分 | WORKPKG-LJ／GW／DQ | **本輪實測**：3 worker Ready ✅、IMDSv2 required ✅（5/5）；發現 hop limit=2 與 DoD「hop limit 1」不符（見驗證檔 §4） | 維持部分（ASG 未 apply、attestor 未部署、hop limit 偏差待裁決） |
| 4 | 1.11a 儲存與映像上限 | 部分 | WORKPKG-IV（17:15 集群側實測） | 無（殘餘缺口在 hwyuan-infra worker 硬化＋hwyuan-gitops LimitRange 模板，非 lab/**） | 維持部分（備註：IV 已實測驱逐threshold／寫爆／LimitRange 機制） |
| 5 | 1.13 Kata privileged | 未開始 | WORKPKG-FR（CapEff=000001ffffffffff 等） | 無 | **建議升完成** |
| 6 | 1.13a 卷語意 | 未開始 | WORKPKG-FR／HY／JU | 無 | **建議升完成**（附 Memory emptyDir sizeLimit 缺陷註記→known-issues） |
| 7 | 1.13b 客體核心能力 | 未開始 | WORKPKG-FR／HZ／**LM（已回填②）** | 無 | **建議升完成**（附 systemd-as-PID1  minor 残留） |
| 8 | 1.13d overhead 校準 | 部分 | WORKPKG-HZ／JU（263.6 MiB、RC 維持） | 無 | **建議升完成** |
| 9 | 1.14 效能基準 | 部分 | WORKPKG-FR／HY／**LP（定價估算 K=1.2 已交）** | 無（③裁決屬 owner） | 維持部分（備註：①②數據齊、③估算已交待裁決） |
| 10 | 1.15 Kata＋EBS＋Calico | 部分（②NP 未測、③結論反轉） | WORKPKG-HY／JU | **本輪實測補 ②**：namespaced NP 對 Kata Pod 生效（T1 200→T2 deny timeout→T3 200，測畢刪 ns） | **建議升完成**（附註：③ IMDS 可達結論反轉、封鎖歸 1.19a） |
| 11 | 1.25 專屬節點 LT | 部分 | WORKPKG-KG（validate/plan/DryRun ✅） | 無（硬缺口 AMI=null 在 hwyuan-infra/terraform，非 lab/**） | 維持部分（備註：KG 已補 DryRun 證據；apply 待 AMI＋配額裁決） |
| 12 | 1.27b 專屬節點憑證交付 | 部分 | WORKPKG-II（憑證盤點 11 項＋VXLAN 偽造來源 6 變體實測） | 無 | **建議升完成**（附註：R13 回填屬矩陣整合、WireGuard Lab 不適用=canal） |
| 13 | 1.55 端到端驗收 | 部分 | WORKPKG-DA（副本分布）／JM（1.54 rebalance 實測）／AY（控制重啟） | **本輪補缺口**：demo ns 新增 redis＋postgres（gp3 PVC，持久性實測 42 跨 Pod 重啟存活）；whoami HPA 修復（原 `<unknown>`）＋**扩容 2→5／缩容 5→2 實測** | 維持部分（殘餘：CA 自動加入待 1.4/LH、控制關機演練、截圖存證） |

## 二、升列建議（供矩陣整合者套用，本包不改 STATUS-MATRIX.md）

建議升「完成」7 項：**0.3、1.13、1.13a、1.13b、1.13d、1.15、1.27b**
- 0.3：附註「SA-issuer S3／system-default-registry 為正式環境範疇，Lab 記錄偏差；bootstrap-token-agent-only 為文件層結論」
- 1.13a：附註「Memory emptyDir sizeLimit 缺陷（HY）列 known-issues」
- 1.13b：附註「systemd-as-PID1 minor 残留（LM）」
- 1.15：附註「③ IMDS 可達（HY 實測）、封鎖歸 1.19a；② namespaced NP 本輪補測通過（MX）」
- 1.27b：附註「R13 回填屬矩陣整合；WireGuard Lab 不適用（canal）」

維持「部分」6 項：0.20、1.11、1.11a、1.14、1.25、1.55（殘餘缺口歸屬已於上表明示，多屬 hwyuan-infra／hwyuan-gitops／owner 裁決，非 lab/** 可解）

## 三、改了哪些檔

| 檔案 | 動作 |
|---|---|
| `lab/MX-LAB-VERIFY.md` | **新增**（實測證據：0.3 六項、1.15② NP 測試、1.55 缺口補測、1.11 IMDS 發現、集群變更清單＋回復方式） |
| `docs/WORKPKG-MX.md` | **新增**（本檔） |
| 集群（非檔案） | demo ns 新增 redis／postgres＋PVC、whoami 加 resources（HPA 修复）、wpmx-np-test ns 測畢已刪、loadgen 已還原 — 詳見驗證檔 §5 |

未改：STATUS-MATRIX.md、任何既有 lab 檔、hwyuan-infra／hwyuan-gitops／hwyuan-operators。

## 四、驗證聲明

- 集群操作均通過：kubectl 实測（demo ns 8 pods 就緒、PVC Bound、HPA 扩容/缩容、NP 三階段）、SSM 唯讀（control config.yaml／apiserver 參數）、AWS CLI 唯讀（IMDS MetadataOptions 5 節點）
- 所有實測數據存於 `lab/MX-LAB-VERIFY.md`，可重現（指令與結果並列）
- 未寫入任何金鑰／憑證；postgres 密码为 lab 假值、非真實凭据
- 未刪除／搬移任何既有檔案或工作負載

## 五、合規聲明

- 本包遵守「只動 lab/**」：檔案變更僅 `lab/MX-LAB-VERIFY.md`＋`docs/WORKPKG-MX.md`（WORKPKG 報告慣例）
- 未改 STATUS-MATRIX.md；升列僅以「建議」形式記錄於本檔 §二
- 集群變更全部記錄＋可回復（驗證檔 §5）；測試資源測畢即刪
- 模型呼叫使用約 38／50，未超限
