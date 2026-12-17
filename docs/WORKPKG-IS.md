# 工作包 IS：1.30 tcp-gateway 真實環境實測（WORKPKG-IS）

> 產生日期：2026-12-16。依據：`docs/phase1-coverage.md` 1.30 列「真實 NLB client、external-dns、`nc` 連通實測未做」之缺口；銜接 `WORKPKG-AQ.md`（介面層＋mock 測試 28 passed）與 `WORKPKG-BJ.md`（回顧節）。
> 範圍聲明：本包用**現有**資源實測（NLB `hwyuan-apps-nlb`、Route 53 zone `tcp.hwyuan.uk`＝`Z023188618NBGYXDCXUFP`、Lab 集群），未新建 NLB；測試用 listener／target group／DNS 記錄全數清理還原。
> 全域限制：本檔不含任何金鑰、憑據、token 內容。
> 環境：AWS profile `hwyuan`（帳號 175827184138，voclabs role）、region `us-west-2`、aws-cli 1.46.1／boto3 1.43.115、Python 3.14。

## 總覽

| # | 實測項 | 結果 | 摘要 |
|---|---|---|---|
| 1 | `BotoNLBClient` 真實呼叫（唯讀） | ✅ | `list_listeners()` 對真实 NLB 回傳 80／443 兩筆 listener＋TG ARN，與 CLI 交叉比對一致 |
| 2 | `SubprocessNLBClient` 真實呼叫（唯讀） | ✅ | 同結果（aws cli 路徑），兩實作輸出一致 |
| 3 | 寫入路徑（TG＋listener＋target 註冊／登解／刪除） | ⚠️ 部分成功 | 注册 target、建 listener 9100、列 listener、砍 listener、刪 TG 全通過；**`create_target_group` 兩實作均缺 `VpcId` → 真实环境必失敗（缺陷 IS-1）**，以 workaround（raw elbv2 補 VpcId）完成後續步驟 |
| 4 | `nc` TCP 連通（NLB 直接 DNS） | ✅ | 80、443 均 `succeeded!`（解析到 54.149.126.20／32.184.216.21）；`curl http://` 得 HTTP 301（traefik 回應） |
| 5 | external-dns 記錄（zone 內手動模拟） | ✅ | 集群**未部署 external-dns**（`kubectl get pods -A | grep -ci external-dns` → 0、無 DNS CRD）；改以 Route 53 API 手動寫入等效記錄驗證：CNAME `istest`／`redis-demo1`＋A-Alias `aliastest`（zone ID `Z18D5FSROUN65G`）三种写法均建立成功、`dig` 解析正確、`nc` 經域名連通成功 |
| 6 | gateway DNS 命名慣例端到端 | ✅ | `tcp_hostname('redis','demo1')` → `redis-demo1.tcp.hwyuan.uk`；該名寫入 zone 後 1.1.1.1 解析→NLB IP→`nc -zv … 80` succeeded |
| 7 | 元件測試重跑 | ✅ | `pytest tests/ -q` → **28 passed**（與 AQ／BJ 記載一致） |

## 實測證據摘要

### 1–2. 真實 NLB client（唯讀）

NLB：`hwyuan-apps-nlb`（internet-facing、3 AZ、VPC `vpc-054b65e2735f9464e`、ARN `…:loadbalancer/net/hwyuan-apps-nlb/2afb41ee0a1b3723`）。

```text
BOTO list_listeners: [(80, 'TCP', '84407582fe9964f5'), (443, 'TCP', '9d87639d274837e8')]
CLI  list_listeners: [(80, 'TCP', '84407582fe9964f5'), (443, 'TCP', '9d87639d274837e8')]
```

两 client 對同一真实 NLB 回传一致；TG `hwyuan-traefik-80`／`hwyuan-traefik-443` 存在，target 為 4 節點 NodePort 30879／30091（2 healthy、2 unhealthy——與 `WORKPKG-DN.md` ETP=Local 預測一致，屬集群現況、非本包問題）。

### 3. 寫入路徑＋缺陷 IS-1

```text
# 直接呼叫 client（失败）：
BotoNLBClient.create_target_group → ValidationError: A VPC ID must be specified
SubprocessNLBClient.create_target_group → 同 ValidationError（rc=255）

# workaround（raw elbv2 補 VpcId=vpc-054b65e2735f9464e）後，經 client 完成：
TG created: hwyuan-is-test-tg/74871fb1813d8198
targets: ['i-0be8fe69d3ce5fab2']          # register_targets + list_targets 通過
listener 9100 created via client
listeners now: [(80), (443), (9100)]       # create_listener + list_listeners 通過
listener 9100 deleted; remaining: [80, 443]
TG deleted                                 # delete_target_group 通過
```

**缺陷 IS-1（D 類，真实环境阻断）**：`tcp_gateway/nlb_real.py` 之 `BotoNLBClient.create_target_group()` 與 `SubprocessNLBClient.create_target_group()` 均未傳 `VpcId`（boto：`create_target_group(..., VpcId=...)`；CLI：`--vpc-id`）。NLB 的 target group 必須指定 VPC，故两实作在真实環境**建立 TG 必失敗**；mock 測試（FakeELBv2／fake runner）不會抓到。修復方向：constructor 或 `create_target_group` 加 `vpc_id` 參數（可選，未給時嘗試由 LB ARN describe 回填）。**本包未改代码**（範圍聲明：只寫本文件），留待主 agent 排程；修復後 `test_nlb_real.py` 应补一个 VpcId 传递断言。

