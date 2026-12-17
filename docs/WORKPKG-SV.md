# WORKPKG-SV — STATUS-MATRIX 第十二版：依 12-16／12-17 決策重新分類＋併入 20:45 後新證據

- **日期**：2026-12-17（Asia/Taipei）
- **範圍**：`STATUS-MATRIX.md` 第十二版改寫＋本檔；**未改任何其他檔**。
- **任務由來**：owner 指示——12-16／17 問卷回覆（A 類 21 題、H 類、N 類 N1–N7：替代／延後／先實測）已「解決了限制」；矩陣中許多「部分」項目被 N 類涵蓋或有替代做法已做，不應繼續算未完成，應依決策結案。

## 一、依據文件

| 文件 | 用途 |
|---|---|
| `docs/USER-QUESTIONNAIRE.md` | A 類 21 題、H 類、N 類 N1–N7 原始回覆 |
| `docs/DECISIONS-DEMO.md`（v1.0，113 行） | PD-1–PD-8、A14 拍板條文 |
| `docs/PENDING-DECISIONS-AND-LAB-LIMITS.md`（v1.1） | B／C 節 Lab 限制、使用規則（Lab 降級不得變成正式設計） |
| 20:45 後 25 份 WORKPKG | RC1–RC6、RB2、RB-RECOVERY、RD、RF1、RF2、RG1、RH1、RH2、RI、RM、RL、RN、RP、RX、RY、RZ、SC、SD、RO |
| 矩陣未引用十包 | OE、NY、OF、OD、NW、OA、OC、OB、NX、NZ |

- **WORKPKG-RJ.md 查無此檔**（owner 點名清單含 RJ；如實記錄，未代入任何替代假定）。
- 判定優先序：① 問卷／PD 明確決策 ＞ ② 新 WORKPKG 實測證據 ＞ ③ 各包自我聲明「狀態」欄（例：RB2 自述「進行中」→ 1.6a 不升等，僅記 401 解除）。

## 二、重分類結果（狀態變更 27 列＋只加註記 11 列）

### 2.1 N1 替代已做（3 列：「本機無法」→「完成（Lab 降級／替代）」）
0.9、0.19、1.2a。Lab deny `iam:CreateRole`；替代＝Lab 預建 `LabInstanceProfile`／`LabRole`，RC3 實測 LT＋LabInstanceProfile 建機生效（SSM Online）。正式環境 GitHub OIDC＋自建 IRSA 記為正式任務（PENDING 使用規則 3：Lab 降級不得變成正式設計）。

### 2.2 決議不做／延後（11 列→「依決策不做／延後」，不列入未完成統計）
- N2→1.29（GPU 機型遭 Lab 顯式 deny）。
- N3→2.14、2.15、2.16、2.17、2.18、2.20、2.21（Lab 無 Windows 節點；NA／KH／BO 集群側部分產出已記，2.17 附 kata RC handler 衝突提醒）。
- N6→2.1b（跨帳號 AWS Backup 需多帳號；單帳號部分已實測通過並記）、2.29（選做、Demo 延後；PD-4 SLA 待 2.29 後再評估）。
- A14→1.47（Demo 不实作付款流程、畫面「尚未開發」；骨架＋mock 保留）。

### 2.3 PD-6 先實測（3 列→「完成」）
- **1.4**：RC3 隨需 RunInstances 允許（P1／P2／P5／P6／P7 ✅）、Spot 遭 `Pvoclabs2` 顯式 deny；CA manifests 已套用、端到端扩容實測、CA deployment 保留運行。殘留記註：無 node group（`rke2://` providerID 警告）、userdata 未含 `RKE2_TOKEN`（BL-074）、IRSA role-arn placeholder。
- **0.22**：RC3 實測 ASG 自動補機通過（手動 scale／健康檢查替換兩路徑）。殘留記註：`lab-control-asg` terraform apply 依 HJ 警告未做。
- **0.23**：「節點死後 ASG 自動補機」前提實測成立（RC3 §4.1）。`--cluster-reset` 本體屬破壞性、依 PD-8 不做（見 3.9），已在列註明。

