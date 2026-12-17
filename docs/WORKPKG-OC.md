# WORKPKG-OC：docs/phase3 未完 19 項對照＋補缺口

- **日期**：2026-12-16（Asia/Taipei）
- **範圍**：19 項——3.1、3.1a、3.2、3.3、3.4、3.5、3.6、3.7、3.8、3.9、3.10、3.12、1.64、2.8、2.9、2.10、2.11、1.48、2.1b
- **做法**：讀 STATUS-MATRIX v11 該 19 列＋最新 WORKPKG（KW 19:06、MD 19:33、IQ 19:37、LL 18:43、LO 18:45、NF 18:44、CB／LD／LC 等）→ 逐項判定；文件缺口以「只增不刪」追記回填（`docs/phase3/**` 及相關 docs）。
- **限制遵守**：⚠️ Lab 已於 19:26 中斷（console 504、session 到期）——本包 **未執行任何 kubectl／aws 叢集操作**，判定全以 repo／docs 一手證據為準；**未改 STATUS-MATRIX.md**（sha256 與開工前基線一致）；未刪除或搬移任何檔案；未寫入金鑰。
- **与前包差異**：本包 19 項含 **2.10**、不含 3.11（WORKPKG-MY 之 19 項含 3.11 而無 2.10）；以任務指派清單為準。

---

## 一、逐項判定（19 項）

判定基準：DoD 未全達即「部分」，並列具體未達項；升等與否僅為建議，矩陣由治理包（NV／上层）套用。

