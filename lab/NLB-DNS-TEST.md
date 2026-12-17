# NLB-DNS-TEST — 1.5／1.7 Traefik＋公網 NLB＋萬用 DNS 實測記錄（工作包 BN）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16 14:30–14:50 CST。帳號 175827184138／`hwyuan`／us-west-2。
環境：RKE2 1 控制（ip-172-31-8-178）＋3 工作（172.31.0.41、172.31.30.184、172.31.38.199），
VPC `vpc-054b65e2735f9464e`。主報告：`docs/WORKPKG-BN.md`。

## 0. 前置狀態（apply 前）

```
$ kubectl get ns traefik          → NotFound（RKE2 無內建 traefik，符合 1.5 DoD 前提）
$ kubectl get svc -A | grep LoadBalancer → 空
$ kubectl get crd | grep elbv2    → 空（無 AWS Load Balancer Controller）
$ aws elbv2 describe-load-balancers → 僅既有 hwyuan-console-alb（application，非本包建）
$ aws iam list-open-id-connect-providers → 空（IRSA 不可用）
```

## 1. Traefik apply

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
cd /home/ubuntu/hwyuan/hwyuan-gitops
kubectl create ns traefik                 # manifests.yaml 無 Namespace 資源，需先建
kubectl apply -k platform/traefik/        # 8 kinds：SA/ClusterRole/Role/Bindings/Svc/Deploy/IngressClass
kubectl get pods -n traefik -o wide
# traefik-659f6dd6b5-626nz  1/1 Running  10.42.3.193  ip-172-31-30-184（工作節點）
# traefik-659f6dd6b5-k96nj  1/1 Running  10.42.1.201  ip-172-31-0-41 （工作節點）
kubectl get svc -n traefik traefik
# TYPE LoadBalancer  EXTERNAL-IP <pending>  80:30879/TCP,443:30091/TCP
kubectl describe svc traefik -n traefik | grep Events   # <none>：CCM 對 external annotation 不動作
```

`<pending>` 根因：`aws-load-balancer-type: external` 等待 LBC；LBC 未安裝
（repo `platform/alb-controller/manifests.yaml` 未 apply＋placeholder＋無 OIDC）。
→ NLB 改 CLI 直接建立。

## 2. NLB（CLI）

```bash
export AWS_PROFILE=hwyuan
# SG
aws ec2 create-security-group --region us-west-2 --group-name hwyuan-apps-nlb-sg \
  --description "Traefik public NLB 80/443" --vpc-id vpc-054b65e2735f9464e
# → sg-07589cb0e4e7ee14b；inbound tcp 80、443 from 0.0.0.0/0
#   （sgr-0b289835aa7236669、sgr-0a990ae6253d53ed6）

# NLB（3 AZ 各一子網；internet-facing 權限许可，一次建成）
aws elbv2 create-load-balancer --region us-west-2 --name hwyuan-apps-nlb --type network \
  --scheme internet-facing \
  --subnet-mappings SubnetId=subnet-0a098f23ce96bc55c SubnetId=subnet-097dcbac56a9ec860 SubnetId=subnet-02cd48578aac2156c \
  --security-groups sg-07589cb0e4e7ee14b
# ARN  arn:aws:elasticloadbalancing:us-west-2:175827184138:loadbalancer/net/hwyuan-apps-nlb/2afb41ee0a1b3723
# DNS  hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com
# Zone Z18D5FSROUN65G；公網 IP 54.149.126.20 / 32.184.216.21 / 54.188.250.23

# TG（ip targets＝三工作節點 NodePort）
aws elbv2 create-target-group --region us-west-2 --name hwyuan-traefik-443 --protocol TCP \
  --target-type ip --port 30091 --health-check-protocol TCP --health-check-port 30091 \
  --vpc-id vpc-054b65e2735f9464e
# → arn:...:targetgroup/hwyuan-traefik-443/9d87639d274837e8
aws elbv2 create-target-group ... --name hwyuan-traefik-80 --port 30879 ...
# → arn:...:targetgroup/hwyuan-traefik-80/84407582fe9964f5
aws elbv2 register-targets --region us-west-2 --target-group-arn <TG443> \
  --targets Id=172.31.0.41 Id=172.31.30.184 Id=172.31.38.199   # TG80 同

# Listeners（TCP passthrough，無 TLS 終止）
aws elbv2 create-listener --region us-west-2 \
  --load-balancer-arn arn:...:loadbalancer/net/hwyuan-apps-nlb/2afb41ee0a1b3723 \
  --protocol TCP --port 443 --default-actions Type=forward,TargetGroupArn=<TG443>
# → listener .../9e0671dcac156213；80 同（.../3a8b2d61a25cffb3）
```

### 2a. 健康檢查卡 initial 的排查與修補

targets 注册後 60s 仍 `Elb.InitialHealthChecking`。查 worker SG
`sg-0a0ded879f15b2787`：inbound 只有 30080/81/82/90、80、443、6443、9345＋同 SG 全通，
**沒有 30091/30879** → NLB 健康檢查被擋。補規則：

```bash
aws ec2 authorize-security-group-ingress --region us-west-2 --group-id sg-0a0ded879f15b2787 \
  --protocol tcp --port 30091 --source-group sg-07589cb0e4e7ee14b   # sgr-0a2e490f6f7222f7a
aws ec2 authorize-security-group-ingress ... --port 30879 --source-group sg-07589cb0e4e7ee14b
# → sgr-0c18767e6890ed7f4
# 45s 後：TG443／TG80 各 3/3 healthy
```

## 3. ACM 憑證（us-west-2）

```bash
aws acm request-certificate --region us-west-2 --domain-name apps.hwyuan.uk \
  --subject-alternative-names '*.apps.hwyuan.uk' --validation-method DNS
