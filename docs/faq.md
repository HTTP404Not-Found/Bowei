# hwyuan 常見問答（FAQ）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

> 〔WORKPKG-HT 註記（2026-12-16）〕本檔「4 節點／4 台／四節點」等敘述為 2026-12-16 第 5 台加入前的舊快照文字，依「只插入、不刪舊字」原則保留原文。叢集現況實為 **5 節點**：第 5 台 `hwyuan-worker-kvm`（`i-0eacd984ee9376403`、`m8i.large`、Nested Virtualization enabled、`172.31.6.23`／`184.35.219.188`、us-west-2c、RKE2 worker、Ready、供 Kata/KVM 驗證）。⚠️ 此節點為手動 launch、不在 terraform 管理內，**Lab 重設後可能消失**；是否長期保留待 owner 確認。權威值見 `docs/WORKPKG-GG.md` §2.1，詳情見 `docs/WORKPKG-GV.md`、`docs/WORKPKG-HT.md`。

> 更新：2026-12-16。依據：`README.md`、`STATUS-MATRIX.md`、`docs/demo-guide.md`、`docs/decisions.md`、`docs/cost-model.md`、`docs/結案報告-v2-2026-12-16.md`、`lab/` 各狀態檔。本文件不含任何金鑰、密碼或 token 明文。

## 1. 這是什麼？

hwyuan 是一個**多租戶 GPU 共享平台**的程式碼與文件工作區，依 `hwyuan-cloud-plan v0.11`（166 項任務）產出：Terraform 基礎設施、Argo CD GitOps 骨架、Helm charts、9 個 Go operators、portal（FastAPI + Next.js）、靜態介紹網站，以及法遵／營運文件；並已在 AWS Academy Learner Lab 建立 RKE2 四節點叢集做部署驗收。
來源：`README.md`。

## 2. 目前整體進度如何？

166 項任務：**完成 3、部分 64、未開始 97、本機無法 2**。原則是「STATUS 寫部分即記部分；未 push／未 apply 的骨架不算完成」，所以整體現況以部分完成為主。
來源：`STATUS-MATRIX.md` 統計表。

## 3. 所有 repo push 到 GitHub 了嗎？有接 Argo CD 嗎？

**皆尚未**。所有 repo 未 push（任務 0.7 未開始）；Argo CD 為骨架（root-app 的 repoURL 是 placeholder，未實際安裝與 apply）。以 `STATUS-MATRIX.md` 為準。
來源：`README.md` 開頭警告、`hwyuan-gitops/STATUS.md`（經 STATUS-MATRIX 0.1 引用）。

## 4. 怎麼看目前狀態？從哪裡開始讀？

1. 總覽：`STATUS-MATRIX.md`（166 項逐條對照）。
2. 各 repo 明細：各 repo 內 `STATUS.md`（必要時 `VERIFY.md`）。
3. 部署事實：`lab/DEPLOY_STATE.md`、`lab/APPLY_STATE.md`、`lab/AWS_RESOURCES.md`、`lab/SITE-STATE.md`。
4. 文件入口：`docs/INDEX.md`；結案摘要：`docs/結案報告-2026-12-16.md`。
來源：`README.md`「如何看目前狀態」。

## 5. cluster 在哪裡？怎麼連？

AWS Academy Learner Lab（帳號 `175827184138`／`us-west-2`，profile `hwyuan`）上的 RKE2 四節點（1 control + 3 worker，Ubuntu 24.04，`v1.37.3+rke2r1`），4 台全部 Ready。kubeconfig 在 `lab/kubeconfig.yaml`：

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl get nodes -o wide
```

⚠️ 該檔含 client token，chmod 600，勿提交到 git、勿外流。
來源：`README.md` Lab 摘要、`docs/demo-guide.md` §3、`lab/DEPLOY_STATE.md`。

## 6. 怎麼看 demo？有哪些 URL？

任一節點公網 IP × NodePort 皆可（NodePort 在 4 台都回應）：

| URL | 內容 |
|---|---|
| `http://44.247.27.229:30080/` | demo namespace nginx 歡迎頁 |
| `http://44.247.27.229:30081/` | whoami（顯示節點/Pod 資訊） |
| `http://44.247.27.229:30082/` | hwyuan Cloud 靜態網站（`/architecture.html` 為架構圖頁） |
| `http://44.247.27.229:30090/` | portal frontend（Next.js，zh-Hant） |

