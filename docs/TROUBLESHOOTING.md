# TROUBLESHOOTING — hwyuan Lab 常見問題排障

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

- 適用環境：AWS Learner Lab RKE2 `v1.37.3+rke2r1` 4 節點（1 control + 3 worker），Ubuntu 24.04.5，containerd 2.3.7
- KUBECONFIG：`export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`（server = `https://44.247.27.229:6443`）
- 素材來源：`lab/DEPLOY_STATE.md`、`lab/APPLY_STATE.md`、`lab/CLUSTER-STATUS.md`、`docs/kyverno-lab-notes.md`、`lab/COGNITO-TEST.md`（均為 2026-12-16 實測記錄）
- 原則：先用唯讀指令確認根因（`kubectl get/describe`、`df -h`、SSM），再做寫入型修復；每一步都要看到實際輸出再繼續。

---

## 1. RKE2 節點 NotReady（CNI 起不來 / kubelet 卡住）

**情景**：`kubectl get nodes` 顯示 worker 或 control `NotReady`；`kubectl -n kube-system get pods` 見 `canal-install-cni` init 逾時（`i/o timeout`），coredns 也起不來。

**檢查**：
```bash
kubectl get nodes -o wide
kubectl -n kube-system get pods -o wide | grep -E 'canal|kube-proxy'
kubectl describe node <node> | grep -A5 Conditions
# 到節點上（SSM）：
sudo journalctl -u rke2-server -n 50    # control
sudo journalctl -u rke2-agent -n 50     # worker
sudo cat /var/lib/rancher/rke2/agent/etc/cni/net.d/*.conflist 2>/dev/null
```

**已知根因（本次實測踩過）**：`/etc/rancher/rke2/config.yaml` 設了 `node-external-ip`。kube-proxy 會把 `10.43.0.1:443`（ClusterIP）的 endpoint 指向公網 IP `44.247.27.229:6443`，节点自身 hairpin 不通 → Canal install-cni 逾時 → 全部 node NotReady。

**修法**：
```bash
# 經 SSM（文件名为 AWS-RunShellScript，不是 AWS-RunShellCommand）在 control 上：
sudo sed -i '/node-external-ip/d' /etc/rancher/rke2/config.yaml
sudo systemctl restart rke2-server        # control
sudo systemctl restart rke2-agent         # 每台 worker
```
- 順序效果：control 先恢復，worker 的 kube-proxy endpoint 隨後刷新，4 台轉 Ready。
- **結論：此環境 config.yaml 不要設 `node-external-ip`；只保留 `tls-san: 44.247.27.229` 供本機 kubectl 使用。**

**相關坑**：userdata 階段 IMDS 回空，會導致 config.yaml 的 node-external-ip 寫成空字串，rke2-server 卡 `invalid node-external-ip: invalid ip format ''`。同样用 SSM 改写 config.yaml 修復（或直接拿掉該行）。

---

## 2. DiskPressure=True（Lab 根碟只有 ~7GB）

**情景**：`kubectl describe node` 顯示 `DiskPressure=True`；節點根碟僅 6.8–7.2GB，可用量在 130MB–1.7GB 間波動；pod 被 kubelet 持續驅逐。

**檢查**：
```bash
kubectl describe node <node> | grep -A8 Conditions
# 節點上（SSM）：
df -h /
sudo du -sh /var/lib/rancher /var/lib/containerd /var/cache/apt 2>/dev/null
sudo crictl images
```

**修法**：
```bash
# 1. 清 containerd 無用鏡像（4 台都做，SSM RunShellScript）
sudo crictl rmi --prune
# 2. 清 apt cache 與舊日誌
sudo apt-get clean && sudo journalctl --vacuum-size=100M
# 3. 源頭治本：精簡鏡像大小（見第 5 節 ImagePullBackOff 的 frontend 案例）
```
- 實測結果：worker 3 台 DiskPressure 解除；control-plane（ip-172-31-8-178）一度仍 87%（剩 949M），因 pod 均排程於 worker 而不影響服務。
- 長期建議：Lab 根碟擴充至 ≥20GB；把 `kubectl describe node | grep DiskPressure` 與 Evicted 計數加入定時健康檢查。

---

## 3. Evicted pods 風暴（>1200 個殘骸）

**情景**：`kubectl get pods -A` 出現大量 `Evicted` / `ContainerStatusUnknown`（本次三分鐘內 887 → 1270）；通常與 DiskPressure 一併出現。

