# INSTALL — 新環境從零到可跑（快速上手）

更新：2026-12-16。依據：`README.md`、`docs/demo-guide.md`、`docs/CI.md`、各 repo README／VERIFY、`lab/` 部署記錄。
本文件假設你在一台全新的 Linux 工作機（本機已驗證環境：Ubuntu、Python 3.14、Node 22）上，要在最短時間把本工作區「讀得懂、測得動、連得上 Lab 叢集」。

> ⚠️ 現況提醒（見 `STATUS-MATRIX.md`）：所有 repo 尚未 push 到 GitHub；GitOps 僅骨架；Lab 叢集資源仍在計費中。
> ⚠️ 安全：`lab/kubeconfig.yaml` 含 client token，chmod 600，**勿提交 git、勿外流**；本文件不含任何密鑰明文。

---

## 1. 工具安裝

| 工具 | 版本需求 | 用途 | 安裝方式（ Ubuntu 範例） |
|---|---|---|---|
| kubectl | v1.37.x | 操作 Lab 叢集 | `curl -LO "https://dl.k8s.io/release/$(curl -sL https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl" && sudo install -m 0755 kubectl /usr/local/bin/kubectl` |
| helm | v3.16+（本機 v4.3.3） | chart lint／template | `curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 \| bash`（或裝到 `~/.local/bin`） |
| terraform | ≥ 1.5（本機 v1.17.3） | infra validate／plan | 官方 apt repo 或 `hashicorp` releases zip |
| Kyverno CLI | **v1.20.0（現行口徑）＋v1.19.2（僅 legacy 4 目錄，過渡期）** | 政策測試 | GitHub releases 下載 `kyverno-cli`，放 `~/.local/bin/kyverno`；雙版本並存方式見 §5（WORKPKG-LO） |
| Python | ≥ 3.12（portal backend 需求；本機 3.14） | operators／portal pytest | `sudo apt install python3 python3-pip python3-venv` |
| pytest | 任意新版 | 測試執行 | `pip install pytest` |
| Go | 1.24（operators go.mod） | operator Go 測試 | 官方 tarball 解到 `/usr/local/go`，加入 PATH |
| Node.js | 20+（portal frontend CI 基準；本機 22） | 前端 build | `nvm install 20` 或 distro 套件 |
| AWS CLI v2 | 任意新版 | Lab 資源操作 | 官方 installer；本工作區使用 profile `hwyuan`、region `us-west-2` |

安裝後自檢：

```bash
export PATH="$HOME/.local/bin:$PATH"
kubectl version --client && helm version --short && terraform version | head -1
kyverno --version && python3 --version && go version && node --version
aws --version
```

---

## 2. 取得 kubeconfig

Lab 叢集的 kubeconfig **不是自己建的**，它來自建叢集流程（見 §6）：

1. RKE2 server 節點上產生 `/etc/rancher/rke2/rke2.yaml`（server 位址預設 `https://127.0.0.1:6443`）。
2. 建叢集時把它拉到本機 `lab/kubeconfig.yaml`，並把 server 位址改成 control 節點公網 IP（`https://<control-ip>:6443`）。
3. 設定權限：`chmod 600 lab/kubeconfig.yaml`。
4. 防火牆／SG 只對你的本機 IP 開放 6443（本機 IP 變動需更新 SG 規則，見 `lab/DEPLOY_STATE.md`）。

