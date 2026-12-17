# WORKPKG-ET — STATUS-MATRIX 第八版整合（回收 15:20 後 WORKPKG）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 日期：2026-12-16（Asia/Taipei）｜執行者：子代理（工作包 ET）
> 範圍：只寫 `STATUS-MATRIX.md`（第八版）與本檔（新檔）。未刪除或搬移任何檔案；未寫入任何金鑰；同一步驟失敗未達 3 次。
> 依據：`STATUS-MATRIX.md` 第七版（【WORKPKG-DB】，15:22）、`docs/WORKPKG-*.md`（15:20 後）、`_task-index.json`（166 項）。

## 一、結論

1. **STATUS-MATRIX.md 已整合為第八版**：回收 15:20（第七版寫入時點）後產出的 48 份 WORKPKG（DD、DJ、DK、DN、DO、DQ、DV、DX、DZ、EA–EN、EO–EQ、ES–EY、EZ、FA–FH、FL、CO、DW、GAPS；不含第七版報告 DB 自身），逐列併入證據。
2. **統計重算（第八版）**：完成 21／部分 135／未開始 7／本機無法 3，合計 **166**。
3. **狀態變更 1 項**：0.23 控制節點自動復原驗證：未開始 → 部分（【WORKPKG-DD】設計＋【WORKPKG-FF】SSM 實測）。
4. 三項驗收全達成：對照表 166 列（去重後 166 個 id）；統計加總 166；`docs/WORKPKG-ET.md` 已建立。

## 二、證據

### 2.1 回收清單（15:20 後，以 `ls -lt` mtime 排序）