### 2.4 其他決策結案（7 列）
- 1.16→完成（Lab 降級／替代）：PD-1 修 DoD（admission 2＋background 1 放 worker）；BG 對齊 chart 3.10.0、EH 實測 webhooks ready。殘留追蹤：PD-2 fail-closed 測試（六條件未執行）、BL-062 CEL 迁移、platform-kyverno hook 等待。
- 1.14→完成：PD-3「可標完成（係數推定）」；K＝1.2 僅內部【推定】。取代 v11 MX 之「維持部分」。
- 3.10→完成：PD-5 不定價（$440.87／月只是 Lab 成本參考）；成本模型（JY／LR v2）已交付。
- 1.48→完成（Lab 降級／替代）：PD-7 SNS email 已確認＋JN abuse 全鏈路實測；N5（DNS Firewall／Runtime Monitoring）改应用層防禦。
- 0.19a→完成：PD-7 兩個 SNS 訂閱確認完成＋JN 端到端投递實測。
- 1.65→完成（Lab 降級／替代）：N4 CloudFront AccessDenied＋A11 暫緩；替代＝cloud.hwyuan.uk 經 NLB＋traefik 上線（RI 200／10,519 bytes、SC 27 端點 200）。
- 2.25→完成（Lab 降級／替代）：status page 上線（RI／SC）；PD-4 SLA 不承諾；LA 工具交付。

### 2.5 依新證據升等（3 列→「完成（Lab 降級／替代）」）
- **1.59／1.60**：OA（21:12、v11 後）判定 chart 層全部實作、矩陣「未做」欄已過時（ConfigMap＋volume-seed、docker.sock→私有 dind、network_mode: service 併 Pod 皆 ✅）；IQ unittest 全過；集群實測受阻屬 Lab 環境因素（19:26 中斷），記殘留。
- **1.64**：IQ 收尾（stack chart 0.3.0、helm lint --strict 0 failed、unittest 36 PASS、compose-converter 40 PASS 含 compat 修正）→ J-1 已修。**OC（21:15）原判「部分（維持）」**；依 owner 第十二版指示重分類，原判定已記入列註（诚实记录分歧）。

### 2.6 只加註記、狀態不變（11 列）
0.14（RH2 實取 Cloudflare token、B2／H2 解除；state 收編仍缺）、1.2（RC4／RY auto-sync 端到端通過；RY §四殘留 app 健康）、1.31（RZ／RF2／RF1；RD 記無 RBAC）、1.37（RC4／RY G1 環境面解除）、1.38、1.49（PD-7）、1.55（RC3 解除 CA 殘留）、3.5／3.6／3.8／3.9（PD-8：破壞性演練 Demo 前不做，DoD 判準列為風險——PD-8 影響段明载「矩陣维持部分／未做」，故不改「依決策不做」）。

## 三、統計（第十二版）

| 狀態 | 數量 | 其中：依決策結案 |
|---|---|---|
| 完成 | 66 | 6 |
| 完成（Lab 降級／替代） | 10 | 7 |
| 部分 | 77 | 0 |
| 未開始 | 2 | 0 |
| 本機無法 | 0 | — |
| 依決策不做／延後 | 11 | 11 |
| **合計** | **166** | **24** |

- 未完成口徑：部分＋未開始＝79；「依決策不做／延後」11 列不列入未完成統計。
- 「依決策結案」24 列＝6（完成）＋7（Lab 降級／替代）＋11（依決策不做／延後）。1.59／1.60／1.64 為證據升等，不計入决策結案欄。

## 四、驗證

- 改寫後逐列重算（python 按狀態欄計數）：資料列 **166**；完成 66／完成（Lab 降級／替代）10／部分 77／未開始 2／本機無法 0／依決策不做／延後 11＝166，與統計表一致。
- 38 列含【WORKPKG-SV 第十二版】註記（27 狀態變更＋11 只加註記）。
- 未改其他檔；未寫入任何金鑰（RH2 之 Cloudflare token、RY 之 Grafana 新密碼等一律僅記來源與「未印出」）。

## 五、紅線遵守

未改 `STATUS-MATRIX.md` 以外之任何檔案；未刪除、未搬移檔案；未寫入金鑰；繁體中文台灣用字；【推定】值（K＝1.2、quota 數值、建議價）未對外承諾。
