# 成功指標現況對照（success-metrics-status.md）

- 產生日期：2026-12-16（Asia/Taipei）
- 指標來源：`plan/docs/project-brief.md` 第 287–329 行〈成功指標〉全部 30 項 checkbox。
- 現況來源：`/home/ubuntu/hwyuan/STATUS-MATRIX.md`（166 項任務總覽，2026-12-16 第二輪）、`lab/*.md`（IMG-COMPAT、VAP-TEST、CLUSTER-STATUS、SITE-STATE、CHART-TEST、DEPLOY_STATE、AWS_RESOURCES、IMAGES、lab-DEMO）、`docs/TEST-SUMMARY.md`。
- 判定用語意：**已達**＝有實證據達成指標；**部分**＝元件／邏輯就緒或部分實證，但指標整体未達成；**未測**＝相關能力已存在（程式碼／單元測試）但沒有端到端實測；**未達**＝對應任務未開始或不可行。

## 總覽

| 判定 | 數量 |
|---|---|
| 已達 | 0 |
| 部分 | 8 |
| 未測 | 5 |
| 未達 | 17 |
| **合計** | **30** |

> 重點背景（影響多項判定）：Learner Lab 帳號硬限制（IAM role 不可建、CloudFront 不可用、xlarge 以上機型被拒）；4 節點根碟僅 ~7.2GB、長期 DiskPressure，導致大量 pod 被 evict（CLUSTER-STATUS.md：Evicted 一度 >1200）；rke2-traefik 一度全 Evicted 使 NodePort 入口失效。見 STATUS-MATRIX.md「Learner Lab 硬限制清單」。

---

## 功能性（8 項）

| # | 指標 | 判定 | 實際數據 | 來源 |
|---|---|---|---|---|
| F1 | 商店選 nginx 到網址可用 ≤2 分鐘（映像已快取） | 未測 | 商店頁（mock data）與部署精靈已部署至 Lab 叢集（NodePort 30090 回 200），但 catalog／Docker Hub 搜尋（任務 1.34）未開始，「商店→部署→網址可用」全流程無計時實測 | STATUS-MATRIX 1.41/1.42/1.34、lab/APPLY_STATE.md |
| F2 | Docker Hub 前 100 名映像三類計算 ≥95% 達標 | 未達 | 任務 3.3（Linux 映像相容性測試）未開始；僅有 IMG-COMPAT 5 個基本映像抽測（4/5 Running），非前 100 名統計 | STATUS-MATRIX 3.3、lab/IMG-COMPAT.md |
| F3 | 私有 Docker Hub／私有 GHCR／MCR／nvcr.io／自架 registry（自簽 CA）五種來源可部署 | 未測 | image-importer 路徑規則／digest 去重／crane 命令產生 29 測試通過；真實 crane 執行、自簽 CA、五種 registry 驗證標【待實測】，未做 | STATUS-MATRIX 1.36a、hwyuan-operators/image-importer/STATUS.md |
| F4 | 映像相容性矩陣每个「支援」列 ≥1 測試映像通過；privileged／docker.sock／hostNetwork／GPU／arm64-only 各 ≥2 | 未達 | 任務 3.3／3.4 未開始；IMG-COMPAT 無 privileged、docker.sock、hostNetwork、GPU、arm64 任何實測（4 節點全 amd64、無 Kata RuntimeClass） | STATUS-MATRIX 3.3/3.4、lab/IMG-COMPAT.md、lab/VAP-TEST.md 未解項 3 |
| F5 | postgres／mysql／mariadb／mongo／jenkins 持久化模式首啟成功、重啟資料仍在 | 未測 | IMG-COMPAT：postgres:16-alpine 曾 1/1 Running（emptyDir、**無 PVC**）、mongo:7 因磁碟滿拉取失敗、jenkins 依指示跳過；mysql／mariadb 未測；持久化重啟資料驗證完全未做 | lab/IMG-COMPAT.md、STATUS-MATRIX 1.22 |
| F6 | （Phase 2）≥5 個 Windows Server 2022 映像正常運作 | 未達 | 任務 2.13–2.21 全系未開始 | STATUS-MATRIX 2.13–2.21 |
| F7 | 每個應用自動取得唯一子網域與有效 HTTPS | 未達 | 子網域產生規則／唯一性／回收期邏輯＋測試完成（任務 1.39，部分），但 Route 53／external-dns 實際寫入未做；ACM 憑證（0.14a）未開始（依賴 Cloudflare 委派 0.14，未開始） | STATUS-MATRIX 1.39、0.14、0.14a |
| F8 | 欠費 5 分鐘內自動停機；儲值後可恢復 | 未達 | billing-worker 狀態機（LOW_BALANCE→GRACE_PERIOD→SUSPENDED→恢復）13 測試通過，但實際停機執行（縮 0、撤路由）未接叢集；金流串接（1.47）未開始、金流服務商待確認 | STATUS-MATRIX 1.45/1.46/1.47 |