# → arn:aws:acm:us-west-2:175827184138:certificate/e7a46fb9-d1de-441f-a24c-88de9a5eb9e8
# 驗證 CNAME 與 WORKPKG-BB us-east-1 憑證同 token，Route 53 apps zone 既有
# _b9f6f039c7de1985599dd8cbee9621f6.apps → _8286fba3aa74000da95f72c997f9f533.wzccmgtwzk.acm-validations.aws.
# 无需新增记录 →  shortly ISSUED
aws acm describe-certificate --region us-west-2 --certificate-arn arn:... → "ISSUED"
```

未接上 NLB（passthrough 架构；TLS 終止需明文 entrypoint 設計，見主報告未解項 2）。

## 4. Route 53 萬用 ALIAS

```bash
cat > /tmp/r53-alias.json <<'EOF'
{"Changes":[{"Action":"CREATE","ResourceRecordSet":{
  "Name":"*.apps.hwyuan.uk","Type":"A",
  "AliasTarget":{"HostedZoneId":"Z18D5FSROUN65G",
    "DNSName":"hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com",
    "EvaluateTargetHealth":true}}]}
EOF
aws route53 change-resource-record-sets --hosted-zone-id Z02622313PJERHS2R12NW \
  --change-batch file:///tmp/r53-alias.json
# change /change/C09850623DV34BU7ZGHJS → get-change → INSYNC
# Route 53 接受 wildcard alias 名稱（*）
```

## 5. DNS＋HTTPS 端到端实測

```
$ dig +short whoami.apps.hwyuan.uk @1.1.1.1
54.149.126.20
32.184.216.21
54.188.250.23
$ dig +short foo.apps.hwyuan.uk @1.1.1.1        # 萬用：任意子網域同答
54.188.250.23 / 32.184.216.21 / 54.149.126.20
$ dig +short whoami.apps.hwyuan.uk @ns-1520.awsdns-62.org   # 直接打委派 NS 同答案

$ curl -sk -m 15 https://whoami.apps.hwyuan.uk -w "HTTP_CODE=%{http_code} REMOTE=%{remote_ip}\n"
Hostname: whoami-58576d7457-bmkbg
IP: 10.42.1.208
RemoteAddr: 10.42.3.193:60468        # traefik pod → whoami pod
GET / HTTP/1.1
Host: whoami.apps.hwyuan.uk
X-Forwarded-For: 10.42.1.0           # ← kube-proxy SNAT，客戶端 IP 未保留（未解項 3）
X-Forwarded-Host: whoami.apps.hwyuan.uk
X-Forwarded-Proto: https
X-Forwarded-Server: traefik-659f6dd6b5-626nz
HTTP_CODE=200 REMOTE=32.184.216.21   # NLB IP

$ echo | openssl s_client -connect whoami.apps.hwyuan.uk:443 -servername whoami.apps.hwyuan.uk | openssl x509 -noout -subject -issuer
subject=CN = TRAEFIK DEFAULT CERT / issuer 同（自簽；ACM 憑證未接上，未解項 2）

$ curl -s -m 10 http://whoami.apps.hwyuan.uk   # 80 listener 通、web entrypoint 無 router
404 page not found                              # HTTP→HTTPS 導向未設定（未解項 4）
```

## 6. test-app apply 與 patch

```bash
kubectl apply -k platform/test-app/
# ns/service/deployment/IngressRoute(whoami)/IngressRouteTCP(grpc-example) 全建立
# 初始：whoami pod CreateContainerConfigError
#   message: "container has runAsNonRoot and image will run as root"
#   （traefik/whoami:v1.10.2 image 以 root 執行 vs deployment runAsNonRoot: true → repo bug）
kubectl patch deployment whoami -n test-app --type=json \
  -p='[{"op":"remove","path":"/spec/template/spec/containers/0/securityContext/runAsNonRoot"}]'
kubectl get pods -n test-app -o wide
# whoami-58576d7457-bmkbg  1/1 Running  10.42.1.208  ip-172-31-0-41
# whoami-58576d7457-sbgng  1/1 Running  10.42.1.207  ip-172-31-0-41
```

IngressRouteTCP grpc-example：traefik 日志持续
`ERR invalid rule: "HostSNI(`grpc.apps.hwyuan.uk`), has HostSNI matcher, but no TLS on router"`
→ repo 骨架無效規則；gRPC【待實測】維持未驗。repo 檔未改（主報告未解項 5）。

## 7. 资源清单（本包新增，供後續收編／清理參考）

| 層 | 資源 | ID |
|---|---|---|
| cluster | ns/traefik＋8 kinds、ns/test-app＋5 kinds、whoami deployment patch | — |
| EC2 SG | hwyuan-apps-nlb-sg | sg-07589cb0e4e7ee14b |
| EC2 SG rule | worker SG 放行 30091/30879 from NLB SG | sgr-0a2e490f6f7222f7a、sgr-0c18767e6890ed7f4 |
| ELBv2 | NLB hwyuan-apps-nlb | arn:...:loadbalancer/net/hwyuan-apps-nlb/2afb41ee0a1b3723 |
| ELBv2 | TG hwyuan-traefik-443 / -80 | arn:...:targetgroup/hwyuan-traefik-443/9d87639d274837e8、.../84407582fe9964f5 |
| ELBv2 | Listener TCP 443 / 80 | .../9e0671dcac156213、.../3a8b2d61a25cffb3 |
| ACM | us-west-2 apps＋*.apps（ISSUED） | arn:aws:acm:us-west-2:175827184138:certificate/e7a46fb9-d1de-441f-a24c-88de9a5eb9e8 |
| Route 53 | *.apps.hwyuan.uk A ALIAS → NLB | change C09850623DV34BU7ZGHJS（INSYNC） |