| 包 | mtime | 主要內容 | 併入列 |
|---|---|---|---|
| DD | 15:21 | 0.23 設計：`lab/CONTROL-RECOVERY.md`（415 行）＋`rke2-health.sh` 設計 | 0.23（未開始→部分） |
| DJ | 15:21 | 矩陣 vs repo STATUS 矛盾 20 列清單 | 第八輪彙整 |
| DO | 15:22 | image-importer SSRF 修復（S7-1）＋A9 移交 | 1.36a／3.2 |
| DQ | 15:23 | 新 session kubeconfig／tls-san 更新、4 節點 Ready、16/16 NodePort 200 | 1.11／1.55／附錄 EC2 IP |
| DK | 15:24 | metrics-server 修復（移除 control-plane nodeSelector） | 1.50 |
| DX | 15:25 | `.gitignore` 補強（lab/、根層、6 repo 一致） | 0.7 |
| ED | 15:26 | tenant chart GNP apiGroup 可配置（canal=v1） | 1.19／1.19a |
| CP | 15:27 | frontend 新映像 lab-amd64-v3 建置／部署／console 驗證 | 1.41／1.42／1.43 |
| EH | 15:27 | 恢復後 7 項抽樣驗證（metrics／監控／備份／webhook／GitOps／ingress） | 1.16 |
| EJ | 15:28 | `hwyuan-infra/terraform/dns/import.sh`（只寫不執行） | 0.14／0.14a |
| EC | 15:28 | 恢復後 FINAL-URLS 重跑（23 項健康） | 第八輪彙整 |
| EB | 15:28 | 清 BZ 殘留（gnp-bz-test ns）＋測試 ns 盤點 | 第八輪彙整 |
| CD | 15:29 | 1.19 tenant chart 叢集實測＋三缺陷（A／B／C） | 1.19／1.19a |
| EE | 15:29 | 重跑 3.1 隔離測試＋3.1a 暴露掃描（新 IP） | 3.1／3.1a |
| EG | 15:29 | 1.6a 收尾：Cognito domain `hwyuan-operators`＋ALB admin rule authenticate-cognito | 1.6a／0.18 |
| EI | 15:29 | 2.1a tenant-backup-api 驗證（47 tests＋live_smoke 9/9） | 2.1a |
| EA | 15:29 | 全 ns Pod 盤點（145 pods：91 Running／54 Completed／0 異常） | 第八輪彙整 |
| DV | 15:29 | `docs/api-guide.md` 更新 | 第八輪彙整 |
| EL | 15:30 | 修 `RKE2-FINAL-DECISION.md` §7 參數名＋taint 註記 | 0.26 |
| EF | 15:30 | 恢復後元件健康總檢查（12 元件） | 第八輪彙整 |
| EM | 15:33 | 0.19a：`hwyuan-abuse-alerts` topic＋訂閱＋測試 publish | 0.19a |
| DZ | 15:34 | ecr-pull secret 重建＋ECR secret 刷新 CronJob | 0.15 |
| EN | 15:34 | 2.22 plan-controller 真實叢集 dry-run 驗證 | 2.22 |
| EX | 15:36 | `docs/DELIVERABLES.md` 一頁交付總覽 | 第八輪彙整 |
| FD | 15:38 | `docs/OWNER-ACTIONS.md`（待拍板 D1–D6＋B1–B6） | 第八輪彙整 |
| FA | 15:38 | Completed pods 清除（54→0）＋節點 disk 現況 | 1.55／附錄 |
| DN | 15:38 | 1.5 後續：`redirect-https.yaml` 交付 repo 層（live apply BLOCKED） | 1.5 |
| EV | 15:39 | Prometheus 3 down targets 排查（控制面 metrics 綁 127.0.0.1） | 1.9 |
| DW | 15:39 | 依 DJ 20 列清單回填 repo STATUS／coverage | 第八輪彙整 |
| GAPS | 15:40 | WORKPKG 編號缺口清單 | 第八輪彙整 |
| EK | 15:40 | 修 CD 缺陷 B（LimitRange 扁平）／C（tenant-images 佔位字放行） | 1.19／1.19a |
| FC | 15:41 | 缺口原因（含 GAPS 產出） | 第八輪彙整 |
| EU | 15:42 | console `/api` 404 排查（無 /api rule＋frontend 無 API route） | 1.41 |
| ES | 15:42 | 全測試回歸重跑（backend 291、operators 534、go 47、helm unittest 103、kyverno 31） | 第八輪彙整 |
| FG | 15:42 | 0.5 Docker Hub PAT／0.6a PSL 申請準備包 | 第八輪彙整 |
| EY | 15:42 | `docs/BACKLOG.md`（78 條 BL-001～078） | 第八輪彙整 |
| EO | 15:42 | 修 ALB→admin TG：node SG 放行 ALB SG（2/3 healthy） | 1.6a |
| EP | 15:42 | 修 loki-gateway svc 無 endpoints（replicas 0→1＋resolver） | 1.10 |
| EZ | 15:43 | AWS 資源盤點＋每小時成本估算 | 1.55／第八輪彙整 |
| FH | 15:44 | Kata 1.13–1.15 阻塞最終決策（`docs/KATA-KVM-DECISION.md`） | 1.13–1.15 |
| FE | 15:44 | `docs/INDEX.md` 再更新 | 第八輪彙整 |
| FF | 15:45 | 0.23 恢復後 SSM 實測（is-enabled=enabled、Restart=always） | 0.23 |
| EQ | 15:45 | 2.2 SUC Plan CR 行為驗證（不真升級） | 2.2 |
| FL | 15:47 | SUC versions-configmap v1.37.3 回填驗證 | 2.2 |
| FB | 15:48 | 1.19a GNP 實際部署＋enforcement A/B/A 實測＋保留 | 1.19a |
| CO | 15:50 | 1.33／1.39／1.53／1.54／1.62 後端補齊（291→310 passed） | 1.33／1.39／1.53／1.54／1.62 |
| CX | 15:17 | 補記：第七版漏收（1.13–1.15 Kata KVM 決策；FH 引用） | 1.13–1.15 |

