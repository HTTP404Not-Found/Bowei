# 工作包 JX：0.1 decisions 26 項 status 對齊 OWNER-ACTIONS

> 日期：2026-12-16｜範圍：`/home/ubuntu/hwyuan/docs/decisions.md`＋本檔｜依據：任務 0.1 DoD（26 項逐項標「已實證／已拍板／待 owner」並與 OWNER-ACTIONS D1–D6 對齊）
> 規則遵守：未刪除或搬移任何檔案（僅原地修改 decisions.md 既有段落＋新增 §五）；未寫入任何金鑰、密碼、權杖；未執行對外動作。

## 一、結論

1. **decisions.md 升級為 v0.2**：新增 §五「26 項 status 對齊表」，每一項標記 **已實證／已拍板／待 owner／待實測** 四类之一（混合狀態註明邊界），並逐項標出 OWNER-ACTIONS 的 D／B／A 編號對應。
2. **status 統計（每項只計一次，合計 26）**：
   - 已實證（混合：Lab 已實證＋正式環境待 owner）：**3**（#1 Region、#16 控制節點機型、#17 工作節點機型）
   - 已拍板（整項）：**6**（#2 DNS 託管、#3 子網域委派、#4 子網域格式、#7 入口網站網域、#21 自動搬移預設、#24 堆疊互通）
   - 結構定案但細節待 owner：**4**（#9 WAF 白名單、#12 價格、#13 價格／授權費、#25 核准流程）
   - 待 owner（整項）：**12**（#5、#6、#8、#10、#11、#14、#15、#18、#19、#22、#23、#26）
   - 待實測（B 類，可工程收斂、不需 owner）：**1**（#20 重新平衡門檻）
3. **與 D1–D6 雙向覆蓋檢查通過**：D1→#10、D2→#14、D3→#6（＋B5）、D4→#12／#13（＋#22 連動）、D5→#11（＋B3）、D6→無直接對應項（D6 屬法律文件前提／0.6 DoD，不在 26 項參數內，已於 §四.9 註明）。反向：26 項中未被 D1–D6 涵蓋但需拍板者（#5、#8、#15、#18、#19、#23、#26）皆為次要項，指向 `WORKPKG-O.md` §二「建議確認」清單，不阻塞下游工程。
4. **順帶回填 0.2 實測結果**（原「待任務 0.2 實測」標記已過期）：GPU 被拒、Graviton 通過、NV 機型僅 m7i／m8i（WORKPKG-GN 更正——原 §二 #16／#17 與 §三 所寫「降級為 m6i.large／t3.large」不適用 Kata，已更正為 m7i.large／m8i.large）；Windows Server 2022 AMI 仍未實測（待 B4 Lab 重啟）。
5. **0.1 DoD 判定**：文件面已完成（26 項逐項有 status＋證據＋owner 對齊）；但 **DoD 不算「完成」**——12 項整項待 owner 拍板＋4 項細節待 owner，符合 STATUS.md 既有口徑「未拍板不算 DoD 完成」。拍板入口：`OWNER-ACTIONS.md` D1–D6＋本檔 §三。

## 二、證據（本次修改點與依據）

| 修改處 | 內容 | 依據 |
|---|---|---|
| decisions.md 版本行 | 新增 v0.2 註記 | 本包 |
| decisions.md §一 | GPU／NV／Windows AMI 由「不確定」改為實測結論 | `phase0-baseline.md` §0.2（DryRun 2026-12-16）、WORKPKG-GN／WORKPKG-AV 更正 |
| decisions.md §二 #1 | 狀態改「已實證（Learner Lab）；正式環境待 owner」，回填 0.2 結果 | phase0-baseline §0.2 |
| decisions.md §二 #16／#17 | 降級替代值由 m6i／t3 更正為 **m7i.large／m8i.large**（t3／m6i 無 NV，不適用 Kata） | phase0-baseline §0.2、`lab/KATA-KVM-OPTIONS.md` §3.1、WORKPKG-CX §2.2 |
| decisions.md §三 | GPU／Graviton 列改「已實證」；新增 Windows AMI 未實測列；委派列補 B2／B4 阻塞 | phase0-baseline §0.2、OWNER-ACTIONS B2／B4 |
| decisions.md §四 | 7 條扩為 10 條，每條標 D／B／A 編號；補 D5、D6、pricing.md 連動 | OWNER-ACTIONS.md、`ops/pending-decisions.md`、`docs/pricing.md` |
| decisions.md §五（新增） | 26 項對齊表＋統計驗算＋D1–D6 雙向覆蓋檢查 | 本包 |
| 本檔（新增） | `docs/WORKPKG-JX.md` | 本包 |

交叉引用文件（唯讀，未修改）：`OWNER-ACTIONS.md`（D1–D6、B1–B6）、`ops/pending-decisions.md`（A1–A21、B1–B22）、`phase0-baseline.md` §0.2、`docs/pricing.md`、`evaluations/payment-provider.md`、`cognito-google-federation.md` §7、`WORKPKG-O.md` §二／§三。

## 三、待 owner 事項（匯總，供拍板）

**阻塞級（D1–D6，對齊 OWNER-ACTIONS §三建議順序）**：
- D1＝#10 金流商（★最優先；A14）
- D2＝#14 Docker 訂閱（＋B6 上游帳號／PAT）
- D3＝#6 PSL 提交（＋B5 網域控制權；連動 #5 回收天數＝A9）
- D4＝#12／#13 定價（pricing.md 六方案建議價全【推定】；plans.yaml price_cents 全 null；連動 #22 規模目標）
- D5＝#11 Google 聯合登入（若開→B3 OAuth client）
- D6＝法律文件前提（A15–A18；不在 26 項內但阻塞 0.6）

**次要拍板項（未列 D1–D6）**：#8 介紹網站名稱、#9 WAF 白名單細節、#15 前端框架（【推定】Next.js）、#18 每 AZ 節點上限、#19 三控制節點觸發（連動 A10 SLA）、#23 compose 上限、#25 EIP 核准流程、#26 自訂網域憑證（含 ACM 配額）。

**Blockers（需 owner 親自做，非拍板）**：B1 SNS 確認信、B2 Cloudflare token、B4 Lab 重啟（解鎖 Windows AMI 補測與 #2／#3 委派落地）；B3／B5／B6 為條件性（對應 D5／D3／D2）。

## 四、未解決事項

1. **16 項待 owner**（12 整項＋4 細節）未拍板前，0.1 DoD 維持「草稿完成，待使用者確認」；本包只完成「文件對齊」，未代 owner 做任何決定。
2. **Windows Server 2022 AMI 未實測**、委派 hosted zone 權限未實測、NV 機型未做開機實測——均受 B4（Lab 重啟）阻塞，回填點已在 decisions.md §三／§五 #26 標明。
3. `STATUS.md` 0.1 列與 `WORKPKG-O.md` §二尚未反映本包 v0.2 變更（超出本包範圍，建議後續 docs 包順手更新交叉引用）。
4. `plans.yaml` price_cents 回填需等 D4 拍板（A1），屬工程端下游動作。