# WORKPKG-HH：BL-057 大掃 — 舊節點 IP 引用逐檔加註「以 AWS describe-instances 為準」＋節點表補 hwyuan-worker-kvm

> 日期：2026-12-16（Asia/Taipei，執行時點 16:14–16:21 CST）
> 執行者：工作包 HH sub-agent
> 範圍：`docs/`＋`lab/` 內引用節點位址之檔案加註頭（只新增、不刪旧字）；`STATUS-MATRIX.md` EC2 節點表補第 5 台 `hwyuan-worker-kvm`；新增本檔 `docs/WORKPKG-HH.md`。未刪除或搬移任何檔案；未寫入任何金鑰或憑證。
> 來源：`docs/WORKPKG-GG.md` §2.1–§2.4（BL-057 權威值、統一註記文字、24 份待標注清單）、`docs/BACKLOG.md` BL-057。

## 結論

1. **加註完成，覆蓋率 100%（高於驗收線 90%）**：
   - `docs/` 非 WORKPKG 文件 **23/23 份**全部加註（GG §2.4 清單 24 份中，`docs/RESOURCE-INVENTORY.md` 依 GG 判定為 EFS mount target／VPC CIDR、非節點位址，免標注，故實際待辦 23 份）。
   - `docs/WORKPKG-*.md` 封存型工作包 **74 份**加「檔首一行總註記」（GG 量測時點為 64 份；其後新增之 WORKPKG 含 `WORKPKG-GU.md`（16:19 建立）等一并收錄）。
   - `lab/` 相關檔 **34 份**加註（GG 未解決事項 5 指出 lab/ 同含舊節點 IP、需另立治理包；本包已一併處理）。
   - 合計 **131 份檔案**加上統一 BL-057 註記頭（插在檔首標題之後，原文一字未刪）。
2. **節點表已補新節點**：`STATUS-MATRIX.md` EC2 表（第 207 行）新增 `hwyuan-worker-kvm`（`i-0eacd984ee9376403`、us-west-2c、`172.31.6.23`／`184.35.219.188`），並加 WORKPKG-HH 註記說明「標題『4 台』為舊文字未改」；表下原有 WORKPKG-FJ 註記保留。
3. **權威值再驗證**：執行時（16:20 CST）重跑 `aws ec2 describe-instances --region us-west-2 --profile hwyuan`，5 台 running 與 GG §2.1 表一致（control `16.147.49.51`、worker-1 `54.184.57.55`、worker-2 `34.212.27.127`、worker-3 `44.243.159.68`、worker-kvm `184.35.219.188`）。
4. **註記文字**：非 WORKPKG／lab 檔用完整版（含 5 台權威值摘要與 GG §2.1 指引）；WORKPKG 封存檔用簡版（快照性質＋指向 GG §2.1）。兩者皆含「以 `aws ec2 describe-instances` 為準」字樣與標記 `〔BL-057 註記（WORKPKG-HH，2026-12-16）〕`，可供後續治理包以 grep 單字比對。

## 證據

1. **加註統計**（`grep -rl 'BL-057 註記（WORKPKG-HH' docs lab --include='*.md'`，16:21 CST）：docs 共 97 份（WORKPKG 74＋非 WORKPKG 23）、lab 共 34 份；另 `STATUS-MATRIX.md` 含 1 處 WORKPKG-HH 註記與 1 列 kvm 節點。
2. **GG §2.4 清單逐檔驗證**：23 份待標注檔（FINAL-URLS、KUBECONFIG-AND-ACCESS、ONCALL-CHEATSHEET、TROUBLESHOOTING、demo-guide、faq、RKE2-FINAL-DECISION、IAC-STATE、DELIVERABLES、runbooks/etcd-restore、runbooks/staging-env、phase3/launch-checklist、phase3/stress-test-plan、EXPOSURE-SCAN、ISOLATION-TEST、evaluations/control-plane-metrics-security、kyverno-lab-notes、BACKLOG、結案報告 ×5）逐一 `grep -q "BL-057 註記"` → **misses 0/23**。
3. **残留掃描**：以 GG §2.4 重現指令之節點位址樣式（另加舊公網 IP `44.247.27.229`、`44.251.163.29`、`34.222.228.228`、`44.248.204.186`、`44.247.15.1`）扫 `docs/`＋`lab/` 全部 `.md`，命中檔案中僅 `docs/RESOURCE-INVENTORY.md`（GG 明示免標注）未加註；其餘全數已有註記。
4. **AWS 權威值**：`aws ec2 describe-instances`（16:20 CST）回 5 台 running，名稱／ID／IP／AZ 與 GG §2.1 表一致（帳號 175827184138；此處不記憑證內容）。
5. **加註方式範例**（`docs/FINAL-URLS.md` 檔首）：標題後插入「> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；…2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`…），詳見 `docs/WORKPKG-GG.md` §2.1。」原正文未動。
6. **範圍遵守**：全程只做「插入註記行／表格列」與「新增本檔」；無 `rm`、`mv`、`git checkout`、kubectl 寫入操作；無同一步驟失敗 3 次情事（批量加註脚本一次通過，131 檔 0 失败）。

## 未解決事項

1. **`docs/RESOURCE-INVENTORY.md` 未加註**：依 GG §2.4 判定其 `172.31.*` 命中為 EFS mount target／VPC CIDR、非節點位址，本包維持免標注；若 owner 認為仍應標注，可另行補上。
2. **既有文件內「4 節點」敘述未改**：`STATUS-MATRIX.md` 標題「EC2（4 台…）」、`docs/architecture-summary.md`「RKE2 四節點叢集」、`ONCALL-CHEATSHEET.md` 等处的 4 節點假設，依「不刪旧字」限制僅加註不改寫；kvm 節點去留待 owner／建立它的工作包確認後，再由文件治理包統一更新。
3. **kubectl 與 AWS 不一致仍可能存在**：GG 證據顯示 `ip-172-31-8-178` 的 EXTERNAL-IP annotation 殘留舊值 `44.247.27.229`；本包加註已提示「以 AWS 為準」，但 node annotation 本身未修正（非本包範圍）。
4. **`docs/INDEX.md`、`docs/BACKLOG.md` 收錄**：BL-057 可標記為「文件加註已完成」、本檔與 WORKPKG-GG 的索引收錄，待主 agent 補記（BACKLOG.md 本包已加註頭但其 BL-057 條目狀態未改）。
5. **repo 根目錄其他檔案**（`STATUS-MATRIX.md` 已處理）：scan 範圍僅 `docs/`＋`lab/`；根目錄若另有含節點 IP 之檔案（如 `new-api-audit-*.md` 等非本 repo 檔），不在本包範圍。