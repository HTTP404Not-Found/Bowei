# WORKPKG-NE — hwyuan-gitops 未完 12 項對照與缺口補完

**日期**：2026-12-16
**範圍**：`hwyuan-gitops/**`（不含 `platform/cluster-autoscaler/`、`.github/`；未碰 STATUS-MATRIX.md）
**方法**：讀 STATUS-MATRIX 12 列＋最新 WORKPKG-*（LN／MN／MF／JP／JR／IW／BT／E／EQ／FL／BW／BG／MG／FH／HX／IY／BL／FJ 等）＋集群實測（KUBECONFIG=lab/kubeconfig.yaml）＋`kubectl kustomize` 全量 build。

## 結論一覽

| 項 | 判定 | 依據（矩陣＋最新包＋實測） |
|----|------|---------------------------|
| 1.1 | 維持 partial | Argo CD 已裝（7 pods）但 root-app／AppSet 為 `REPLACE_OWNER` placeholder、未 apply；KI 第10版已用 local git（file://）實際建成 AppSet。殘留＝repoURL placeholder 待 owner push。放置偏差：pods 在 worker（STATUS.md 已記「待補強」）。 |
| 1.2 | 維持 partial | BT 的 6 缺 Namespace 目錄已全部補齊（本次 sweep 30/30 build 通過佐證）；KI file:// 實際建成。殘留＝repoURL placeholder→未套用到真集群。 |
| 1.3 | **建議升完成**（記偏差） | EBS CSI 5/5、gp3 SC＋WFC、IY 全生命週期實測（Bound／寫入讀取／刪除回收）。**NE 補缺口**：repo 原無 SC manifest→新增 `storageclass-gp3.yaml`（帶 is-default-class）＋集群 gp3 補 default 註解（已驗證 true）。偏差：名稱為 `gp3` 非 `ebs-gp3`（既有 PVC 已引用，改名會破壞）；irsa-ebs-csi→節點角色（Lab 無 OIDC provider，IY 關鍵發現，矩陣已記替代）。 |
| 1.8 | 維持 partial | ESO 2.15.0 已裝（3/1、25 CRDs）、IY 實測 SecretStore＋ExternalSecret SecretSynced。**NE 補缺口**：repo 原無 store／generator 資源→新增 `clustersecretstore-aws.yaml`＋`ecr-auth-token.yaml`（server dry-run 通過）。殘留＝ECRAuthorizationToken→Argo CD consumes 接線未驗（需 ECR repo＋push；HX「ArgoCD 無 repositories」）；irsa-eso→節點角色偏差同 1.3。 |
| 1.10 | 維持 partial（HQ 明示） | Loki 已裝、promtail 5/5、日誌流入。**NE 新證據**：namespace 標籤可查（org=platform 回 27 個 ns）→DoD「依 namespace 查日誌」已有實測證據。殘留＝irsa-loki＋S3 backend（BL：無 bucket／IRSA→filesystem＋PVC 5Gi gp3；HQ 明示維持 partial）。 |
| 1.12 | 維持 partial | kata-deploy 已 apply、DS 5/5、RC 已建、5 節點已標籤。**NE 補缺口**：DS 原無 nodeSelector→repo 補 `pool=shared`（DoD 明載；與 RC scheduling 一致）。集群側套用緩衝：平行包正在 kata 實測（避免 DS pod 變動中斷）。殘留＝「節點上看得到 VM 程序」受 t3.large 無 KVM 阻擋（FH 決策：設計驗證完成、實測待硬體）。 |
| 1.13c | 維持 partial | annotation VAP 實測完成（IW T1–T5：`io.katacontainers.*` 拒絕）。殘留＝`enable_annotations` 白名單：內容屬產品決策（LM 調查已記）且依賴 1.12 硬體實測→本包不改（無資訊下不猜白名單）。 |
| 1.16 | 維持 partial | CEL 遷移完成且 enforcement 生效（LN）；legacy 4 政策 READY=False 待 owner cleanup（HE §4）。副本放置偏差：admission 2 副本、在 worker（BG：CPU 不足已記偏離 DoD「3 副本全在控制節點」）。fail-closed：**NE 複核所有 enforcement webhook failurePolicy=Fail**（validate-policy／mutate-policy／resource／cel-exception／global-context／cleanup 等；僅 ttl 與 verify 兩個 helper webhook 為 Ignore）→配置層 fail-closed 成立；但「webhook 停擺時實際拒絕請求」drill 未做（AU 原記「未觸發」）。控制節點停機 drill 未做。 |
| 1.17a | **建議升完成** | 介面定義 10 的 8 組規則全部實作（JP：8 VAP programmed_bad=0、18/18；Kyverno CLI 61/61；system:nodes 防偽已實作，矩陣「未實作」已過時）。**NE 補測 DoD 核心clause**：kyverno-admission scale 至 0 副本時，VAP 仍獨立拒絕 hostNetwork pod（tenant-host-isolation）與 NodePort Service（tenant-kata-annotations-and-svc）；測完已 scale 回 2、刪測試 ns。註記：tcp-gateway SA 例外屬 VAP 能力限制（無法以 userInfo 排除；實測非租戶 ns 不受影響）；目錄套用請用 `-k` 而非 `apply -f`。 |
| 1.29 | 維持 partial（硬體限制） | NVIDIA plugin DS 已 apply、DESIRED=0 屬預期（無 GPU 節點；g4dn 被 Lab deny）。repo＋部署側已覆蓋（BW）。殘留＝GPU 出現＋`runtimeClassName: nvidia` CUDA 實測→待有 GPU 節點的環境。 |
| 1.51 | 維持 partial（理由更新） | 矩陣「未 apply」已過時：descheduler 已套用（MG：CronJob `*/2`、policy labelSelector `rebalance=allowed`、驗證 job 成功、totalEvicted=0 屬預期——節點負載低）。repo 與集群 CM 一致。殘留＝(a) CPU>70% 驅逐 drill 未做（需加熱共享節點數分鐘，干擾平行包實測；建議與閾值校準——values 註「推定」——在專用窗口一起做）；(b) Deployment 模式偏差：DoD 作 Deployment 模式、repo 為 CronJob 模式每 2 分鐘（values.yaml 已記「屬上游 AM 未解決第 2/5 點、留待上游」；且 arch 資料流 J 作「每 10 分鐘」，契約內部不一致→owner 決策）。 |
| 2.2 | 維持 partial | SUC 已裝（deployment 1/1、Plans=0）。repo 側齊全：plan-server（`concurrency: 1`＝DoD「一次一台」✓、cordon＋drain object＝JR 修正、control-plane nodeSelector、版本釘 v1.37.3+rke2r1＝FL versions-configmap）＋plan-agent。殘留＝(a) CI 逐 minor 檢查在 `.github`（本包範圍外）；(b) AMI 同步屬 infra；(c) Plan 套用時機——同版本 Plan 一 apply 即觸發升級 Job（EQ 陷阱）→待維護窗口＋版本前導。 |