> 註：`WORKPKG-ER` 不存在（GAPS／FC 缺口清單）；`WORKPKG-DB` 為第七版報告本身，不重複計入。`ls docs/WORKPKG-*.md` 於本輪截止（15:50）之最新為 `WORKPKG-CO.md`。

### 2.2 狀態變更明細（1 項）

| 列 | 第七版 | 第八版 | 理由 |
|---|---|---|---|
| 0.23 控制節點自動復原驗證 | 未開始 | 部分 | DD：設計文件 `lab/CONTROL-RECOVERY.md`（415 行）＋`rke2-health.sh` 設計（唯讀、--repair 僅 start）；FF：SSM 實測 `systemctl is-enabled rke2-server`=enabled、`Restart=always`／`RestartSec=5s`。實際「終止→ASG 補實例→cluster-reset」演練 BLOCKED（無 ASG、任務限制不得真停） |

### 2.3 統計驗證（程式量測）

- 對照表資料列：`## 166 項任務對照表` 至 `## 已部署到 AWS 的資源` 之間，含 6 欄之表格列 → **166 列**，id 去重後 **166** 個。
- 狀態分佈：部分 135／完成 21／未開始 7／本機無法 3 → 加總 **166**。
- 統計表（檔頭）已同步：部分 134→135、未開始 8→7；並插入第八版說明列與文末「第八輪彙整」章節。
- 逐列備註補入：35 列 ＋ 0.15（DZ）＋ 0.23（DD／FF）＝37 列；另 0.23 列狀態與依據欄更新（依據改 `lab/CONTROL-RECOVERY.md`）。
- 附錄：EC2 公網 IP 更新為新值（16.147.49.51／54.184.57.55／34.212.27.127／44.243.159.68）並加註第八版說明。
- 更正第七版叙述：「CP、CX、CD 查無檔案（未落地）」已不成立；本輪確認三檔存在（CX 15:17、CP 15:27、CD 15:29）並已併入／引用。

## 三、未解決事項

1. `WORKPKG-ER` 不存在；`WORKPKG-EK` 之後的空號見 GAPS／FC（CO 於 15:50 補上）。
2. 1.19a 維持部分：租戶政策覆蓋未測、真 Calico 集群未測、Ingress 方向 GNP 未測（FB §7）；UDP 1900 echo 復驗未做。
3. 1.16 維持部分：Kyverno 副本分佈（admission 2／background 1 在 worker，BG）與 DoD「3 副本都在控制節點」有偏差。
4. 1.6a 維持部分：端對端 Cognito 登入未測（需真實帳號）；Traefik-admin hostNetwork 8443 未部署。
5. 0.19a 維持部分：SNS email 訂閱 PendingConfirmation（需使用者點擊確認）。
6. 3.1／3.1a 維持部分：CI 每日／週排程未生效（BR workflow 未 push 至 GitHub）。
7. 2.2 維持部分：CI minor 版本檢查未實作、未真升級；2.22 維持部分：plan-controller 缺陷（EN）待修、配額數值待人拍板。
8. FB 報告（15:48）稱「缺陷 C 未解」，與 EK（15:40）已修＋ES（kyverno test 31 passed）不一致——以 EK 修復為準，矩陣 1.19 列已記 EK。
9. 磁碟觀察：worker-1 disk 達 71%（FA）；1 個 loki-gateway CrashLoopBackOff 已由 EP 修復。
10. 本輪時點截至 15:50；其後若有新 WORKPKG，需下輪整合（第 8.5／第九版）。
11. DJ 20 列矛盾：DW 已回填 14 列；餘 4 列保留原因、2 列以重測快照裁決（依 DW §一）。
12. 並行修改觀察：本包寫入後（15:53）`STATUS-MATRIX.md` 另有並行工作包【WORKPKG-FJ】追加時點註記與文末「WORKPKG-FJ 文件同步類註記」段；本包重新量測確認 166 列與統計分佈（21／135／7／3）不變。