快速驗證：`curl -sS -o /dev/null -w "%{http_code}\n" http://44.247.27.229:30080/`。backend 只有 ClusterIP，需用 `kubectl port-forward` 看 `/health`。
來源：`docs/demo-guide.md` §1–§2。

## 7. 怎麼重跑測試？

- **Helm chart**：`hwyuan-charts/charts/generic-app/` 下 `helm template ...`（來源：`lab/CHART-TEST.md`）。
- **Kyverno CLI**：`hwyuan-gitops/policies/kyverno/` 下 `kyverno test tests/<dir>/ --remove-color`（CLI v1.19.2，不可用 v1.20）；shared-pool 8/8、3/3 通過，dedicated/tenant-images 被 3 個政策語法 bug 擋住（來源：`hwyuan-gitops/KYVERNO-CLI-TESTS.md`）。
- **image-inspector**：`cd hwyuan-operators/image-inspector && python3 -m pytest test_inspector.py -v`（45 passed；來源：`VERIFY.md`）。
- **Cognito SRP**：`lab/cognito-test/` 下 `create_user.py` + `srp_auth.py`（來源：`lab/COGNITO-TEST.md`）。
完整指令見 `docs/demo-guide.md` §4。

## 8. 為什麼某些任務未做？

三類原因：(a) **Learner Lab 權限禁止**（記「本機無法」，如建 IAM role、CloudFront）；(b) **需使用者拍板**（如金流服務商、價格、PSL 提交）；(c) **尚未排入／依賴未完成**（如 DNS 委派 0.14 未開始、platform 元件僅 placeholder）。逐條原因見 `STATUS-MATRIX.md` 備註欄。
來源：`STATUS-MATRIX.md` 原則與各列、`docs/decisions.md` §四。

## 9. Learner Lab 有哪些硬限制？

1. **不能建 IAM role/user** → GitHub OIDC、節點角色、自架 IRSA 全不可行，只能共用 `LabRole`＋`LabInstanceProfile`。
2. **CloudFront 整個服務不可用**（AccessDenied）→ 介紹網站正式部署路徑做不了。
3. **xlarge 以上機型全被拒**（含 GPU g4dn.xlarge）→ 只能用 t3.large／m6i.large 等級；large/medium（含 Graviton）允許。
4. Region 僅 `us-west-2`；Route 53 hosted zone 不確定；RDS 可建規格未實測；STS 憑證會過期。
來源：`STATUS-MATRIX.md`「Learner Lab 硬限制清單」、`docs/decisions.md` §一/§三。

## 10. 哪些決策還沒拍板？

需使用者確認的主要事項：金流服務商（完全不推定）、首年規模目標（租戶數/應用數）、方案價格（待成本模型定稿）、前端框架（【推定】Next.js 非使用者決定）、PSL 提交、Docker 訂閱等級、子網域回收天數（【推定】30 天）等。
來源：`docs/decisions.md` §四「未解決事項」。

## 11. 叢集節點為什麼不穩？DiskPressure 是什麼問題？

4 節點根碟僅約 7.2–8 GB，長期在 eviction 閾值附近抖動。DiskPressure=True 時 kubelet 會 reject/evict pod，deployment 可能反覆重建；site-demo 因此降為 replicas=1。展示前先檢查：

```bash
kubectl get nodes -o jsonpath='{range .items[*]}{.metadata.name}{"\t"}{.status.conditions[?(@.type=="DiskPressure")].status}{"\n"}{end}'
```

避免在集群上跑無限迴圈壓測。來源：`docs/demo-guide.md` §5、`lab/SITE-STATE.md`。

## 12. 跑寫入類操作前要注意什麼？

若 cluster 內 Kyverno controller 故障（fail 模式、無 endpoints），所有 create/patch/delete 會回 InternalError（曾發生事故）。展示前先確認 Kyverno pod 健康。另 `img-compat` 等 namespace 有歷史 Evicted pod 殘骸，屬 DiskPressure 遺留，不影響展示。
來源：`docs/demo-guide.md` §5（IMG-COMPAT.md）。

## 13. 怎麼 teardown？