| # | 項目 | 判定 | 依據與未達項（來源包） |
|---|---|---|---|
| 1 | 3.1 租戶隔離自動化測試 | **部分（維持）** | EE 重跑 PASS（FAIL=0、NOTE=11）＋VAP privileged 拒絕；GW BL-054 deny-all GNP 六探測全 timeout；HN 1.19a 5/5 PASS；HP 第 3 支 security-admission workflow；LL 補測：NP ingress 隔離有效、GNP egress 封 IMDS 對 Kata Pod 生效（PASS）。**未達**：3 支 CI workflow repo 未 push（GitHub 端未生效）；正式租戶 ns（cert-demo／demo／hwyuan-portal）無 NP／GNP；VXLAN 節點級與 Kyverno 停擺時 VAP 未測（EE／HP／LL） |
| 2 | 3.1a 外部暴露掃描 | **部分（維持）** | EE 以新 IP 重跑 20 項 FAIL=0／WARN=0；EG admin 未登入 302→登入頁；BR `exposure-scan.yml` 週排程 cron＋試跑通過、managed runner 出口 IP 不在 SG 允許清單（補齊原複掃限制）。**未達**：repo 未 push（排程未生效）；清單外 IP 之正式複掃收尾未做；掃描結果→SNS 串接未做（EE／BR／EG） |
| 3 | 3.2 外部滲透測試 | **部分（維持）** | BP 內部滲透 32 項 0 FAIL／10 FINDING；DO 修 S7-1 SSRF（高）；JG live：JWT 驗簽有效、X-Test-Sub 後門已封、ALB／WAF 過濾通過；**MD 修 JG-01（高，XFF 限流繞過）／JG-02（中）／JG-04／JG-08，部署 `lab-amd64-v7`，經 ALB live 重測 15/15 PASS（19:26，Lab 中斷前最後一次成功量測）**——Lab 範圍內高風險已全數修復。**未達**：DoD「外部滲透測試」（第三人外部視角）未執行；JG-03（catalog 未认证，低）設計意圖待確認；RESULTS.md 與探測腳本 assertion 未同步 MD 修復（MD §7.1，腳本屬 code 不在本包範疇） |
| 4 | 3.3 映像相容性測試 | **部分（維持）** | AX 9/9 Running；BU 第二輪 10 映像（9/10 Running）；IB／KF 5 節點（含 KVM）再驗、IB 發現 `/dev/kvm` 存在（AV 阻塞根因解除）；**KW 完成 1.2-C 前 100 名官方映像全量 crane 靜態檢查 100/100 PASS**（multi-arch 99/100、含 arm64 95/100）。**未達**：部署抽樣之成功率 DoD 指標未達（靜態檢查≠部署實測）；五來源覆蓋未達（R4 自架 registry 未測、R5 僅 describe）；KW 發現 5 映像無 arm64→排程控制需求移交 3.4（KW／AX／BU／IB／KF） |
| 5 | 3.4 特殊映像測試 | **部分（維持；鄰升候選）** | 准入拒絕案例全 PASS（privileged／docker.sock／hostNetwork／hostPath／非允許來源映像）；受控 ns privileged 可跑；GPU pod 正確 Pending；KF／IB 特殊映像十案於 5 節點重跑、每類至少 2 代表映像。**未達**：DoD「各 2 代表映像＋5 持久化映像」覆蓋未滿；jenkins 持久化集群復驗差 1 項（MY 標鄰升候選）；GPU 僅 Pending 驗證、無實算（IB／KF／MY） |
| 6 | 3.5 混沌測試：控制節點 | **部分（維持）** | AY 兩輪 SSM `systemctl restart rke2-server` 實測（租戶服務零中斷、readyz 全程 OK）；IK 安全演練 cordon 10 分 07 秒零失敗（17 取樣全過）。**未達**：該法不終止控制面容器→真正 API 中斷／RTO／計費補齊之 DoD 強度判準無法驗證（需停 EC2，任務限制不得真停）（AY／IK） |
| 7 | 3.6 混沌測試：AZ 故障 | **部分（維持）** | JI 監測模式 cordon 單節點觀察後恢復。**未達**：真 AZ 故障演練（停 AZ b／c）未做；AY 評估「不做」理由（control 與 worker-3 同在 us-west-2c）與 JI 實測 zone label 全有值（3 AZ）之記載并存，chaos-tests.md 已並記（AY／JI／MY） |
| 8 | 3.7 壓力測試 | **部分（維持）** | AY 輕量壓測三輪（錯誤率 0%；p95 585ms 超【推定】門檻）；HI 容量壓測：8 個 busy-loop Pod 各 100–101% of limit（CFS 節流精確生效）、密度假設下修為 8–12（共享池）／上限 14–17。**未達**：正式壓測未執行（DiskPressure 中斷史）；擴縮鏈路（HPA→CA→attestor）無法測——CA／attestor 未部署、`ec2:RunInstances` explicit deny（AY／HI／JO） |
| 9 | 3.8 災難復原演練 1：叢集重建 | **部分（維持）** | BQ 備份機制驗證（etcd snapshot＋Velero backup／restore dry-run）；LI 腳本對現況更新、bash -n＋DRY_RUN=1 全程 RC=0。**未達**：完整集群重建未做（破壞性，任務限制）（BQ／LI） |
| 10 | 3.9 災難復原演練 2：資料還原 | **部分（維持）** | BQ etcd restore＋Velero restore dry-run 通過；CC 修正 4 處不一致。**未達**：LQ 判定還原腳本 **NO-GO**——內容停在 BQ 發現錯誤前版本，CC 標註未解事項（L29、L94–97）＋新增 #5–#8 全在，演練前必須先修；完整 cluster-reset 還原未做（BQ／CC／LQ） |
| 11 | 3.10 成本模型 | **部分（維持）** | cost-model.md 重算完成（$277/月一致）；pricing.md v2（LR §8：六方案建議價＋敏感度＋損益兩平）；GW BL-029 配額交叉驗證（shared-std 等超編 4.2–5.8 倍）；JY EZ 實測基準＋5 節點＋m8i 成本更新。**未達**：Pricing Calculator 正式 estimate 未做；六方案建議價【推定、未拍板】——拍板待 owner；BL-029 配額修訂未完成（AH／CV／GW／JY／LR） |
| 12 | 3.12 上線檢查與公開 | **部分（維持）** | launch-checklist.md 31 項；JK 逐項 verify（4 項升級）；MH 補 §7 Runbooks。**未達**：DoD 六項（條款上線、PSL、監控告警齊全、備份驗證、金流正式、console 對外開放）未全達——法律 4 項❌、金流❌；計費 DB 比對未做、真停機未執行；Learner Lab 已撤銷、公開上線面緩議；本包另更正 SSRF／IAM 項之過時狀態（BP／DO／JG／MD 已完成，詳 §二-7）（CL／JK／MH／MY） |
| 13 | 1.64 compose 相容性 | **部分（維持）** | J F1–F5 全實測（F4 9/10＝缺陷 J-1；F3 10/10）；**IQ 收尾：stack chart 0.2.0→0.3.0，helm lint --strict 0 failed、helm unittest 36 tests 全 PASS、`go test ./compose-converter/` 40 PASS（含 compat 10 fixtures）**。**未達**：DoD「以 awesome-compose 範例自動部署並檢查健康」未執行——compose-converter 無 CLI、portal convert 輸出 schema ≠ chart values schema（自動部署路徑無實作）；Test C（Pod 級實部署）因 control plane i/o timeout 未完成、19:26 後無法補驗；缺陷 J-1（`x-hwyuan` 擴充欄位遭上游丟棄）未解（J／IQ／MY） |
| 14 | 2.8 Sysbox 評估 | **部分（維持）** | LD 完成 Sysbox 側專屬節點實測：CE v0.7.2 装於 `hwyuan-worker-kvm`（m8i.large）、**stock kernel 7.0.0-1021-aws 免補丁**、KVM 非必需；8 項矩陣：alpine ✅、dind 標準 entrypoint ❌、巢狀 none ✅、巢狀 bridge ⚠️、巢狀 host ❌、Pod sysctls ❌；稳態内存 43Mi vs Kata+dind 227Mi（≈5 倍）。**未達**：巢狀容器網路不相容→核心用例（dind on Sysbox）不成立；密度壓測、Kyverno 互動、上游維護狀態未測。結論维持 Kata＋dind 為 default，Sysbox 僅when 巢狀容器不需對外網路或内存密度敏感時引入——與矩陣 v11（NV）判定一致（LD／IE／KF／LP／IB） |
| 15 | 2.9 Spot 共享池 | **部分（維持）** | JO 評估＋dry-run 通過（priority expander 改法 client／server dry-run 全過、RBAC 已預留 ConfigMap）。**未達**：Spot Fleet 探針 `IamFleetRole` invalid＋Lab 不能建 IAM role（雙重阻塞）；Spot 排程實際導入未做（JO／MY） |
| 16 | 2.10 EFS 跨 AZ 共享卷 | **部分（維持；MC #8 降等確認）** | CB 跨 AZ E2E 屬實：EFS `fs-03c0dd792405db57b`＋3 mount target（2a／2b／2c）、CSI helm 5.0.0、PVC Bound、跨節點跨 AZ 雙向讀寫通過。**未達**：DoD 核心「Kata 內可用性與效能」未實測（Kata pod 內掛 EFS 未測、fio／dd 未做）；動態 provisioning 未測；成本模型未記錄——`efs.md` §7 原自述「維持未完成状态」與矩陣「完成」矛盾已由 MC #8 降等，本包已回填 §8 消除矛盾（CB／MC／MY） |
| 17 | 2.11 Argo CD 效能調校 | **部分（維持）** | KX 500 App 壓測完成（dummy ApplicationSet）：reconcile 首輪平均 1.39s、穩態 0.93s、P50＜1s／P95＜4s；controller 内存峰值 844Mi（遠低於 4GiB）；集群 worker CPU 瞬時 92%。**未達**：DoD「2,000 個測試 Application」未達（僅 500）；ServiceMonitor 長期抓取未接入；sharding 未觸發（KX／MY） |
| 18 | 1.48 濫用防護基線 | **部分（維持）** | ID：告警訂閱者已補（兩 topic 各一筆 SQS 訂閱已確認＋queue policy；端到端投递實收完整 payload ×3）；JN：abuse-worker 50 tests passed＋檢舉 API→信任狀態機→worker→SNS 全線實測；JJ：GuardDuty 3 筆真 finding（含 1 筆 sev 8.0）、分流規則 ENABLED。**未達**：DNS Firewall（Lab `route53resolver` 權限被拒）、Runtime Monitoring agent 未部署、email 訂閱待人工確認、abuse-worker 常駐 consumer 未部署（ID／JN／JJ／MY）；本包已更正 abuse-baseline.md §1.2 過時敘述（JK 原留主 agent） |
| 19 | 2.1b AWS Backup 跨帳號跨 Region | **部分（維持；LC 已實作＋實測）** | LC：vault×2（us-west-2 主＋us-east-1 DR）、plan（daily＋cross-Region copy）、selection×2（RDS＋8 EBS）；**9/9 backup jobs COMPLETED**；跨 Region copy 成功（2 GiB snapshot）；EBS 還原演練成功（兩 Region 各一、驗證後刪除）。**未達**：DoD「複製到**備份帳號**」——Lab 單帳號結構性不可能（需 owner 第二帳號）；RDS 還原 3 次失敗（`storageencrypted`／`vpcsecuritygroups` 未識別欄位＋Multi-AZ 不允許指定 AZ）依「失敗 3 次停手」暫停，修正方向已記錄；us-west-1 被封鎖；持續性排程／Terraform 化／runbook 回填未做（LC／NV／MY） |