**檢查**：
```bash
kubectl get pods -A --field-selector=status.phase=Failed --no-headers | awk '{print $1}' | sort | uniq -c
kubectl get pods -A | grep -c Evicted
kubectl describe pod <evicted-pod> -n <ns> | grep -A3 Message   # 確認是 disk-pressure eviction
```

**修法**（先解 DiskPressure，再清殘骸，見第 2 節）：
```bash
kubectl get pods -A | grep -E 'Evicted|ContainerStatusUnknown' | awk '{print $1, $2}' \
  | xargs -n2 kubectl delete pod -n
```
- 注意：若同時有 fail-closed webhook 擋住寫入（第 4 節），刪 Evicted 這個「寫入操作」本身也會被擋回 InternalError，形成死鎖——**必须先拆 webhook 再清殘骸**。
- 若還有控制器在重試（如 img-compat 壓測持續產生 Pending pod），先停掉來源再清，否則清不完。

---

## 4. Webhook 502 / 寫入全被擋（InternalError）

**情景**：所有 create/patch/delete 回 `InternalError` 或 502；连 `kubectl delete` 都失敗。典型組合：Kyverno 等 admission webhook 的 controller pod 全被 Evicted，webhook 註冊還在且 `failurePolicy: Fail`（fail-closed）→ 整個 API server 寫入路徑鎖死。

**檢查**：
```bash
kubectl get validatingwebhookconfigurations,mutatingwebhookconfigurations
kubectl -n <webhook-ns> get pods          # 是否全 Evicted / 0 Ready
kubectl -n <webhook-ns> get endpoints     # Service 背後是否有 endpoints
kubectl get --raw '/readyz?verbose' | tail
```

**修法（死鎖出口，照順序）**：
```bash
# 1. 直接刪封鎖的 webhookconfiguration（物件層級刪除，绕過 admission）
kubectl delete validatingwebhookconfiguration <name>
kubectl delete mutatingwebhookconfiguration <name>
# 2. 寫入恢復後，清掉封鎖源
kubectl delete ns kyverno
# 3. 清 Evicted 殘骸（見第 3 節）
# 4. 源頭：SSM 清磁碟（第 2 節）
```
- 預防：小規格/實驗叢集安裝 webhook 前，顯式選 `failurePolicy`（Fail 可能鎖死自己；Ignore 先求可用）；`replicas=1` 即可，3 副本在 7GB 磁碟上是放大問題。
- 完整 postmortem 見 `docs/kyverno-lab-notes.md`。

---

## 5. ImagePullBackOff / `no match for platform in manifest`

**情景**：pod 卡 `ImagePullBackOff`；`kubectl describe pod` events 見 `no match for platform in manifest`（例：ECR `latest` 鏡像為 arm64，節點全 amd64）；或 ECR pull 回 401/403。

**檢查**：
```bash
kubectl describe pod <pod> -n <ns> | grep -A10 Events
kubectl -n <ns> get secret ecr-pull -o jsonpath='{.type}'   # pull secret 是否存在
crictl pull <image>    # 在節點上直接測（SSM）
docker manifest inspect <image>   # 本機確認平台
```

**修法（本次實測）**：
- 平台不符：交叉建置 amd64 鏡像（後端 pip `--platform manylinux x86_64`、前端 Next.js standalone + x64-musl 原生套件替換），推新 tag `lab-amd64` / `lab-slim`，用 digest 固定，未動 `latest`。Dockerfile 零 RUN（qemu binfmt 損壞跑不了 amd64 容器時，改純交叉建置）。
- ECR 401：確認 `hwyuan-portal` ns 有 imagePullSecret `ecr-pull`，且 deployment 引用之。
- 磁碟敏感鏡像：frontend 改用 `output: 'standalone'`（131.7MB，解壓 ~110MB），避免旧镜像（159MB 壓縮、解壓 ~500MB）反复 pull 觸發 disk eviction 恶性循环。

---

## 6. kubectl 401 / Unauthorized（本機連 API server）

**情景**：本機 `kubectl get nodes` 回 `Unable to authenticate... 401`，或干脆 timeout（`The connection to the server ... was refused` / i/o timeout）。

**檢查**：
```bash
echo $KUBECONFIG    # 是否指向 lab/kubeconfig.yaml
kubectl auth whoami
kubectl get --raw='/readyz?verbose'
```