## 本包改动（僅 repo 缺口；未碰 cluster-autoscaler／.github／STATUS-MATRIX.md）

| 檔案 | 動作 | 對應 |
|------|------|------|
| `platform/ebs-csi/storageclass-gp3.yaml` | 新增（gp3 SC＋is-default-class＋WFC，規格對齊集群既存 SC） | 1.3 |
| `platform/ebs-csi/kustomization.yaml` | 加入上檔 | 1.3 |
| `platform/external-secrets/clustersecretstore-aws.yaml` | 新增（ClusterSecretStore→Secrets Manager，無 auth＝節點角色，沿 IY 已驗證模式） | 1.8 |
| `platform/external-secrets/ecr-auth-token.yaml` | 新增（ECRAuthorizationToken generator，spec 僅 required 的 region；Argo 接線記未完成） | 1.8 |
| `platform/external-secrets/kustomization.yaml` | 加入上二檔 | 1.8 |
| `platform/kata-deploy/manifests/kata-deploy.yaml` | DS template 補 `nodeSelector: pool=shared`（含註解；集群套用緩衝理由同記） | 1.12 |
| 集群（非檔案） | `kubectl annotate sc gp3 is-default-class=true`（已讀回驗證 true） | 1.3 |

## 驗證

- `kubectl kustomize` 全量 sweep：**30/30 通過**（platform 28＋policies 2；cluster-autoscaler 依範圍排除）；改動三目錄 ebs-csi＝25 kinds、external-secrets＝47 kinds、kata-deploy＝7 kinds（DS nodeSelector 已出現在 build 輸出）。
- server dry-run：`clustersecretstore.external-secrets.io/aws-secretsmanager created`、`ecrauthorizationtoken.generators.external-secrets.io/argocd-ecr-auth created`、`storageclass gp3 configured`（新資源 schema 全部通過集群 CRD 驗證）。
- 集群實測：kyverno-0 拒絕測試（1.17a）、gp3 default 讀回 `true`（1.3）。
- 未做：descheduler CPU>70% 驅逐 drill（1.51，理由見上）；kata DS nodeSelector 集群套用（1.12，平行實測中＋硬體阻擋）。