**小結**：19 項全數维持「部分」，與矩陣 v11 一致；無項目達升等條件（各項未達點均為 Lab 硬限制或尚未執行之 DoD 实质項目）。鄰升候選维持 MY 原判：3.4（差 jenkins 持久化集群復驗 1 項，需 Lab 恢復）；3.2 之高風險修復已全數完成（MD），但「外部滲透測試」本質上無法在 Lab 内完成。

---

## 二、本包檔案修正（只增不刪，全部為「更新」追記節）

1. `docs/evaluations/sysbox.md` ＋§8：LD 實測回填（安装可行性、kernel 免補丁更正、8 項相容矩陣、内存 43 vs 227Mi、§5 逐項狀態、結論维持 Kata＋dind）。LD §8.2 原明示此回填属後續工作包。
2. `docs/evaluations/efs.md` ＋§8：CB 跨 AZ E2E 實測回填（資源 ID、Bound、雙向讀寫；Kata 内挂载與效能仍未測之明確標記），消除 §7「無實測數據」與矩陣之矛盾。
3. `docs/evaluations/aws-backup-cross-account.md` ＋§8：LC 實作＋實測回填（vault／plan／selection、9/9 jobs、跨 Region copy、EBS 還原演練；RDS 還原 3 敗與修正方向、跨帳號 Lab 不可能、us-west-1 封鎖），§7 驗收 1／3／4 已達成之標記。
4. `docs/phase3/image-compat-plan.md` ＋§5：KW 1.2-C 全量 100/100 PASS 更正（原「未完成」記述）、IB／KF 5 節點再驗、arm64 缺口 5 映像移交 3.4、3.3／3.4 判定。
5. `docs/phase3/pentest-scope.md` ＋§9：MD 修复回填（JG-01／02／04／08 已修、`lab-amd64-v7` 部署、live 15/15 PASS、Lab 中斷時點），DoD 判定更新（Lab 範圍内高風險 0 項；外部滲透未做→3.2 维持部分），§8 原表保留。
6. `docs/pentest/RESULTS.md` ＋更新節：10 項發現之修復狀態表（#1／#2 已修、#7 前端侧已修、其餘未解），並註明探測腳本 assertion 未同步（移交）。
7. `docs/phase3/launch-checklist.md`：SSRF／IAM 高風險項追加 OC 狀態行——原記「❌S1／S2 未測、§8 回填表空白」已過時（§8 早有回填表；BP／DO／JG 已測、MD 已修高風險），標為「🟡→Lab 範圍内可記 ✅（有條件）」，殘存外部滲透與 JG-03。
8. `docs/ISOLATION-TEST.md` ＋更新節：LL NP／GNP IMDS 實測回填（NP ingress 有效、egress 擋不了 IMDS；GNP 封 IMDS 對 Kata Pod PASS；1.15 可升完成之建議），3.1 判定不变之理由。
9. `docs/abuse-baseline.md` ＋更新節：§1.2「abuse-worker 尚未實作／無訂閱者」過時敘述更正（ID／JN 證據），1.48 维持部分。
10. `docs/phase3/compose-compat-plan.md` ＋§6.3：IQ chart 0.3.0 收尾回填（lint／unittest 36 PASS／go test 40 PASS）、Test C 受阻、1.64 自動部署路徑缺口（無 CLI、schema 不匹配）、缺陷 J-1 未解。

