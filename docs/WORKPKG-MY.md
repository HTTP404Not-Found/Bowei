# WORKPKG-MY：docs/phase3 未完 19 項對照最新證據＋缺口修補

> 日期：2026-12-16（Asia/Taipei，晚間）｜執行者：Hermes subagent（工作包 MY）
> 範圍：STATUS-MATRIX 19 列（1.64、1.48、2.1b、2.8、2.9、2.11、3.1、3.1a、3.2、3.3、3.4、3.5、3.6、3.7、3.8、3.9、3.10、3.11、3.12）逐列對照第九版矩陣之後產出之最新 WORKPKG（GI–MP 系列，16:25–18:15）與 phase3／相關 evidence 文件現況；有缺口者就地修補文件。
> 限制遵守：**未修改 STATUS-MATRIX.md**（依任務指示）；未刪除或搬移任何檔案（全部為只增不刪之回填／追記）；未寫入任何金鑰；未執行任何集群端或 AWS 寫入操作（本包為純文件對照＋回填）；本包產出＝本檔＋下列 12 個文件回填。

## 一、結論總表（19 項逐列判定）

| 任務 | 矩陣狀態 | 最新證據（第九版後） | 本包判定 | 本包动作 |
|---|---|---|---|---|
| 1.64 compose 相容性 | 部分 | J：F1–F5 全測（F4 9/10＝缺陷 J-1；F3 10/10 非阻擋） | **維持部分**——DoD「自動部署並檢查健康」未執行；J-1 未解 | 回填 `phase3/compose-compat-plan.md` §6.2（原「待回填」空表→J 實測結果） |
| 1.48 偵測與自動處理 | 部分 | ID（17:00）：SQS 訂閱×2 已確認＋端到端投递×3＋自動處理實測；JN（17:30）：abuse 全線實測通過 | **維持部分**——DNS Firewall（Lab 權限拒）、Runtime Monitoring（Lab 未部署）、email 訂閱人工確認、常駐 consumer 未部署 | 回填 `abuse-baseline.md` §6（原 §4 缺口清单已过時） |
| 2.1b AWS Backup 跨帳號跨 Region | 部分 | W 評估：單一 Lab 帳號本質上無法完成（無備份帳號、僅 us-west-2、不得建 IAM role） | **維持部分**（評估文件完備、無新證據；屬正式環境任務） | 無（`evaluations/aws-backup-cross-account.md` 已完備，無缺口可修） |
| 2.8 Sysbox 節點池評估 | 部分 | IE／LT／KF／LP：Kata＋dind 對照側已有集群實測與成本數據；Sysbox 側仍全【未實測】 | **維持部分**——Sysbox 本體未測 | 回填 `evaluations/sysbox.md` §7（對照側實測數據追記） |
| 2.9 Spot 共享池 | 部分 | JO（17:28）：実作不可能（`ec2:RunInstances` explicit deny）；priority expander 設計 dry-run 通過（7 物件） | **維持部分**——DoD 兩項均未達；屬正式環境任務 | 回填 `evaluations/spot-shared-pool.md` §10 |
| 2.11 Argo CD 效能調校 | 部分 | IG（評估）＋KX（17:51）：500 App 壓測完成（P50＜1s、P95＜4s、峰值 844MiB） | **維持部分**——DoD 指定 2,000 App 未跑；ServiceMonitor 未接入 | 回填 `evaluations/argocd-performance.md` §9 |
| 3.1 租戶隔離自動化測試 | 部分 | HP：第 3 支 CI workflow＋偽造節點 PASS＋標籤竄改 7/7 PASS＋VXLAN NOTE；HN：正式版 GNP 5/5 DoD PASS；GW BL-054：deny-all GNP 隔離成立 | **維持部分**——repo 未 push（GitHub 端未生效）、正式租戶 ns 無 NP/GNP、VXLAN 節點級與「Kyverno 停擺時 VAP」未測 | 回填 `ISOLATION-TEST.md`「更新」節（DoD 差距表逐項更新） |
| 3.1a 外部暴露掃描 | 部分 | EG：admin 未登入 302→Cognito（DoD 項有證據）；ID：SNS topic×2＋SQS 訂閱；BR／HP：排程 workflow 3 支 | **維持部分**——排程未 push、清單外 IP 複掃未做、S3 直接存取檢查未測、掃描→SNS 串接未做 | 回填 `EXPOSURE-SCAN.md`「更新」節 |
| 3.2 外部滲透測試 | 部分 | JG（17:43）：live 滲透執行完成——8 發現（高 1：JG-01 A9 XFF live 仍可利用／中 1／低 3／INFO✓3）；DO 修 S7-1、HW 修 A9（程式碼層） | **維持部分**——DoD「高風險項目全數修復」未達（JG-01 高、部署映像過舊未修復）；外部（第三人）滲透仍未執行 | 回填 `phase3/pentest-scope.md` §8 結果表（原全空） |
| 3.3 映像相容性（Linux） | 部分 | IB（16:54）：KVM 節點 6/6 全 Running＋traefik NotFound 根因解除（BU 未解 1 結案） | **維持部分**——DoD「前 100 名全量靜態檢查」未完成、R4 未測、R5 僅 describe 層級 | 回填 `phase3/image-compat-plan.md` 第三／四輪回填節 |
| 3.4 特殊映像測試 | 部分 | KF（17:43）：DoD「各 2 個代表映像」**全數達成**（5 類＋multi-arch＋准入拒絕 5/5）；IE：持久化 4/4（pg／mysql／mariadb／mongo）通過；LT：jenkins 阻塞 bug 已修（模板層＋unittest） | **維持部分（緊鄰候選）**——jenkins 持久化集群重驗未做（LT 修復待驗）、G2 device plugin 注入不可測（無 GPU 節點） | 同上（image-compat-plan.md 一併回填 3.4 段） |
| 3.5 混沌：控制節點 | 部分 | IK（16:59）：cordon 安全演練 10 分 07 秒、17 取樣全過、20 路徑全程 200、零驱逐 | **維持部分**——DoD 強度判準（真停機 API 中斷、RTO、計費／事件補齊）在「不得真停 EC2」限制下無法驗證（AY／IK 一致） | 回填 `phase3/chaos-tests.md` §3.5 補充演練節 |
| 3.6 混沌：AZ 故障 | 部分 | JI（17:25）：cordon AZ-b 唯一節點、32/32 取樣全 200；**zone label 全有值（推翻旧記載「全空」）**、Lab 實為 3 AZ 分佈 | **維持部分**——真 AZ 故障（停全部節點）與控制節點跨 AZ 重建在 Lab 不可行；portal 單副本集中 2b 之拓撲風險實證 | 回填 `phase3/chaos-tests.md` §3.6 監測模式演練節（含旧限制 #3 更正） |
| 3.7 壓力測試 | 部分 | HI（16:37）：容量壓測——排程上限 39/44、容量公式四臺全吻合、「10–20 租戶/節點」假設不成立（實測 7–14） | **維持部分**——DoD 擴容鏈路（HPA→CA→attestor、Pending→Ready）無法測（CA／attestor 未部署、0 ASG） | 回填 `phase3/chaos-tests.md` §3.7＋`phase3/stress-test-plan.md` §7 |
| 3.8 災難復原 1：叢集重建 | 部分 | LI（17:49）：rebuild 腳本對現況更新＋`DRY_RUN=1` RC=0；MH 複驗通過 | **維持部分**——真 destroy→重建未做（Lab 5 節點手動 launch、不在 terraform 管理內，destroy/apply 不等價演練語義）；Argo 500 App 全 OutOfSync 基線差距 | 回填 `phase3/dr-drills.md`「更新」節 §3.8 |
| 3.9 災難復原 2：資料還原 | 部分 | **IO（17:00）：etcd-s3 自動快照管線已 live**（首份快照 10:00 UTC 準時上傳成功）——推翻旧記載「未安裝」；JS：快照完整性驗證通過；LQ（17:59）：還原腳本 dry-run RC=0 | **維持部分**——真 cluster-reset 還原＋Velero 租戶還原＋RTO／RPO 量測未做（無獨立 etcd 卷、無跨 Region token、破壞性）；還原腳本 vs 現況仍有 8 處不符待修 | 回填 `phase3/dr-drills.md`「更新」節 §3.9（含旧叙述更正） |
| 3.10 成本模型與定價 | 部分 | JY（17:43）：cost-model.md 已更新（$440.87／月基準、5 節點實測）；LR（17:59）：pricing.md v2 §8（六方案建議價、毛利、兩平點）；LP：Kata overhead 係數 K=1.2 | **維持部分**——Pricing Calculator 正式估算未做（API 遭拒、用第三方 aggregator＋實測）；**定價未拍板**（BL-090、owner 決策） | 無（cost-model.md／pricing.md 已由 JY／LR 更新到位，無文件缺口） |
| 3.11 Runbooks | 部分 | **JJ（17:55）：10 份 runbook 全部對 2026-12-16 Lab 現況逐份驗證＋修正 26 處＋升版**（9 份 v1.2、etcd-restore v1.3）；MH（18:14）：etcd-restore／rke2-upgrade 再回填升版 | **建議升完成（有條件）**——DoD 八項 runbook（server 替換、etcd 還原、RKE2 升級、attestor 拒絕、映像匯入失敗、租戶停權、濫用處理、Windows 節點故障）全數存在且經兩輪對現況驗證；残留僅 etcd-restore 1 處【推定，待實測確認】＋Lab 無法演練之程序已標【未在 Lab 實測】附原因 | 無文件缺口（runbooks 已由 JJ／MH 更新；本列判定記錄於本檔） |
| 3.12 上線檢查與公開 | 部分 | JK（17:30）：31 項逐項 LIVE 複核（7✅／12🟡／12❌；4 項升級）；MH（18:11）：補 §7 狀態行 | **維持部分**——簽署結論「仍不得簽署正式對外開放」（法律 4 項全❌、金流❌、多項需使用者確認） | 無（launch-checklist.md 已由 JK／MH 更新到位） |