## 安全（4 項）

| # | 指標 | 判定 | 實際數據 | 來源 |
|---|---|---|---|---|
| S1 | 跨租戶網路／IMDS／K8s API／跨租戶拉映像皆阻擋（自動化、每日執行） | 未測 | Calico GlobalNetworkPolicy（IMDS／CIDR deny）YAML 已寫但未在實際 Calico 版本實測（且叢集實為 rke2-canal 非 Calico）；VAP image-source 規則於暫時性 tfix-* 物件實機驗證「他人租戶路徑拒絕、平台快取＋自家租戶放行」，驗完已刪；每日自動化測試（任務 3.1）未開始 | lab/VAP-TEST.md §3b、STATUS-MATRIX 1.19a/3.1、lab/CLUSTER-STATUS.md（rke2-canal） |
| S2 | 共享池 privileged 容器無法看到宿主裝置與其他租戶程序 | 未達 | 任務 1.13（Kata privileged 行為驗證）未開始；kata-deploy 未安裝、集群無 kata RuntimeClass（只有 crun／nvidia） | STATUS-MATRIX 1.12/1.13、lab/VAP-TEST.md 未解項 3 |
| S3 | 偽造共享池標籤節點吸不到 Kata Pod；專屬節點 root 無法讓其他租戶排入 | 未達 | node-attestor Attest() 邏輯＋12 單元測試完成，但 manifest 僅範例、未 apply、IAM 綁定未做（Lab 禁建 IAM role）；任務 1.27b（攻擊面測試）未開始 | STATUS-MATRIX 0.28/1.27a/1.27b、_aws-preflight.md |
| S4 | Kyverno 縮到 0 副本時違規 Pod 仍被 VAP 拒絕 | 部分 | VAP `tenant-runtimeclass-and-nodes` 已在真實 RKE2 集群實際拒絕違規 Pod（nodeName、自指定 runtimeClassName）且合法 Pod 通過；VAP 為 K8s 原生機制、不依賴 Kyverno（集群現況已無 Kyverno pod），「Kyverno=0 仍拒」本質成立，但未做正式對照演練 | lab/VAP-TEST.md §3a |

## 可用性／效能（3 項）

| # | 指標 | 判定 | 實際數據 | 來源 |
|---|---|---|---|---|
| A1 | 控制節點故障時租戶服務持續可用；30 分鐘內自動恢復 | 未達 | 任務 3.5（混沌測試：控制節點）、0.23（控制節點自動復原驗證）、1.55 註明「停控制節點演練」未完成；控制節點為單一 EC2 直接啟動、無 ASG（0.22 未開始） | STATUS-MATRIX 0.22/0.23/3.5/1.55 |
| A2 | 任一 AZ 故障時無狀態 ≥2 副本服務持續可用；AZ-a 故障控制節點依 runbook 重建 | 未達 | 任務 3.6 未開始；4 節點分屬 2a/2b/2c 但無 chaos 實測；EBS RTO 未公告 | STATUS-MATRIX 3.6、lab/DEPLOY_STATE.md |
| A3 | Pending Pod 觸發共享池擴容（含從 0）到新節點 Ready ≤5 分鐘 | 未測 | Cluster Autoscaler 未安裝（任務 1.4 placeholder）；CHART-TEST 曾建 HPA（metrics-server 有回 0%→30%/70%）但 scale-up 驗證被 DiskPressure 事故中斷、HPA 已刪 | STATUS-MATRIX 1.4、lab/CHART-TEST.md |