---

## 三、驗證

- `STATUS-MATRIX.md` sha256 比對開工前基線（`~/.hermes/profiles/mian/cache/scratch/matrix-before.sha`）：**一致，未改動**。
- 10 個修正檔全部「只增不刪」：行數僅增加（+1～+19 行／檔），無任何既有行被改寫或刪除（追記節均為新增段落）。
- 全部回填標記（「WORKPKG-OC 對照回填」等）以程式確認存在於各目標檔。
- 未執行任何叢集／AWS 操作（Lab 19:26 中斷，遵守限制）；未寫入任何金鑰、憑據、token。
- 未刪除或搬移任何檔案。

## 四、未解／移交

1. **3.2**：外部（第三人）滲透測試——正式環境＋預算核定後執行；`docs/pentest/` 探測腳本 assertion 同步 MD 修復（code 範疇，移交後續包）；JG-03 catalog 設計意圖待 owner 確認。
2. **3.4**：jenkins 持久化集群復驗（鄰升候選，需 Lab 恢復）；arm64 缺口 5 映像之排程控制設計。
3. **3.9**：還原腳本 NO-GO 四＋四處未解（L29、L94–97、#5–#8）——演練前必修。
4. **3.10**：Pricing Calculator 正式 estimate、六方案價格拍板（owner）、BL-029 配額修訂。
5. **3.12**：法律 4 項、金流、計費 DB 比對、真停機；SSRF／IAM 項之勾選由 owner 依 §二-7 狀態行決定。
6. **1.64**：自動部署路徑實作（converter CLI 或 portal schema 對齊）＋Test C 補驗（需 Lab 恢復）；缺陷 J-1。
7. **2.1b**：RDS 還原重試（剔除 `AvailabilityZone`、`MultiAZ="true"`，1 次呼叫可驗）；跨帳號需 owner 第二帳號；Terraform 化、runbook 回填。
8. **2.10**：Kata pod 内掛 EFS＋fio／dd 效能（需 Lab 恢復）；動態 provisioning。
9. **1.48**：DNS Firewall 權限、Runtime Monitoring、email 人工確認、常駐 consumer。
10. **通用**：3 支 CI workflow 與 exposure-scan.yml 之 repo push（GitHub 端生效）——repo 慣例為純檔案寫入、未提交未推送，屬 owner 決策。
