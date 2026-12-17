# WORKPKG-HT：5 節點（＋hwyuan-worker-kvm）文件全衛更新

> 日期：2026-12-16（Asia/Taipei）
> 執行者：工作包 HT sub-agent
> 範圍：`STATUS-MATRIX.md` 附錄、`docs/FINAL-URLS.md`、`docs/architecture-summary.md`、`docs/ONCALL-CHEATSHEET.md`、`docs/demo-guide.md`、`docs/faq.md`、`docs/cost-model.md`、`docs/RESOURCE-INVENTORY.md`、`lab/DEPLOY_STATE.md`、`lab/CLUSTER-STATUS.md`、`lab/SITE-STATE.md`、`lab/RECOVERY.md`、`lab/RECOVERY2.md` 共 13 檔插入〔WORKPKG-HT 註記〕；新增本檔；`docs/INDEX.md` WORKPKG 區補收本檔。未刪除或搬移任何檔案；未改寫任何原文（只插入註記）；未寫入任何金鑰或憑證。
> 上游參考：`docs/WORKPKG-GV.md`（新節點詳情）、`docs/WORKPKG-GG.md` §2.1（權威節點表）、`docs/WORKPKG-HH.md`（BL-057 位址加註，其未解決事項 2 即本包任務）、`docs/WORKPKG-EC.md`（FINAL-URLS 量測來源）。

## 結論

1. **13 檔已插入 5 節點註記（遠高於驗收線「至少 5 檔」）**：所有插入註記均採「只新增、不刪舊字」方式——既有「4 節點／4 台／四節點」敘述一字未改，仅在檔首（或 STATUS-MATRIX 附錄 EC2 表標題下）插入〔WORKPKG-HT 註記（2026-12-16）〕blockquote，內容統一說明：
   - 舊「4 節點」文字為第 5 台加入前之快照；
   - 第 5 台 `hwyuan-worker-kvm`：`i-0eacd984ee9376403`、`m8i.large`、Nested Virtualization enabled、`172.31.6.23`／`184.35.219.188`、us-west-2c、RKE2 worker、Ready、供 Kata/KVM 驗證（WORKPKG-CX 決策 A 產物）；
   - ⚠️ **Lab 重設後可能消失**（手動 launch、不在 terraform 管理、Lab session 到期即隨環境重建消失）；去留待 owner 確認；
   - 指標：`docs/WORKPKG-GG.md` §2.1（權威值）、`docs/WORKPKG-GV.md`（詳情）。
2. **分檔差異化註記**：
   - `docs/cost-model.md`：註記外加一句「成本估算以 4 台 t3.large 為基準，未含 m8i.large 費用」（原估算數字未改）。
   - `docs/RESOURCE-INVENTORY.md`：註記外加一句「盤點表 EC2 數量『4』實應為 5」（原表未改；該檔 HH 判定 `172.31.*` 命中為 EFS／VPC CIDR 免位址標注，本包僅補節點數語意註記）。
   - `STATUS-MATRIX.md` 附錄：EC2 表標題「### EC2（4 台，RKE2 4-node Lab 叢集）」下插入註記，說明標題為舊文字、表內已由 WORKPKG-HH 補收第 5 台列。
3. **與 WORKPKG-HH 的分工**：HH 已於 131 檔插入 BL-057「位址以 AWS 為準」註記（含第 5 台位址摘要），但其未解決事項 2 明確記載「既有文件內『4 節點』敘述未改……僅加註不改寫，待文件治理包統一更新」。本包（HT）即該治理包：補上「節點數量語意」層的註記，與 HH 的「位址權威」註記互補、不重複。
4. **即時驗證（執行時實測）**：`kubectl get nodes -o wide` → **5 台全 Ready**（`ip-172-31-6-23` AGE 35m、v1.37.3+rke2r1）；`aws ec2 describe-instances`（tag `project=hwyuan`、running）→ 5 台，`hwyuan-worker-kvm`＝`i-0eacd984ee9376403`、`m8i.large`、`172.31.6.23`／`184.35.219.188`，與 GG §2.1 權威表一致。

## 證據