**統計**：19 項中——建議升完成 1（3.11，有條件）；維持部分 18（其中 3.4 為緊鄰候選，差 jenkins 持久化集群重驗一项）。所有「維持部分」均有具體未達 DoD 項目或 Lab 硬限制，符合第九版「升等 0 項」之審慎基準；本包未擅自升等任何列。

## 二、本包修改檔案清單（13 檔：1 新增＋12 回填；全部只增不刪）

| 檔案 | 动作 | 內容 |
|---|---|---|
| `docs/WORKPKG-MY.md` | **新增** | 本檔 |
| `docs/phase3/compose-compat-plan.md` | 回填 | §6.2「待回填」空表→J 包 F1–F5 實測結果＋J-1 缺陷單＋DoD 差距註記（1.64） |
| `docs/abuse-baseline.md` | 追加 §6 | ID／JN／JJ 後補齊項目（訂閱、投递、自動處理、live finding）＋殘存缺口（1.48） |
| `docs/evaluations/sysbox.md` | 追加 §7 | Kata＋dind 對照側實測數據（IE／LT／KF／LP）＋KVM 硬件到位（2.8） |
| `docs/evaluations/spot-shared-pool.md` | 追加 §10 | JO 実作嘗試結果（RunInstances deny、dry-run 通過、前提缺口）（2.9） |
| `docs/evaluations/argocd-performance.md` | 追加 §9 | IG 評估修正＋KX 500 App 壓測數據回填＋DoD 差距（2.11） |
| `docs/ISOLATION-TEST.md` | 追加「更新」節 | DoD 差距表逐項更新：GW／HN／HP／KF 證據（偽造節點、標籤竄改、映像來源結案；CI 未 push 等）（3.1） |
| `docs/EXPOSURE-SCAN.md` | 追加「更新」節 | DoD 差距表更新：console／admin 已存在、SNS 已建、admin 302 證據、排程未 push（3.1a） |
| `docs/phase3/pentest-scope.md` | 回填 §8 | 結果表（原全空）→BP／DO／HW／JG／HP 逐範疇結果＋DoD 判定（3.2） |
| `docs/phase3/image-compat-plan.md` | 追加回填節 | 第三／四輪（IB／KF／IE／LT）：3.3 traefik 結案、3.4 DoD 達成、持久化 4/4、准入政策現況變化（3.3／3.4） |
| `docs/phase3/chaos-tests.md` | 追加 3 節 | §3.5 IK cordon 演練、§3.6 JI 監測模式演練＋zone label 更正、§3.7 HI 容量壓測（3.5／3.6／3.7） |
| `docs/phase3/stress-test-plan.md` | 追加 §7 小節 | HI 容量壓測＋擴容鏈路無法測之理由（3.7） |
| `docs/phase3/dr-drills.md` | 追加「更新」節 | §3.8 LI／MH 腳本狀態＋Lab 限制；§3.9 IO etcd-s3 live 更正＋JS／LQ／JJ 狀態（3.8／3.9） |

