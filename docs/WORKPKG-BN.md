# WORKPKG-BN — 1.5 Traefik＋公網 NLB、1.7 萬用 DNS＋test-app ingress

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16（14:30–14:50 CST／06:30–06:50 UTC）
執行者：Hermes subagent（工作包 BN）
帳號：175827184138，Profile `hwyuan`，us-west-2；Cluster KUBECONFIG=`/home/ubuntu/hwyuan/lab/kubeconfig.yaml`
詳細操作與重跑指令見 `lab/NLB-DNS-TEST.md`。

## 結論

**1.5／1.7 主鏈路全部打通：Traefik 已上 cluster、公網 NLB 已建立（AWS 權限許可）、
Route 53 `*.apps.hwyuan.uk` 萬用 ALIAS 已建、`whoami.apps.hwyuan.uk` HTTPS 200 实測通過。**

- AWS 權限：**未被拒**。NLB、TG、listener、SG、ACM、Route 53 alias 全部一次建成。
- NLB ARN：`arn:aws:elasticloadbalancing:us-west-2:175827184138:loadbalancer/net/hwyuan-apps-nlb/2afb41ee0a1b3723`
- NLB DNS：`hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com`
  公網 IP：54.149.126.20、32.184.216.21、54.188.250.23（canonical zone `Z18D5FSROUN65G`）

## 證據

### 1. Traefik（repo manifests 原樣 apply）

- `kubectl create ns traefik`＋`kubectl apply -k platform/traefik/`：8 kinds 全部建立。
- 2 個 pod Running 於**工作節點**（ip-172-31-30-184、ip-172-31-0-41）。
  注意：`values.yaml` 寫 control-plane nodeSelector，但 `manifests.yaml`（helm template 產物）
  **未含 nodeSelector/tolerations** → pod 因控制節點 taint 自然落在工作節點，
  反而符合 1.5 DoD「在工作節點」；但 repo 的 values 與 renders 不一致（見未解項 6）。
- Service `traefik/traefik`：type LoadBalancer，**EXTERNAL-IP `<pending>`、Events 空**。
  原因：annotation `aws-load-balancer-type: external` 是給 AWS Load Balancer Controller 的訊號；
  cluster **沒有 LBC**（`platform/alb-controller/manifests.yaml` 未 apply，且含
  `REPLACE_CLUSTER_NAME`/`REPLACE_ACCOUNT_ID` placeholder、webhook Secret 已剔除；
  cluster 無 OIDC provider → IRSA 不可用）。RKE2 內建 CCM 對 external annotation 不動作。
  → NLB 改由 **AWS CLI 直接建立**（见下）。
- NodePort：80→30879（web）、443→30091（websecure）。

### 2. 公網 NLB（CLI 建立，權限許可）

| 資源 | ID／ARN | 狀態 |
|---|---|---|
| NLB `hwyuan-apps-nlb` | `arn:aws:elasticloadbalancing:us-west-2:175827184138:loadbalancer/net/hwyuan-apps-nlb/2afb41ee0a1b3723` | active |
| SG `hwyuan-apps-nlb-sg` | `sg-07589cb0e4e7ee14b`（80/443 from 0.0.0.0/0） | — |
| TG `hwyuan-traefik-443` | `arn:...:targetgroup/hwyuan-traefik-443/9d87639d274837e8`（TCP ip :30091） | 3/3 healthy |
| TG `hwyuan-traefik-80` | `arn:...:targetgroup/hwyuan-traefik-80/84407582fe9964f5`（TCP ip :30879） | 3/3 healthy |
| Listener TCP 443 | `arn:...:listener/net/hwyuan-apps-nlb/2afb41ee0a1b3723/9e0671dcac156213` | — |
| Listener TCP 80 | `arn:...:listener/net/hwyuan-apps-nlb/2afb41ee0a1b3723/3a8b2d61a25cffb3` | — |

- Targets＝**三個工作節點** private IP（172.31.0.41、172.31.30.184、172.31.38.199）:NodePort，
  符合 DoD「NLB 目標為三個工作節點」；NodePort 在所有節點可達，故三台都 healthy。
