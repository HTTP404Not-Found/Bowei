# 工作包 DE：1.36/1.36a — image-inspector / image-importer Job 流程実跑（WORKPKG-DE）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

> 產生日期：2026-12-16。依據：`plan/docs/tasks.md` 任務 1.36／1.36a 的「以 Kata Job 執行」DoD。
> 前情：Kata Job 因 t3.large 無 KVM 完全阻塞（`lab/KATA-TEST.md` §2）；本包改用**普通容器（無 runtimeClassName）**把 Job 流程実跑一次，Kata 部分標「設計完成、待 KVM」。
> 全域限制：本檔不含任何金鑰；registry 皆為公開 anonymously 可讀（Docker Hub library/redis）。

## 結論（一句話）

**Job 流程本機實跑全數通過（28/28 檢查項）**：inspector 的 tag→digest→manifest/config→結構化解析、SSRF 守衛、importer 的 plan→crane 實跑→mirror-public／租戶路徑→digest 去重，全部在普通容器內端到端執行成功；**Kata Job 與 cluster 端提交維持阻塞**（無 KVM＋Learner Lab 撤銷、API 不可達），YAML 已設計完成並通過解析驗證，待硬件／集群恢復即可提交。

## 1. 阻塞聲明（cluster 端）

| 項 | 狀態 | 證據 |
|---|---|---|
| cluster API | ⛔ 不可達 | `kubectl get nodes` → `dial tcp 44.251.163.29:6443: i/o timeout`（2026-12-16 實探）；舊外部 IP 44.247.27.229:6443 亦 timeout |
| AWS 憑據 | ⛔ explicit deny | `voc-cancel-cred` policy：`ec2:DescribeInstances`、`ecr:DescribeRepositories` 均 403（Learner Lab 已撤銷，見 `STATUS-MATRIX.md` 撤銷事件節） |
| ECR push | ⛔ 阻塞 | 同上；inspector 映像位址仍為佔位字串 `docker.io/hwyuan/image-inspector:1` |
| Kata runtime | ⛔ 無 KVM | `lab/KATA-TEST.md`：t3.large 無 `/dev/kvm`、無 vmx/svm；QEMU `accel=kvm` 硬編碼，TCG 不可行 |
| 測試 ns `img-de-test` | ⛔ 未建 | API 不可達，無從建立；namespace 名稱已預留在 YAML 中 |

→ 因此「普通 pod 実跑 Job」在本機 docker 普通容器（`docker run --rm`，等價於 restartPolicy: Never 的單次執行、無 runtimeClass）完成；cluster 端提交列為待辦。

## 2. 実跑結果（本機普通容器，2026-12-16 15:12–15:13 CST）

環境：docker 29.1.3（overlayfs）、`python:3.14-slim` 容器、gcrane v0.20.7（aarch64，掛入容器 `/usr/local/bin/crane` 符號連結）、宿主 aarch64。
完整輸出與產物見 `lab/IMAGE-JOB-TEST.md`；產物目錄 `/tmp/img-de-test/out/`（inspect-result.json、兩份 bundle YAML、mirror tarball）。

### 2.1 inspector 流程（任務 1.36）— ✅ 全通過

| 檢查 | 結果 |
|---|---|
| tag→digest 解析（gcrane，真實 Docker Hub） | ✅ `redis:7-alpine` → `sha256:7f7d…287fbe`（manifest list） |
| 平台 digest 解析 | ✅ `linux/amd64` → `sha256:e4ee…d446` |
| `inspect()` 結構化結果 | ✅ os=linux、arch=amd64、schemaVersion=2、platforms **16 條** |
| ExposedPorts／Volumes／Env／Entrypoint／Cmd／WorkingDir | ✅ `6379/tcp`、`/data`、`REDIS_VERSION=7.4.12`、`docker-entrypoint.sh`、`redis-server`、`/data` |
| 壓縮後大小（layers 總和語義） | ✅ 16,414,673 bytes（平台 manifest blob 2,287 bytes 另記於 selected_platform.size） |
| SSRF：公開 host 通過 | ✅ `registry-1.docker.io` 真實 DNS 解析通過 |
| SSRF：私網拒絕 | ✅ 169.254.169.254／127.0.0.1／10.0.0.5／192.168.1.1／172.16.0.9 全數 `PrivateAddressError` |
| SSRF：非 http(s) 協定拒絕 | ✅ `ftp://` → `UnsafeURLError` |