兩個腳本（**尚未執行**，需使用者決定）：
- `lab/teardown.sh`：terminate 4 台 EC2（tag `project=hwyuan`）＋刪 `hwyuan-lab-sg`。
- `lab/teardown-shared.sh`：刪共享資源（S3 `hwyuan-lab-artifacts-*`、ECR ×2、SNS、Cognito）。
另需清 RDS 與 GuardDuty。用法：`export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 && bash <script>`。
來源：`lab/teardown.sh`、`lab/teardown-shared.sh`、`docs/結案報告-v2-2026-12-16.md` §8.10。

## 14. 跑這些 AWS 指令前要設什麼環境？

```bash
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""
```

STS 憑證會過期，執行前確認 `[hwyuan]` profile 有效。
來源：`docs/結案報告-v2-2026-12-16.md` §7、STATUS-MATRIX 附註 8。

## 15. 這樣跑一個月多少錢？

Lab 現況全時運行：**日 ≈ $8.0、月 ≈ $246**【推定】（EC2 4×t3.large ≈ $242.9/月 + EBS 32 GiB gp3 ≈ $2.6 + 雜項 < $1；另有 RDS db.t3.micro）。夜間停 3 台 worker 可降到約 $150/月【推定，未實作】。正式環境假設（含 ALB/NAT）月 ≈ $300–340。所有數字除實查外皆為【推定】，以 AWS 帳單為準。
來源：`docs/cost-model.md` §2。

## 16. 為什麼沒有正式的 HTTPS / 網域（cloud.hwyuan.uk）？

原規劃 `cloud.hwyuan.uk` 走 S3＋CloudFront＋ACM（Terraform 已寫好、fmt/validate 通過），但 **Learner Lab 拒絕 CloudFront**（AccessDenied），故未 apply；替代方案是已部署在 Lab 叢集的 NodePort 30082 靜態站。DNS 委派（任務 0.14）也因 Route 53 權限未確定而未開始。
來源：`STATUS-MATRIX.md` 1.65/0.14、`hwyuan-site/STATUS.md`（經矩陣引用）、`README.md`。

## 17. 租戶隔離怎么驗證？

計畫含 isolation-test 腳本（`hwyuan-operators/tests/`），但 **3.1 租戶隔離探測目前 BLOCKED**——因全節點 DiskPressure 抖動，需磁碟紓緩後重跑。VAP 部分：`tenant-runtimeclass-and-nodes` 已生效（違規 Pod 被拒可展示），其餘 3 個 VAP 的 CEL 待修正。
來源：`docs/結案報告-v2-2026-12-16.md` §8.3/§9、`docs/demo-guide.md` §5（`lab/VAP-TEST.md`）。

## 18. 為什麼叢集用的是 canal 而不是 Calico？

原規劃指定 Calico（含 GNP），但 Lab 部署實際使用 **rke2-canal**。4 台 Ready 且 demo 工作負載跨節點 Running、NodePort 外部可達（間接證明 CNI 跨節點連通），但 vxlanMode／MTU 8951／deny-all／WireGuard 等 Calico 細節未實測，任務 0.25 維持「部分」。
來源：`STATUS-MATRIX.md` 0.25、`lab/DEPLOY_STATE.md`。

## 19. portal 現在怎麼認證？會接真實 Cognito 嗎？

目前 backend 用 `X-Test-Sub` 骨架測試 header、資料庫為 sqlite。**下一步**：替換為真實 Cognito（backend 已具 JWT 驗章 `cognito_jwt.py`）、RDS 接入（`DATABASE_URL` 改指 `hwyuan-portal-db`，密碼经 Secrets Manager）。Lab 已建 `hwyuan-tenants` 池＋no-secret client，SRP 測試已跑通。
來源：`docs/結案報告-v2-2026-12-16.md` §8.6/8.7、`lab/AWS_RESOURCES.md`。

## 20. 下一步要做什麼？

結案報告建議（依序）：
1. 回寫 `STATUS-MATRIX.md` 第三輪（本輪事實未回填）。
2. 修 generic-app chart 2 個 bug（hostname 含點、healthcheck wget）。
3. 磁碟紓緩後重跑 isolation-test.sh。
4. 處理 DiskPressure 與根碟扩容（8GiB 過小是事故根源）。
5. 集群安裝 Kyverno 與 Argo CD，補 chart 集群實測。
6. portal 接真實 Cognito、RDS 接入。
7. 核對 `docs/decisions.md` 待拍板事項。
8. teardown（需使用者確認）。
來源：`docs/結案報告-v2-2026-12-16.md` §8。
