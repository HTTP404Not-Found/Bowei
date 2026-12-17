# WORKPKG-EX — 交付總覽一頁（docs/DELIVERABLES.md）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16（臺北時間）
執行者：子代理（工作包 EX）
前置：`STATUS-MATRIX.md` 第七版（【WORKPKG-DB】）、`docs/結案報告-v5-2026-12-16.md`（含 DB 補記）、`docs/FINAL-URLS.md`（【WORKPKG-EC】恢復後量測）、`docs/INDEX.md`

## 結論

**驗收达成**：新檔 `docs/DELIVERABLES.md` 產出，可作一頁入口，含四節：①第七版矩陣統計（完成 21／部分 134／未開始 8／本機無法 3＝166）；②最重要完成項（對外可 demo 的 URL：console.hwyuan.uk 200、admin.hwyuan.uk 302→Cognito、whoami.apps.hwyuan.uk 200、4 節點×4 NodePort 16 組全 200）；③最重要未解決（tfstate bucket IAM deny、定價未拍板、公網暴露追溯確認、SSRF／XFF 高風險發現等 7 項）；④檔案在哪（矩陣、結案報告 v5、FINAL-URLS、INDEX、WORKPKG、lab 證據、launch-checklist、pricing、api-reference、TEST-RUN-final 之路徑索引）。本檔為工作包報告。

## 做什麼

1. **基準確認**：比對 `STATUS-MATRIX.md`（mtime 2026-12-16 15:20，第七版為最新；grep 全 repo WORKPKG 無「第八版」或既有 DELIVERABLES 引用）→ 統計採第七版，不重算。
2. **讀四份背景檔**：STATUS-MATRIX §統計＋第七輪彙整、結案報告 v5 §二/§三/§四/§五、FINAL-URLS.md（恢復後量測結論與節點新 IP）、INDEX.md。
3. **寫 `docs/DELIVERABLES.md`**：一頁入口格式——一句話結論＋統計表（附代表項目）＋demo URL 表（附證據出處）＋未解決 Top 7（附證據工作包）＋檔案位置表。
4. **寫本檔** `docs/WORKPKG-EX.md`（三段結構：結論／做什麼＋證據摘要／未解決事項，对齐 EC 等既有 WORKPKG 格式）。

## 證據摘要

| 交付內容 | 證據來源 |
|---|---|
| 統計 21/134/8/3＝166 | `STATUS-MATRIX.md` §統計（第七版）、DB 補記（python 驗證 rows=166 unique=166） |
| demo URL 健康（200/302/301、16 組 NodePort 200） | `docs/FINAL-URLS.md`（2026-12-16 15:20–15:28 重測，EC） |
| 節點公網 IP（16.147.49.51 等 4 台） | `docs/FINAL-URLS.md` §節點、`lab/RECOVERY2.md`／DQ 重建 |
| 完成項清單（1.5／1.7／1.9／1.20／1.44／2.1／2.10 等 21 項） | STATUS-MATRIX 第七版＋結案報告 v5 §三 |
| 未解決 Top 7 | 結案報告 v5 §四／§五（DG 停手、CV 未拍板、CL 追溯確認、BP SSRF/XFF、Lab 时效、法遵、CZ/CF/CC 小缺口） |
| 檔案位置索引 | `docs/INDEX.md`＋結案報告 v5 §六 |

- 全 repo 無既存 DELIVERABLES.md（grep 確認），本檔為新檔；未刪除或搬移任何檔案。
- 同一步驟失敗未达 3 次（全程 0 次失敗）。
- 不含金鑰；繁體中文臺灣用字。

## 未解決事項／觀察

- **統計时效**：第七版矩陣截止 2026-12-16 15:20；其後若再有工作包產出（含本包 EX 之後的回收），DELIVERABLES.md 統計需隨第七版→第八版重算同步更新（結案報告 v5 §五.13 已有「建議派第七版矩陣重算工作包」之前例，DB 已做；下輪同理）。
- **INDEX.md 收錄**：本包未修改 `docs/INDEX.md`（範圍僅限 DELIVERABLES.md 與 WORKPKG-EX.md 兩新檔）；建議下一文件治理工作包（CM 性質）將 DELIVERABLES.md 與 WORKPKG-EX.md 補進索引。
- **demo URL 时效**：FINAL-URLS 之公網 IP 属 Lab 重置後新值，session 到期後會再變（結案報告 v5 §五.1）；對外 demo 前應重跑 `docs/WORKPKG-EC.md` 之量測程序或重測。
- 公網暴露（console ALB／apps NLB／DNS）之「使用者確認」追溯問題未解，DELIVERABLES.md 已如實列入未解決節，未自行裁決。
