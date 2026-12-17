# WORKPKG-OB — lab/** 六項未完成對照＋補缺口

- 日期：2026-12-16；範圍：**只動 lab/**（＋本報告）；STATUS-MATRIX.md 未改（v11 基準）
- 約束：Lab 已於 19:26 中斷（`voc-cancel-cred` explicit deny、console 504、kube API 不可達）→ 本包零叢集依賴；模型呼叫約 33/100
- 基準：STATUS-MATRIX v11 六列（L55/L78/L79/L86/L102/L141）＋ WORKPKG-NV（第十一版）／MX／KG／C／LJ ＋ RKE2-FINAL-DECISION ＋ plan/docs/tasks.md DoD 原文
- 驗證證據：`lab/OB-LAB-VERIFY.md`（全部離線：語法、YAML 解析、config 生成模擬、grep 契約、範圍檢查）

## §1 逐項裁決 — 六項全部**維持「部分」**，無升等（理由逐項）

### 0.20 控制節點 Launch Template／etcd 資料卷／user-data — 維持部分
- **lab 端補缺口（已做）**：`lab/control-userdata.sh` — 移除硬編碼公網 IP fallback（舊值 44.247.27.229，Lab 重啟後過期，寫進 tls-san 比不寫更糟）；tls-san 改為 IMDS 公網→私網退回、兩者皆空則 `tls-san: []`（SIM2 驗證）；補 FINAL-DECISION §7 `kubelet-arg` 四條（CF 修正參數：`nodefs.available`、`pod-max-pids`）；補 `node-role.hwyuan.uk/control-plane=true` 標籤（§3；taint 依 FV 裁決不施加）。
- **不升等**：Launch Template／etcd gp3 卷／Terraform 版在 `hwyuan-infra/terraform/lab-cluster/`（非 lab/**，且其 `rke2_version`=v1.31.5+rke2r1 與 Lab 實測 v1.37.3+rke2r1 不一致，LJ-1 未解）；apply＝重建控制平面，Lab 中斷期間禁止。
- 矩陣建議：列內註記「lab 端 userdata 已對齊 FINAL-DECISION §3/§7（OB），待集群恢復實測」。

### 1.11 三台工作節點（真實 EC2） — 維持部分
- **lab 端補缺口（已做）**：`lab/worker-userdata.sh` config.yaml 補 `node-label: hwyuan.uk/pool=shared`（FINAL-DECISION §3 明載之「1.11 殘留項」lab 端機制；正式環境由 node-attestor 標同名標籤，hwyuan-infra worker 模板有同名标签）。
- **不升等**：三 ASG／LT 未 apply（hwyuan-infra）；IMDS hop limit DoD(1) vs Kata 實測需求(2) 衝突待 owner 拍板（MX 已記）；`/dev/kvm` 存在性為執行個體屬性（nested virtualization），`grep -ri kvm hwyuan-infra/` **0 命中** — WORKPKG-C「/dev/kvm 已寫入 userdata 模板」之說法與當前程式碼樹不符，且非 lab/** 可補。
- worker `server:` IP 硬編碼（172.31.8.178）屬 BL-010/BL-056，本包不動（腳本內已加註）。

### 1.25 專屬節點 Launch Templates（Linux） — 維持部分
- **lab/** 無缺口可補**：實作全在 `hwyuan-infra/terraform/modules/dedicated-node/`＋lab-cluster 根模組。
- KG 證據（權威）：`terraform validate` 全過；臨時 harness `plan` 通過（`Plan: 3 to add, 0 to change, 0 to destroy`）；AWS DryRun 回 `DryRunOperation`；唯一硬缺口＝`image_id` 預設 **null**（apply 必失敗）＋`dedicated_node_sg_ids` 預設空。
- 建議：AMI 回填＋plan/apply 屬 hwyuan-infra 後續包；本包僅對照證據、不改矩陣。

### 1.55 四台 EC2 端到端驗收 — 維持部分
- **lab 端補缺口（已做）**：將 MX 實測之 demo ns 固化為可重現 manifest — 新增 `k8s/30-redis.yaml`（redis:7-alpine）、`k8s/40-postgres.yaml`（gp3 1Gi PVC＋PGDATA 子目錄避 lost+found＋lab 假密碼）、`k8s/50-whoami-hpa.yaml`（2–5 副本／CPU 70%）；`k8s/20-whoami.yaml` 補 `resources`（HPA 計算使用率之前提；數值＝MX 實測 patch）。
- **不升等**：五項成功指標（副本分散、HPA 擴縮、第 4 台自動加入與縮回、重新平衡、控制關機演練）全需集群復驗 — Lab 19:26 中斷，MX 實測為中斷前結果、無法復驗；營運畫面截圖存證未做（portal 需登入）。
- 建議：列內註記「manifest 已固化（OB），集群恢復後需 re-apply＋五指標復測」；套用全套時 `50-whoami-hpa.yaml` 與 `hpa-test.yaml` 之 HPA 段**互斥**，二者擇一（檔頭已註明）。

### 1.11a 儲存與映像大小上限 — 維持部分
- **lab 端補缺口（已做）**：`20-whoami.yaml` 補 resources（requests cpu=100m/mem=64Mi、limits cpu=300m/mem=128Mi）；control userdata 之 `kubelet-arg` 現含 `system-reserved=…ephemeral-storage=1Gi`＋`eviction-hard=nodefs/imagefs.available<1Gi`（集群端門檻機制首次落碼，待 apply 實測）。
- **不升等**：LimitRange 預設值與「超過映像大小上限→部署精靈拒絕或導向專屬節點」在 hwyuan-gitops／後端；集群端 eviction 已由 IV 實測、但映像大小上限拒絕未做；根磁碟 ≥50GB/≥30GB 已定案（FINAL-DECISION §5#3）但 Terraform 落实在 hwyuan-infra。

### 1.14 Kata 效能基準 — 維持部分
- **lab/** 無缺口可補**：KVM 節點已存在（`hwyuan-worker-kvm`、`i-0eacd984ee9376403`、**m8i.large**、Nested Virtualization enabled、Ready）但為手動 launch、不在 terraform 內、長期保留待 owner 確認；JU 之 runc/Kata 比較表待硬件復測（集群 Down）。
- 定價係數決定或改 bare metal＝**owner 拍板**（NV §7 同記）。
- 建議：owner 確認 kvm 節點去留與 1.14 路徑（TCG 參考值續用 vs 等待 m8i/bare metal 復測）。

## §2 修改檔案清單（只 lab/**，7 檔程式／manifest＋2 產物）
| 檔案 | 動作 |
|---|---|
| lab/control-userdata.sh | 補丁：移除硬編碼 fallback、tls-san 退回邏輯、kubelet-arg×4、node-label |
| lab/worker-userdata.sh | 補丁：node-label `hwyuan.uk/pool=shared`＋範疇註解 |
| lab/DEPLOY_STATE.md | 補丁：L27 明文 token redact（BL-074；權威來源＝SSM `/hwyuan/rke2-token` 或節點 `/etc/rancher/rke2/token`） |
| lab/k8s/20-whoami.yaml | 補丁：resources requests/limits（HPA 前提） |
| lab/k8s/30-redis.yaml | 新增（MX 實測固化） |
| lab/k8s/40-postgres.yaml | 新增（MX 實測固化，含 lost+found 修正） |
| lab/k8s/50-whoami-hpa.yaml | 新增（MX 實測固化；與 hpa-test HPA 段互斥註明） |
| lab/OB-LAB-VERIFY.md | 新增（本包驗證證據） |
| docs/WORKPKG-OB.md | 新增（本報告，任務要求產物） |

## §3 驗證結果（細節見 lab/OB-LAB-VERIFY.md）
`bash -n` ×2 ✓；YAML 解析（lab/k8s 頂層 7 檔）✓；config 生成模擬 SIM1/2/3 ✓（含 IMDS 全空之 `tls-san: []` 退回路徑）；grep 契約（token 明碼=0、硬編碼 fallback=0、關鍵欄位存在）✓；kubectl dry-run ✗（集群 Down，預期；以解析＋模擬替代）；範圍檢查 ✓（lab/ 恰 7 檔改動、STATUS-MATRIX 未改、lab/** 外零改動）。

## §4 未解決／給矩陣整合者之建議（不改 STATUS-MATRIX，僅建議）
1. **位置欄路徑錯誤**：L78/L102/L141 之「lab（hwyuan-infra/lab）」— 該目錄不存在；建議改「hwyuan-infra/terraform/lab-cluster（＋lab/）」或「lab/（lab 端）＋hwyuan-infra（正式端）」。
2. **三套 taint/label key 分歧**：architecture〈介面定義 6〉`platform.hwyuan.uk/pool=control:NoSchedule` vs infra tftpl `node-role.hwyuan.uk/control-plane=true`／`hwyuan.uk/pool=shared` vs 1.25 LT `node-restriction.kubernetes.io/pool=dedicated:NoSchedule` — 需 owner 統一裁決。
3. **rke2_version 不一致**：Lab 實測 v1.37.3+rke2r1 vs lab-cluster／dedicated-node LT v1.31.5+rke2r1（LJ-1）— apply 前需統一；`lab/control-userdata.sh` 亦未釘版本（裝最新版）。
4. **IMDS hop limit**：DoD(1) vs Kata 需求(2) — owner 拍板（MX 同記）。
5. **1.14 定價係數／bare metal** — owner 拍板。
6. **1.25 AMI 回填（image_id=null）＋apply** — hwyuan-infra 後續包。
7. **WORKPKG-C 文件與程式碼不符**：「/dev/kvm 已寫入 userdata 模板」說法無法驗證（`grep -ri kvm hwyuan-infra/` = 0 命中）— 需文件修正。
8. **DEPLOY_STATE.md 殘留過期值**：L28 `node-external-ip` 記錄與同檔 L54-55 及 FINAL-DECISION §5#2 矛盾、L60 kubeconfig server=44.247.27.229 vs 實測 `16.147.49.51:6443` — 既有 BL-057/HT 檔頭註記已宣布「位址以 describe-instances 為準」，本包不再加註以免新增另一組 session 特定過期值；L27 token 已 redact（全 repo 明碼=0）。
9. **hpa-test.yaml 之 whoami-hpa-test 與 50-whoami-hpa.yaml 互斥**；hpa-test 為測試資源待清理（WORKPKG-C §12）。
10. **Lab 恢復後復測清單**：userdata 實際開機（SIM1-3→真機）、三 manifest re-apply、1.55 五項成功指標復測、1.14 KVM 比較表、control-plane taint 是否施加（FV 前置：3 DaemonSet toleration）。