使用方式（所有 kubectl 指令前）：

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl get nodes -o wide   # 預期：4 台全部 Ready
```

若你是在**新機器**上從頭做：需要 control 節點的 SSH／SSM 存取權，從節點上取 /etc/rke2/rke2.yaml 再按上面步驟轉換；或直接沿用既有 `lab/kubeconfig.yaml`（若仍存在且未過期）。

---

## 3. 跑測試（本機，不需要叢集）

### 3.1 Operators（Python + Go，一鍵）

```bash
cd /home/ubuntu/hwyuan/hwyuan-operators
make test                      # 或 ./scripts/run-all-tests.sh（py|go|all）
```

涵蓋 10 個 Python 元件（image-inspector、image-importer、compose-normalizer、tcp-gateway、billing-worker、node-broker、dispatch-engine、docker-run-parser、abuse-worker、app-reconciler）＋ Go module（node-attestor、compose-converter）。結束會印 `RESULT: ALL TESTS PASSED` 或 `SOME TESTS FAILED`。

單元件範例（image-inspector，來源 `hwyuan-operators/image-inspector/VERIFY.md`）：

```bash
cd hwyuan-operators/image-inspector && python3 -m pytest test_inspector.py -v   # 預期 45 passed
```

### 3.2 Portal backend（FastAPI）

```bash
cd /home/ubuntu/hwyuan/hwyuan-portal/backend
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest            # sqlite in-memory，不需外部 DB
```

### 3.3 Portal frontend（Next.js）

```bash
cd /home/ubuntu/hwyuan/hwyuan-portal/frontend
npm ci && npm run build
```

### 3.4 Cognito SRP 認證測試（需 AWS 認證）

```bash
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""
cd /home/ubuntu/hwyuan/lab/cognito-test
.venv/bin/python create_user.py    # 建/重設測試使用者（密碼隨機、不顯示）
.venv/bin/python srp_auth.py       # SRP 登入 + JWKS 驗章
```

---

## 4. Helm chart 驗證

在 `hwyuan-charts/` 下（來源 `hwyuan-charts/VERIFY.md`、`lab/CHART-TEST.md`）：

```bash
cd /home/ubuntu/hwyuan/hwyuan-charts
export PATH="$HOME/.local/bin:$PATH"

helm lint --strict charts/generic-app
helm lint charts/tenant charts/stack

# 三組 examples 都 template 通過
for ex in basic persistent job; do
  helm template test charts/generic-app -f charts/generic-app/examples/$ex.yaml > /tmp/out-$ex.yaml && echo "OK $ex"
done
```

實測已知注意點（CHART-TEST.md）：

- chart 產出無 namespace 欄位，apply 時需加 `-n <namespace>`。
- `hostname` 含點會被 API server 拒絕（Bug 1），需先移除渲染出的 `hostname:` 行。
- `examples/basic.yaml` 的 healthcheck 應使用 `curl -fsS`（nginx:latest debian 無 wget，Bug 2）。

---

## 5. Kyverno 政策驗證（CLI）

在 `hwyuan-gitops/policies/kyverno/` 下（來源 `KYVERNO-CLI-TESTS.md`；WORKPKG-LO 起採**雙版本**：v1.20.0 為現行口徑，v1.19.2 僅跑 legacy 4 目錄）：

```bash
cd /home/ubuntu/hwyuan/hwyuan-gitops/policies/kyverno

# 現行口徑：v1.20.0 跑 7 個 CEL／新測試目錄（45 斷言）
for d in dedicated-mutate-cel shared-pool-mutate-cel \
         dedicated-validate-cel shared-pool-validate-cel \
         tenant-images tenant-images-configured windows-validate; do
  kyverno test "tests/$d/" --remove-color
done

# 過渡期 legacy：僅 v1.19.2 可跑（4 目錄 16 斷言）；v1.20 無法載入 kyverno.io/v1
for d in shared-pool-validate shared-pool-mutate dedicated-mutate dedicated-validate; do
  kyverno test "tests/$d/" --remove-color   # 需 v1.19.2 CLI