- 子網：us-west-2a/b/c 各一（subnet-0a098f23ce96bc55c、subnet-097dcbac56a9ec860、subnet-02cd48578aac2156c）。
- **必要修補**：worker SG `sg-0a0ded879f15b2787` 原只放行 30080/81/82/90、80、443，
  健康檢查被擋（targets 卡 `initial`）→ 新增兩條 inbound：30091、30879 from `sg-07589cb0e4e7ee14b`
  （rule `sgr-0a2e490f6f7222f7a`、`sgr-0c18767e6890ed7f4`），之後全部 healthy。
- listener 為 **TCP passthrough（無 TLS 終止）**：TLS 由 Traefik 處理（repo values 註解
  「TLS certificate 於租戶層定義」一致）。

### 3. ACM 憑證（us-west-2，ISSUED）

- `arn:aws:acm:us-west-2:175827184138:certificate/e7a46fb9-d1de-441f-a24c-88de9a5eb9e8`
  （apps.hwyuan.uk＋SAN `*.apps.hwyuan.uk`）→ **ISSUED**。
- 驗證 CNAME `_b9f6f039c7de1985599dd8cbee9621f6.apps` 與 WORKPKG-BB 的 us-east-1 憑證
  同 token，**already 在 Route 53 apps zone**（`Z02622313PJERHS2R12NW`），无需新增記錄即自動驗證。
- 【未接上 NLB】ACM 憑證要用於 NLB 需 TLS 終止 listener；終止後後端收到明文，
  但 repo 的 IngressRoute 綁 `websecure`（TLS entrypoint）→ 需要明文 entrypoint 或
  TLSOption 設計決策（與 1.6b 相關），本包維持 passthrough（見未解項 2）。

### 4. Route 53 萬用 ALIAS（1.7）

- zone `apps.hwyuan.uk`（`Z02622313PJERHS2R12NW`）新增：
  `*.apps.hwyuan.uk` A **ALIAS** → `hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com`
  （zone `Z18D5FSROUN65G`，EvaluateTargetHealth=true）。
- change `C09850623DV34BU7ZGHJS` → **INSYNC**。Route 53 接受 wildcard alias 名稱。
- WORKPKG-AA 的 `terraform/dns` `apps_wildcard_alias`（預設 null）即指向本 NLB；
  本包用 CLI 建記錄，Terraform 收編見未解項 7。

### 5. 端到端实測

```
$ dig +short whoami.apps.hwyuan.uk @1.1.1.1
54.149.126.20 / 32.184.216.21 / 54.188.250.23   # 三個 NLB IP
$ dig +short foo.apps.hwyuan.uk @1.1.1.1        # 萬用任意子網域同 resolves
$ dig +short whoami.apps.hwyuan.uk @ns-1520.awsdns-62.org  # 直接打 Route53 NS 同答案

$ curl -sk https://whoami.apps.hwyuan.uk
Hostname: whoami-58576d7457-bmkbg ... HTTP_CODE=200 REMOTE=32.184.216.21
（Host: whoami.apps.hwyuan.uk 正確送达 Traefik→whoami；X-Forwarded-Proto: https）

$ openssl s_client → subject/issuer = CN=TRAEFIK DEFAULT CERT（自簽，passthrough 下 Traefik 預設憑證）
$ curl -s http://whoami.apps.hwyuan.uk → 404（web entrypoint 無 router；HTTP→HTTPS 導向未設定）
```

### 6. test-app（1.7）

- `kubectl apply -k platform/test-app/`：namespace/service/deployment/IngressRoute/IngressRouteTCP 全部建立。
- **谁ami pod 初始 `CreateContainerConfigError`**：`traefik/whoami:v1.10.2` image 以 root 執行，
  與 deployment 的 `runAsNonRoot: true` 冲突（repo manifest bug）。
  → 對 live deployment patch 移除 `runAsNonRoot`（**未改 repo 檔案**），2 pod Running 於工作節點。
  repo 檔 `platform/test-app/deployment.yaml` 需同步修正（見未解項 5）。
- IngressRoute `whoami`（Host `whoami.apps.hwyuan.uk` → websecure）实際生效（上方 curl 200 即通過該 router）。
- IngressRouteTCP `grpc-example`：Traefik 日志報
  `ERR invalid rule: "HostSNI(`grpc.apps.hwyuan.uk`), has HostSNI matcher, but no TLS on router"`
  → repo 骨架無效（IngressRouteTCP 需 router 層 TLS 設定）；gRPC DoD 本来就是【待實測】，未影響主鏈路。