**修法**：
- **401 = kubeconfig 的 client token 過期/失效**（RKE2 的 token 有生命週期）。重新從 control 節點取：
```bash
# SSM 到 control：
sudo cat /etc/rancher/rke2/rke2.yaml        # 節點本機可用版（server 127.0.0.1:6443）
# 或取新 kubeconfig：
sudo rke2 token        # 或重建本機 kubeconfig.yaml：server 改 https://44.247.27.229:6443，貼上 CA 與 client token，chmod 600
```
- **timeout = SG 規則**：6443 只開给本機 IP `140.245.120.154/32`，本機浮動 IP 變動後需更新 SG ingress 規則再試。
- kubeconfig 含 CA 與 client token，屬敏感檔，chmod 600、勿外流、勿寫入文件。

---

## 7. Cognito `InvalidParameterException`（SRP / auth flow）

**情景**：`aws cognito-idp initiate-auth --auth-flow USER_PASSWORD_AUTH` 回：
```
An error occurred (InvalidParameterException): USER_PASSWORD_AUTH flow not enabled for this client
An error occurred (InvalidParameterException): Initiate Auth method not supported.
```

**檢查**：
```bash
export AWS_PROFILE=hwyuan AWS_DEFAULT_REGION=us-west-2 AWS_PAGER=""
aws cognito-idp describe-user-pool-client --user-pool-id us-west-2_XAPWZNwj1 \
  --client-id 43imsqu445q9202lagpnidgnu1 \
  --query 'ClientInfoDetails.ExplicitAuthFlows'
curl -s https://cognito-idp.us-west-2.amazonaws.com/us-west-2_XAPWZNwj1/.well-known/openid-configuration | head -c 300
```

**修法**：
- 根因：client `hwyuan-portal-client` 只啟用了 `ALLOW_USER_SRP_AUTH` + `ALLOW_REFRESH_TOKEN_AUTH`，未開 `ALLOW_USER_PASSWORD_AUTH`。
- 选项 A（推荐，不改設定）：改走 SRP——`lab/cognito-test/.venv/bin/python srp_auth.py` 已實測成功取得 AccessToken/IdToken/RefreshToken 並验章通過。
- 选项 B：在 client 加開 `ALLOW_USER_PASSWORD_AUTH`（屬設定變更，需明確決策後才做）。
- 常见附带坑：OIDC discovery 路徑**沒有** `.json` 後綴，加 `.json` 回 400 BadRequest；AccessToken 無 `aud` claim，backend 验証須關 `verify_aud` 或改验 `token_use == "access"`。

---

## 8. NodePort 全 000（curl 連不上）

**情景**：從本機 `curl http://<node-ip>:30080` 全部回 `000`（連線失敗/逾時，非 HTTP 錯誤碼）。

**檢查**：
```bash
kubectl get svc -A | grep NodePort
kubectl -n kube-system get pods | grep traefik     # rke2-traefik 是否全 Evicted
aws ec2 describe-security-groups --group-ids sg-0a0ded879f15b2787 \
  --query 'SecurityGroups[0].IpPermissions[].FromPort'
```

**修法**：
- rke2-traefik 全 Evicted（DiskPressure 連帶）→ NodePort 入口失效：先解 DiskPressure（第 2 節）讓 traefik 恢复。
- SG 未開對應埠：已開 80/443/30080/30081/30090（0.0.0.0/0），新 NodePort 需補規則。
- 私有 IP 從本機本就不通：本機只能走公網 IP（或先確認同網路）。

---

## 9. backend pod 0/1（readiness 不過）或 crash

**情景**：`kubectl get pods -n hwyuan-portal` 見 backend `0/1 Running` 或 `Error`。

**檢查**：
```bash
kubectl -n hwyuan-portal logs deploy/backend --tail=50
kubectl -n hwyuan-portal describe pod <backend-pod> | grep -A5 Events
kubectl -n hwyuan-portal get deploy backend -o yaml | grep -A6 'env:'
```

**修法（本次實測）**：env 語法錯誤——`APP_ENV` 無 value、`DATABASE_URL` 重複 value 鍵致實際值變成 `"production"`。修正為 `APP_ENV=production` + `DATABASE_URL=sqlite:////tmp/dev.db`。health 端點為 `/health`（ClusterIP，用 port-forward 測）。

---

## 快速索引（症狀 → 章節）

| 症狀 | 章節 |
|---|---|
| node NotReady + canal i/o timeout | §1 |
| DiskPressure=True | §2 |
| 大量 Evicted pod | §3 |
| 寫入全被擋 InternalError / 502 | §4 |
| ImagePullBackOff / platform mismatch | §5 |
| kubectl 401 / timeout | §6 |
| Cognito InvalidParameterException | §7 |
| NodePort curl 000 | §8 |
| backend 0/1 或 crash | §9 |