1. **插入統計**：`grep -rl 'WORKPKG-HT 註記' STATUS-MATRIX.md docs lab --include='*.md'` → 13 檔＋本檔＝14 檔（含 `docs/INDEX.md` 補收列後為 15 檔命中）。
2. **插入位置**：9 檔（FINAL-URLS、ONCALL-CHEATSHEET、demo-guide、faq、DEPLOY_STATE、CLUSTER-STATUS、SITE-STATE、RECOVERY、RECOVERY2）插在既有〔BL-057 註記（WORKPKG-HH）〕行之後；3 檔（architecture-summary、cost-model、RESOURCE-INVENTORY）插在檔首標題後；STATUS-MATRIX.md 插在附錄「### EC2（4 台，RKE2 4-node Lab 叢集）」標題後（第 200 行附近，HH 之 WORKPKG-HH 註記與 FJ 註記均保留）。
3. **原文未動**：所有修改僅為 `lines.insert()`，無任何 delete／replace 既有行；本目錄非 git repo（无 git diff 可用），改以逐檔原字樣比對驗證——13 檔各自之原「4 節點／4 台」关键句（如 FINAL-URLS「4 節點 × 4 NodePort 共 16 組全 HTTP 200」、ONCALL「4 節點（1 control-plane + 3 worker）」、DEPLOY_STATE 標題「4-node cluster」、STATUS-MATRIX「### EC2（4 台，RKE2 4-node Lab 叢集）」等）插入後全數仍存在（13/13 PASS）。
4. **5 節點實測**（2026-12-16，唯讀）：
   - `kubectl get nodes -o wide`：`ip-172-31-0-41`／`ip-172-31-30-184`／`ip-172-31-38-199`／`ip-172-31-6-23`／`ip-172-31-8-178`（control-plane,etcd）全 Ready。注意 control 之 EXTERNAL-IP 顯示 `44.247.27.229` 為殘留舊值（BL-057），AWS 實值 `16.147.49.51`。
   - `aws ec2 describe-instances`：5 台 running——control `t3.large`、worker-1/2/3 `t3.large`、worker-kvm `m8i.large`。
5. **新節點詳情出處**：`docs/WORKPKG-GV.md` §一（來源判定＝CX 決策 A 產物、Ready、Kata 驗證達成、NLB TG 未納管、不在 terraform、根碟 40GB 未加密）；`docs/WORKPKG-GG.md` §2.1（五台權威表）；`docs/WORKPKG-GW.md` 第 58 行（GG 新節點未收錄於矩陣 4 節點表之預警）。
6. **範圍遵守**：無 `rm`／`mv`；無 kubectl／AWS 寫入操作；無同一步驟失敗 3 次情事（批量插入腳本一次通過，13/13 成功）。

## 未解決事項

1. **原文「4 節點」敘述仍未改寫**：依「不得刪除或搬移、只插入」限制，各檔內文（如 ONCALL-CHEATSHEET「4 節點（1 control-plane + 3 worker）」、demo-guide 標題「RKE2 4 節點」、faq「四節點叢集」、architecture-summary「四節點叢集」）保持原樣，僅靠檔首註記澄清。若 owner 授權改寫，可再立套件統一更新。
2. **封存型 WORKPKG-*.md（74 份）未逐一加 HT 註記**：HH 已加 BL-057 簡版註記；其「4 節點」敘述屬各時點快照，GG §2.4 建議不逐行改寫，本包維持快照性質、不重複加註。
3. **`docs/INDEX.md` 其他列之「4 節點」描述未改**：INDEX 第 46／224／234／302 行列述各 WORKPKG 內容含「4 節點」字樣，屬對該包產出時點之描述，未加註（本包僅在 WORKPKG 區補收 HT 列）。
4. **第 5 台去留待 owner 拍板**：Lab 重設後 `hwyuan-worker-kvm` 可能消失（不在 terraform、Lab session 制）；是否重建、是否納管 IaC、NLB TG 是否納入口（GV 未解事項 2），均待 owner／後續工作包處理。
5. **`lab/teardown.sh` 等腳本未改**：faq.md 第 100 行提及 teardown 會 terminate「4 台 EC2」（tag `project=hwyuan`）；實際 tag 查詢含第 5 台（`project=hwyuan`），腳本行為可能一併終止 5 台——腳本屬程式碼非本包文件範圍，未修改，僅此記載。