另：9100 listener 建立後 `nc -zv … 9100` **timed out**——NLB 安全規則 `sg-07589cb0e4e7ee14b` 只開 80／443（實測 `describe-security-groups` 確認）。此为环境配置限制而非元件缺陷；gateway 上線時新 listener 埠需同步更新 NLB SG（属部署层待办，記入未解決事項）。

### 4. `nc` 連通（NLB 直接 DNS）

```text
$ nc -zv -w5 hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com 80
Connection to … (54.149.126.20) 80 port [tcp/http] succeeded!
$ nc -zv -w5 … 443
Connection to … (32.184.216.21) 443 port [tcp/https] succeeded!
$ curl -s -o /dev/null -w 'HTTP %{http_code}' http://…/
HTTP 301 connect=0.174s        # traefik 实际回应
```

### 5–6. external-dns 等效記錄＋命名慣例

集群現況：traefik namespace 有 `traefik` LoadBalancer Service（80:30879／443:30091、EXTERNAL-IP `<pending>`，即 NLB 由外部手動挂接的形态），**無 external-dns**（0 pods、無 DNS CRD）。故「external-dns 記錄」以手動 Route 53 API 等效验证：

```text
# CNAME（istest、redis-demo1）＋ A-Alias（aliastest，HostedZoneId Z18D5FSROUN65G）
# 三笔均 change 成功；清理前 zone 记录清单：NS、SOA、aliastest(A)、istest(CNAME)、redis-demo1(CNAME)

$ dig +short redis-demo1.tcp.hwyuan.uk @1.1.1.1
hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com.
32.184.216.21
54.149.126.20
$ nc -zv -w5 redis-demo1.tcp.hwyuan.uk 80
Connection to redis-demo1.tcp.hwyuan.uk (32.184.216.21) 80 port [tcp/http] succeeded!
$ dig +short aliastest.tcp.hwyuan.uk @1.1.1.1   # A-Alias 直接回 NLB IP
32.184.216.21
54.149.126.20
$ nc -zv -w5 aliastest.tcp.hwyuan.uk 443
Connection to … (54.149.126.20) 443 port [tcp/https] succeeded!
```

备注：us-west-2 NLB 的 alias hosted zone ID 为 `Z18D5FSROUN65G`（取自 AWS General Reference ELB 表；先前误用 `Z7LH42VLHUQNB` 被 Route 53 拒绝，已修正）。external-dns 对 NLB Service 产生的正是这种 A-Alias 记录，故本验证等效覆盖其输出形态。

### 清理還原確認

- listener 9100、TG `hwyuan-is-test-tg`：已删（NLB 回到 80／443、State `active`、TG 数 4 與實測前相同）。
- DNS：三笔测试记录已 DELETE，zone `Z023188618NBGYXDCXUFP` 回到 2 笔（NS＋SOA），与 `RESOURCE-INVENTORY.md` 记载一致。
- 未新建任何 NLB／EC2／集群资源；未改任何 repo 档案（除本文件）。

## 未解決事項

1. **缺陷 IS-1**：`nlb_real.py` 两 client 的 `create_target_group` 缺 `VpcId`，真实环境必失败（本包已用 workaround 验证其余写路径可用；修复＋测试回填留待主 agent）。
2. **external-dns 未部署**：集群无 external-dns controller；`<應用>-<用戶>.tcp.hwyuan.uk` 自动记录仍需部署 external-dns（或 gateway 自写 Route 53 记录）才成自动化。本包仅验证「记录形态＋解析＋连通」可行。
3. **NLB SG 埠范围**：`sg-07589cb0e4e7ee14b` 只开 80／443；gateway 每建一个新 listener 埠需同步开 SG（部署层自动化待办，与 `ops/cost-protection.md` 埠数上限检查串接）。
4. **NodePort Service 资源操作／IRSA**：维持 `WORKPKG-BJ.md` 回顾节所列缺口（K8s 资源操作、`irsa-tcp-gateway` 部署设定），本包未触及。
5. **TG target 健康**：4 节点中 2 个 unhealthy（ETP=Local 所致，见 `WORKPKG-DN.md`）；不影响本包结论，但 gateway 注册 target 后应等待健康再放行流量（实作层待办）。

## 重跑方式

```bash
export AWS_PROFILE=hwyuan AWS_REGION=us-west-2
cd hwyuan-operators/tcp-gateway && python3 -m pytest tests/ -q        # 28 passed
# 唯讀实测（不改资源）：
python3 -c "import sys;sys.path.insert(0,'.');from tcp_gateway.nlb_real import make_boto_nlb_client as m;\
c=m('arn:aws:elasticloadbalancing:us-west-2:175827184138:loadbalancer/net/hwyuan-apps-nlb/2afb41ee0a1b3723','us-west-2');\
print([(l.port,l.protocol) for l in c.list_listeners()])"
nc -zv -w5 hwyuan-apps-nlb-2afb41ee0a1b3723.elb.us-west-2.amazonaws.com 80
```