## 介紹網站（5 項）

| # | 指標 | 判定 | 實際數據 | 來源 |
|---|---|---|---|---|
| W1 | `https://cloud.hwyuan.uk` 正常顯示、HTTP 自動轉 HTTPS、手機與桌面版面正常 | 部分 | 網站已部署至 Lab 叢集（site-demo ns、NodePort 30082），4 個節點 public IP curl `/` 與 `/architecture.html` 全 200（2026-12-16 早前實測）；**但**正式網址未部署：CloudFront 在 Lab 帳號被拒（AccessDenied）、DNS 委派／ACM 未做；且同日 06:35–06:38 快照顯示 site-demo pod 全數 Evicted（DiskPressure 風暴），狀態不稳定；手機實測未做 | lab/SITE-STATE.md、lab/CLUSTER-STATUS.md §3、STATUS-MATRIX 1.65/1.66 |
| W2 | 直接存取 S3 bucket 網址一律被拒絕 | 部分 | 已建的 lab bucket `hwyuan-lab-artifacts` public access block 四項全 true、SSE AES256（CLI 驗證）；但網站用的 S3 bucket（1.65）未建立，指標本體未驗證 | lab/AWS_RESOURCES.md、STATUS-MATRIX 1.65 |
| W3 | 回應帶 CSP、HSTS、X-Content-Type-Options 等安全標頭；無外部資源與 JS | 部分 | HTML 檔案無 JS／外部資源、html-validate 通過、本機 4 路徑 200（任務 1.66，部分）；CSP／HSTS 等標頭需 CloudFront／ALB 組態，未部署無從驗證 | STATUS-MATRIX 1.66/1.65、hwyuan-site/STATUS.md |
| W4 | push 到 main 後 5 分鐘內上線 | 未達 | 任務 1.67（自動部署）未開始：deploy.yml 未 push、未執行；OIDC 角色未建（Lab 亦禁止） | STATUS-MATRIX 1.67 |
| W5 | 架構圖頁 15 張圖正式 CSP 下全載入；寬圖可左右捲動、≥原尺寸 70% | 部分 | /architecture.html 本機 200、15 張 SVG 齊全、無 style/foreignObject（任務 1.68，部分）；未上線、正式 CSP 未驗證、手機捲動未驗證 | STATUS-MATRIX 1.68、lab/SITE-STATE.md |

## docker-compose 直接部署（4 項）

| # | 指標 | 判定 | 實際數據 | 來源 |
|---|---|---|---|---|
| C1 | awesome-compose 不含 build: 的範例 ≥80% 不修改即可部署並通過健康檢查 | 未達 | 任務 1.64（compose 相容性測試）未開始 | STATUS-MATRIX 1.64 |
| C2 | 每个不支援欄位在轉換報告標出原因與替代做法，無「靜默忽略」 | 部分 | compose-converter＋四類報告＋埠推測完成、17 測試通過（任務 1.57）；compose-normalizer 26 測試通過（任務 1.56，完成）；但〈介面定義 17〉部分欄位（links、os:windows、ulimits 等）未涵蓋，且未做端到端轉換報告實測 | STATUS-MATRIX 1.56/1.57、docs/TEST-SUMMARY.md |
| C3 | `depends_on: service_healthy` 的資料庫必在依賴服務前通過健康檢查 | 部分 | stack chart headless Service／sync wave／循環依賴拒／initContainer／Job 模板完成（任務 1.58，部分）、helm lint 通過；Argo wave 實際行為需集群實測，未做 | STATUS-MATRIX 1.58、docs/TEST-SUMMARY.md |
| C4 | 重新上傳修改後 compose 只更新變動服務；具名卷資料保留 | 未達 | 具名卷→PVC 模板已寫（1.59，部分）；增量更新與卷資料保留無任何實測；前端 compose 部署（1.63）未開始 | STATUS-MATRIX 1.59/1.63 |