> 未修改：`STATUS-MATRIX.md`（依指示）、`phase3/launch-checklist.md`（JK／MH 已更新到位）、`cost-model.md`／`pricing.md`（JY／LR 已更新到位）、`evaluations/aws-backup-cross-account.md`（W 版完備）、`docs/runbooks/*`（JJ／MH 已驗證升版）。
> `docs/INDEX.md` 未動：KM（17:36）之 WORKPKG 計數治理後已有 25+ 份新包（JO–MP）未收錄，索引計數由后续治理包統一回收为宜，本包不重複計數以免矛盾。

## 三、驗證

1. **回填內容均引自一手 WORKPKG 證據**（J／ID／JN／JO／KX／IG／HP／HN／JG／IB／KF／IE／LT／IK／JI／HI／LI／MH／IO／JS／LQ／JJ／JK／W），未以推定冒充實測；每處回填標明來源包與時點。
2. **只增不刪原則**：所有修改為追加小節或替換「待回填」空表（compose-compat-plan §6.2、pentest-scope §8 原為空表／空佔位）；歷史敘述以「更正／已过時」註記方式保留，未删除任何原文。
3. **與第九版矩陣判定一致性**：本包 18 項「維持部分」與第九版「升等 0 項、9 項緊鄰候選各有具體未達 DoD」之裁決基準一致；3.11 之升等建議為本包新證據（JJ 10 份逐份驗證＋MH 再升版）所致，屬矩陣備註「【待實測】marks 未驗證」之解除，附條件交上層裁決。
4. 本包未執行任何 kubectl／aws CLI／集群操作；全部判定基於 repo／docs 層證據。

## 四、未解決事項（移交）

1. **3.11 升等裁決**：本包建議「升完成（有條件）」；若上層採「须實際演練」之較嚴口徑，則維持部分（演練受限項已逐份標【未在 Lab 實測】附原因）。
2. **3.4 緊鄰候選**：jenkins 持久化集群重驗（LT 修復後）完成後，3.4 即可升等——建议派一個小型重驗包。
3. **`phase3-dr-etcd-restore.sh` 8 處不符**（LQ §四：bucket 預設、cluster-reset 語法、token 路徑＋5 處新發現）：腳本端修正仍待工作包。
4. **CI workflow 未 push**（isolation-test／exposure-scan／security-admission-test 3 支）： tied to 0.7 repo 建立／push，GitHub 端排程未生效。
5. **JG-01（高）未修復**：部署映像過舊（早於 HW 之 A9 修复）→需重 build／部署後複驗；tied to frontend／backend 映像部署鏈。
6. **INDEX.md 計數落後**：JO–MP＋MY 共 26+ 份未收錄，建議由文件治理包統一回收。