### 2.2 importer 流程（任務 1.36a）— ✅ 全通過

| 檢查 | 結果 |
|---|---|
| ImportPlanner 產生命令 | ✅ `crane pull --platform linux/amd64 docker.io/library/redis@sha256:e4ee… <target>` |
| CraneExecutor 実跑（subprocess→gcrane） | ✅ exit 0；`mirror-public/<digest>` tarball **16,429,056 bytes、9 entries**（tar 可解析） |
| digest 去重 | ✅ 同 digest 第二次 plan → `None` |
| 租戶路徑 | ✅ `tenants/demo01/mirror/<digest>` pull exit 0、16,429,056 bytes |
| 平台限定複製 | ✅ 命令帶 `--platform linux/amd64`，只拉 amd64（未拉全部 16 平台） |

### 2.3 單元測試回歸（本機）

- image-inspector：`pytest test_inspector.py test_kata_job.py -q` → **57 passed**
- image-importer：`pytest tests/ -q` → **39 passed**

## 3. 本輪新增／修改檔案

| 檔案 | 性質 |
|---|---|
| `docs/WORKPKG-DE.md` | 新增：本檔 |
| `lab/IMAGE-JOB-TEST.md` | 新增：実跑記錄（環境、指令、完整輸出、產物清單、重跑方式） |
| `/tmp/img-de-test/job_flow.py` | 新增（暫存，非 repo）：容器內 Job 流程實跑腳本 |
| `/tmp/img-de-test/out/` | 産物（暫存）：inspect-result.json、kata-inspection-bundle.yaml、plain-inspection-bundle.yaml、mirror-public／tenants tarball |

**未修改任何元件程式碼、未刪除或搬移任何檔案。**

## 4. Kata Job 部分：設計完成、待 KVM

- `kata_job.py` 已產生完整 bundle（Job＋Egress NetworkPolicy），YAML 經 PyYAML 解析驗證：`Job/inspect-e4ee3e03ce8f`＋`NetworkPolicy/inspect-e4ee3e03ce8f-egress`，ns=`img-de-test`。
- 普通 pod 變體（移除 `runtimeClassName: "kata"` 一行，diff 僅此一行）已產生並驗證可解析——**這就是解鎖後要提交的「普通 Job」形態**。
- 安全設計維持：digest 釘選、`restartPolicy: Never`、`automountServiceAccountToken: false`、runAsNonRoot 65534、readOnlyRootFilesystem、drop ALL、Egress 僅 443/80＋kube-system DNS（私網 CIDR 黑名單與 SSRF 守衛一致）。
- 待 KVM（或嵌套虛擬化執行個體）＋集群恢復後：建 ns → apply bundle → 觀察 Job Completed → 收集 stdout JSON。重驗步驟見 `lab/IMAGE-JOB-TEST.md` §6。

## 5. 未解決事項

1. **cluster 端 Job 提交**：API 不可達＋凭據 explicit deny；`img-de-test` ns 未建。解鎖條件：新集群或凭據恢復。
2. **inspector 映像**：未 build/push（ECR deny）；YAML 內為佔位字串。解鎖後需先 build `image-inspector:1`（內含 `inspector inspect` CLI 入口——目前元件無 CLI wrapper，【不確定】上游 orchestration 是否自帶；kata_job.py 註解已声明此依賴）。
3. **Kata 実測**：無 KVM，维持阻塞（同 `lab/KATA-TEST.md` 結論）。
4. 1.36a DoD 的 MCR／nvcr.io／私有 Docker Hub／私有 GHCR／自架 registry 各成功一次、自簽 CA（`SSL_CERT_FILE`）：仍 `[待實測]`（需凭據／環境）；本輪以 Docker Hub 公開路徑完成普通容器端到端。
5. `gcrane pull` 目標父目錄需先存在（本輪腳本以 `os.makedirs` 模擬儲存盤初始化）；生產上 orchestration 層需負責建目錄，【不確定】是否已有對應設計。