## 動態調整分配（4 台 EC2 驗收，6 項）

| # | 指標 | 判定 | 實際數據 | 來源 |
|---|---|---|---|---|
| D1 | 三台工作節點分屬三個 AZ，同一應 Multiple 副本分散不同節點 | 部分 | **AZ 分佈已達**：worker-1=us-west-2a、worker-2=2b、worker-3=2c（DEPLOY_STATE，4 台 Ready 經 kubectl 重驗）；副本分散僅部分觀察：demo nginx 3 副本落在 worker-1×2＋worker-3×1（未跨全部節點）；cert-demo 2 副本分屬 2 台 worker（topologySpread maxSkew=1 生效） | lab/DEPLOY_STATE.md、STATUS-MATRIX「已部署資源」表、lab/CHART-TEST.md |
| D2 | 壓測時 HPA 2 分鐘內增副本；放不下自動新增第 4 台 EC2，負載消失縮回 3 台 | 未達 | HPA 物件建立成功、metrics-server 有供指標（cpu 30%/70%），但 scale-up 驗證被 DiskPressure 事故中斷；Cluster Autoscaler 未安裝；「自動新增第 4 台 EC2」僅 node-broker 純 mock 邏輯（22 測試），無真實 AWS 整合 | lab/CHART-TEST.md、STATUS-MATRIX 1.4/1.26 |
| D3 | 單節點 CPU 超高門檻時 descheduler 搬移副本、服務不中斷 | 未達 | 任務 1.51（descheduler）未開始（platform/descheduler 僅 placeholder）；generic-app rebalance label 已寫但標籤名【推定】未與 policy 核對 | STATUS-MATRIX 1.51/1.52 |
| D4 | 手動調整副本數／CPU／記憶體後 5 分鐘內滾動更新、費用預覽與扣款一致 | 未達 | backend PATCH /v1/apps 已含副本數與資源修改（1.38，部分）＋測試；手動調整 API（1.53）、OpenCost（1.44）未開始／未接；無端到端實測 | STATUS-MATRIX 1.38/1.44/1.53 |
| D5 | 節點總覽畫面與實際叢集狀態一致 | 未達 | 營運總覽版面完成但為 mock，數字未接 kubectl（任務 1.43c，部分）；營運 API（1.54）未開始 | STATUS-MATRIX 1.43c/1.54 |
| D6 | 平台可用性 99.9%；RPO ≤24h、RTO ≤4h | 未達 | Velero（2.1）與備份體系未開始；無 SLA 量測；且集群長期 DiskPressure、Evicted 風暴（>1200 pods）、kube-apiserver 曾重啟，現況明显不符合 99.9% | STATUS-MATRIX 2.1、lab/CLUSTER-STATUS.md |

---

## 備註

1. 本表為「指標達成度」视图；任務完成度見 `STATUS-MATRIX.md`（166 項：完成 3、部分 64、未開始 97、本機無法 2）。
2. 所有「部分」判定中，最接近可升級為「已達」的三項：S4（VAP 已實機拒絕，補做正式對照演練即可）、D1（AZ 分佈已達，補跨全部 3 節點副本分散證據）、W1（NodePort 已通，正式域名部署受限於 Learner Lab CloudFront 禁令，需換帳號或改用 ALB 方案）。
3. 集群健康度（DiskPressure、Evicted 風暴、rke2-traefik Evicted）是 F5、A3、W1、D2 多項無法完成實測的共同根因；建議先解決節點根碟扩容（≥2GB 空闲）與 Kyverno/traefik 修復，再回填本表。