## 未解決事項

1. **AWS Load Balancer Controller 未安裝**：traefik Service EXTERNAL-IP 永遠 `<pending>`；
   NLB 本次為 CLI 直接建立，**不受 controller 管理**（不會自動更新、delete svc 不會刪 NLB）。
   若要 controller 化：cluster 無 OIDC provider（IRSA 不可用）、repo `platform/alb-controller/`
   manifests 含 placeholder 且 webhook Secret 已剔除——需先補 OIDC＋IAM role 或改用
   node instance profile 権限，属 1.6/1.2a 範疇。
2. **ACM 萬用憑證未接上 NLB**：需 TLS 終止 listener（443 TLS＋ACM cert）＋後端明文路徑
   （新明文 entrypoint 或調整 IngressRoute），涉及 1.6b 安全設計，本包未動。
   現況 HTTPS 可用但憑證為 Traefik 自簽（curl 需 -k）。
3. **客戶端 IP 未保留**：`X-Real-Ip: 10.42.1.0`（kube-proxy SNAT，externalTrafficPolicy=Cluster）。
   DoD「客戶端 IP 正確出現在存取日誌」未達。修法：`externalTrafficPolicy: Local`
   （但 NLB target 需只留跑 traefik 的節點）或 NLB proxy protocol v2＋Traefik
   trustedIPs=VPC CIDR（repo values 未含此設定）。
4. **HTTP→HTTPS 導向未設定**：80 listener 通但 web entrypoint 無 router（404）。
5. **repo bug 两处**（未改檔，待上游修）：
   - `platform/test-app/deployment.yaml`：`runAsNonRoot: true` 與 root image 冲突（live 已 patch）。
   - `platform/test-app/ingressroute.yaml`：grpc-example IngressRouteTCP HostSNI 無 TLS → 無效規則。
   - `platform/traefik/values.yaml` 與 `manifests.yaml` 不一致（values 的 nodeSelector/
     ingressClass 不設 default 等未反映在 renders；renders 的 IngressClass 反而
     `is-default-class: "true"`，與 values 註解「不設 default」矛盾）。
6. **Traefik 放置與 DoD 落差**：DoD 要求 DaemonSet 於工作節點；repo 為 Deployment 2 副本
   （恰好排上工作節點）。若節點重排/扩容需重新評估。
7. **Terraform 收編**：NLB/TG/listener/SG/ALIAS 均 CLI 建立；`terraform/dns` 的
   `apps_wildcard_alias` 回填值＝本 NLB DNS 名；NLB 本体若要 IaC 化需新增 module 並 import。
8. **Learner Lab 期限**：NLB、ACM、Route 53 records、SG 規則都在 Lab 帳號內，labs 重置即消失；
   `awslab-sync` 只續憑證不保資源。
9. 既有 `hwyuan-console-alb`（ALB，active，非本包建立）未動；1.6 console 鏈路仍待接。

## 指令足跡（可重跑，詳見 lab/NLB-DNS-TEST.md）

```bash
export AWS_PROFILE=hwyuan KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
kubectl create ns traefik && kubectl apply -k hwyuan-gitops/platform/traefik/
aws elbv2 create-load-balancer --region us-west-2 --name hwyuan-apps-nlb --type network \
  --scheme internet-facing --subnet-mappings SubnetId=subnet-0a098f23ce96bc55c \
  SubnetId=subnet-097dcbac56a9ec860 SubnetId=subnet-02cd48578aac2156c \
  --security-groups sg-07589cb0e4e7ee14b
aws elbv2 create-target-group ... --protocol TCP --target-type ip --port 30091 --vpc-id vpc-054b65e2735f9464e
aws elbv2 register-targets ... Id=172.31.0.41 Id=172.31.30.184 Id=172.31.38.199
aws elbv2 create-listener ... --protocol TCP --port 443 --default-actions Type=forward,TargetGroupArn=...
aws route53 change-resource-record-sets --hosted-zone-id Z02622313PJERHS2R12NW --change-batch file:///tmp/r53-alias.json
kubectl apply -k hwyuan-gitops/platform/test-app/
kubectl patch deployment whoami -n test-app --type=json \
  -p='[{"op":"remove","path":"/spec/template/spec/containers/0/securityContext/runAsNonRoot"}]'
```