done
```

預期：v1.20.0 七目錄 45 passed / 0 failed；v1.19.2 四目錄 16 passed / 0 failed；合計 61/61（與 CI `validate.yml` 的 `kyverno`＋`kyverno-legacy` 雙 job 一致）。owner 清理 legacy 政策後（WORKPKG-HE §4.6），legacy 循環可移除。

---

## 6. 建立 Lab 叢集（參考 `lab/` scripts）

> 本節描述**既有 Lab 部署的做法**（2026-12-16 已建過一次，資源見 `lab/DEPLOY_STATE.md`、`lab/AWS_RESOURCES.md`）。
> 重跑前務必確認 AWS Academy Learner Lab 額度與帳單影響；`teardown*.sh` 會**終止執行個體**，勿自動執行。

### 6.1 前置：AWS 認證

```bash
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""
aws sts get-caller-identity    # 確認帳號 175827184138 可用
```

### 6.2 建 EC2（1 control + 3 worker，Ubuntu 24.04，t3.large）

- `lab/control-userdata.sh`：control 節點 userdata — 裝 SSM agent、`curl -sfL https://get.rke2.io` 裝 RKE2 **server**、寫 `/etc/rancher/rke2/config.yaml`（tls-san 含公網 IP；**不要設 node-external-ip**，否則 Canal CNI 起不來、節點全 NotReady）、`systemctl enable --now rke2-server`。
- `lab/worker-userdata.sh`：worker userdata — 同上但裝 RKE2 **agent**、`systemctl enable --now rke2-agent`。
- 節點開通後用 SSM 或 SSH 執行對應 userdata 腳本；control 節點會產生 `/var/log/hwyuan-bootstrap.log`（結尾 `BOOTSTRAP_DONE`）。

### 6.3 取 kubeconfig

在 control 節點把 `/etc/rancher/rke2/rke2.yaml` 拉到本機 `lab/kubeconfig.yaml`，server 改成 `https://<control-public-ip>:6443`，`chmod 600`（見 §2）。SG 需對你的本機 IP 開 6443/9345。

### 6.4 部署 demo 與健康檢查

```bash
bash /home/ubuntu/hwyuan/lab/post-bootstrap.sh   # nginx/whoami NodePort 30080/30081 + 4 節點 curl 檢查
bash /home/ubuntu/hwyuan/lab/smoke.sh            # 唯讀一鍵健檢：4 節點 × 4 NodePort + kubectl 狀態
```

### 6.5（選用）Argo CD bootstrap

```bash
bash /home/ubuntu/hwyuan/lab/argocd-bootstrap.sh
```

注意：`hwyuan-gitops/bootstrap/root-app.yaml` 的 repoURL 目前是 placeholder，套 root-app 前需先指向實際 repo，否則 Argo CD 會顯示 Unknown/failed source（見 `lab/ARGOCD-BOOTSTRAP.md`）。

### 6.6 撤銷（勿自動執行）

```bash
# 仅删共享资源（S3/ECR/SNS/Cognito/RDS）：lab/teardown-shared.sh
# 终止 4 台 EC2 + 删 SG：lab/teardown.sh
```

---

## 7. 快速驗收清單

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl get nodes -o wide                        # 4 台 Ready
kubectl get pods -n demo -o wide                 # nginx + whoami Running
kubectl get pods -n site-demo -o wide            # 靜態站（replicas 目前 1）
kubectl get pods -n hwyuan-portal -o wide        # backend + frontend 1/1 Running
bash /home/ubuntu/hwyuan/lab/smoke.sh            # 全綠
```

常見問題：

- **DiskPressure**：節點根碟僅約 7.2GB，DiskPressure=True 會導致 eviction、deployment 反覆重建；展示／測試前先確認節點狀態，避免壓測。
- **Kyverno webhook 故障**：cluster 內 Kyverno controller 掛掉時，所有寫入類操作回 InternalError；先確認 Kyverno pod 健康。
- **kubeconfig 過期／IP 變動**：本機 IP 變動需更新 SG 6443 規則；kubeconfig 權限必須 600。
- **Kyverno CLI 版本**：v1.20 不支援 legacy `kyverno.io/v1` 政策（無法載入），legacy 4 目錄測試必須用 v1.19.2；反之 v1.19.2 跑 MutatingPolicy（`*-mutate-cel`）測試會 panic。現行口徑為雙版本並行（WORKPKG-LO），見 §5。

## 8. 延伸閱讀

- 展示流程：`docs/demo-guide.md`（URL 清單、kubectl 常用指令、注意事項）
- CI workflow：`docs/CI.md`（各 repo GitHub Actions；目前未實際跑過）
- 任務總覽：`STATUS-MATRIX.md`；部署事實：`lab/DEPLOY_STATE.md`、`lab/APPLY_STATE.md`、`lab/AWS_RESOURCES.md`
- 文件索引：`docs/INDEX.md`
