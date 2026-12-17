# 工作包 KU：1.26／1.27／1.27a node-broker 實測（替代 IT，增量寫檔）

> 2026-12-16 執行。目的：在 WORKPKG-AE（介面＋fake 測試）與 WORKPKG-JD（EIP 真實 API）之後，
> 對 1.26／1.27／1.27a 做「能實跑就實跑」的實測：SSM token 交付、health check、attestor 登錄表整合。
> 限制遵守：只寫本檔（未改其他檔案）；未刪除或搬移任何檔案；未寫入任何金鑰；同一步驟失敗未達 3 次。
> 本檔為增量寫入：每完成一小步即回填結果。

## 環境（實測前確認）

| 項目 | 值 |
|---|---|
| Python | 3.14.9（pytest 可用） |
| boto3 | 1.43.115 ✅（BotoSSMClient 可建真實 client） |
| aws CLI | 1.46.1（`/home/ubuntu/.local/bin/aws`）✅ |
| Go | /usr/local/go/bin/go ✅（不在 PATH，需匯入） |
| AWS profile | `hwyuan`（region `us-west-2`；default profile 為 us-east-1） |
| KUBECONFIG | `/home/ubuntu/hwyuan/lab/kubeconfig.yaml` ✅ 可連線 |
| 集群 | **已恢復**：5 節點全 Ready（4 worker＋1 control-plane，v1.37.3+rke2r1）——先前 DiskPressure 阻塞已解除 |

## 第一步：既有測試套全部重跑（實測基線）

| 套 | 指令 | 結果 |
|---|---|---|
| node-broker（Python） | `python3 -m pytest tests/ -q` | **55 passed in 0.15s** ✅（22 核心＋16 AWS client 介面＋17 回收／EIP） |
| node-attestor（Go） | `go test -count=1 ./node-attestor/` | **ok 0.021s** ✅（20 tests） |
| node-attestor vet | `go vet ./node-attestor/` | 通過（無輸出）✅ |

基線確認：WORKPKG-AE／JD 交付後無迴歸。

## 第二步：集群健康檢查（health check 實測）✅

集群 **DiskPressure 已解除**（先前 1.27 實測阻塞原因），5 節點全 Ready：

| 節點（instance） | kubectl Ready | DiskPressure | rke2 服務（SSM 實測） | 根磁碟使用率 |
|---|---|---|---|---|
| ip-172-31-8-178（control，i-089739bd5c907ece9） | True | False | `rke2-server=active` | 48% |
| ip-172-31-0-41（worker-3，i-0e7dea754142475b3） | True | False | `rke2-agent=active` | 59% |
| ip-172-31-6-23（worker-2，i-09ea8faaf36422b4e） | True | False | `rke2-agent=active` | 70% |
| ip-172-31-30-184（worker-1，i-0be8fe69d3ce5fab2） | True | False | `rke2-agent=active` | 77% |
| ip-172-31-38-199（worker-kvm，i-0eacd984ee9376403） | True | False | `rke2-agent=active` | 48% |

實測方式：`kubectl get nodes`（conditions）＋**經 SSM Run Command 對全部 5 instance 送健康探測腳本**
（`systemctl is-active rke2-server/rke2-agent`＋`df -h /`），command id `ea2401d4-1907-4963-bade-9a5811dc7df5`，
5/5 `Success`。kube-system rke2-canal／coredns 全 Running。

備註：worker-2／worker-1 已帶 `node-restriction.kubernetes.io/pool=shared` 標籤——與 attestor 的
`PoolLabelKey` 同一語彙（`attestor.go`），代表既有標記鏈路已部分落地；control 與 worker-3／kvm 尚無 pool 標籤。
`mem_avail_mb` 欄位因 SSM 參數跳逸問題為空（不影響結論；kubectl conditions 已確認無 MemoryPressure）。

## 第三步：AWS／SSM 現況探查（token 交付前提）✅

`AWS_PROFILE=hwyuan`、region **us-west-2**（集群實際位置；JD 包的 EIP 實測在 us-east-1）：

| 探查 | 結果 |
|---|---|
| `ec2 describe-instances` | 5 個 running instance（control＋4 worker），**全部無 `tenant` tag**（Lab 無租戶節點，與 JD 包發現一致） |
| `ssm describe-instance-information` | **5/5 agent Online**，版本 3.3.4793.0——SSM Run Command 交付通道可用 |
| 無害 SSM 探測（worker-3） | `send-command`（echo＋uptime）→ command id `d567e315-8e26-4af3-88a2-6e3ff92fe4aa` → **`Success`／rc=0**，輸出正確 |
| SSH 直達 | `~/.ssh/config` 無 Lab 主機條目；改以 SSM 作為唯一遠端執行通道（與 DoD 設計一致） |

結論：**真實 SSM 交付路徑在本帳號／區域可行**（IAM 允許 `ssm:SendCommand`、agent 全在線）；
但 node-broker 的「限租戶節點 tag」預檢（`aws_ssm.py:_check_tenant_tags`）會拒絕所有無 tenant tag 的 Lab instance——
這是設計行為，端到端 token 交付仍需租戶節點（見第四步）。

## 第四步：SSM token 交付實測 ✅（含真實 bug 發現）

### 4A 真實 client 接線＋租戶 tag 預檢（本機，真實 boto3／aws CLI）

腳本：scratch `step4_client_guard.py`（不改 repo 任何檔案）。目標 instance：worker-3 `i-0e7dea754142475b3`（running、SSM Online、**無 tenant tag**）。

| # | 實測項 | 結果 |
|---|---|---|
| 1a | **BUG 重現**：`BotoSSMClient(profile_name=…, region_name=…)` 預設路徑 | **TypeError：`Session.client() got an unexpected keyword argument 'profile_name'`** ❌ |
| 1b | `BotoSSMClient(client=<boto3.Session 建的真實 client>)` 注入路徑 | 構造成功（client 型別 `SSM`）✅ |
| 2a | 真實 boto3 client → 無 tenant tag 送 `send_command` | 本地預檢拒絕 `SsmSendDenied`（**無任何 AWS API 呼叫**）✅ |
| 3a/3b | `AwsCliSSMClient`（真實 aws CLI subprocess 路徑）→ 無 tenant tag | 構造成功；預檢拒絕 `SsmSendDenied` ✅ |
| 4a | `TokenService`＋真實 client：`TOKEN_TTL_SECONDS=900`、`create_commands=['rke2 token create --ttl 15m']` | ✅ |
| 4b/4c | `deliver()` 接真實 client（無 tag 目標）→ 拒絕、`delivered_via=None`（token 未外送） | ✅ |
| 5 | 過期 token（時鐘注入＋901s）→ `TokenExpiredError` 拒絕交付 | ✅ |

**Bug（未修，範圍只允許寫本檔）**：`node_broker/aws_ssm.py` `BotoSSMClient.__post_init__` 叫
`boto3.client("ssm", profile_name=…, region_name=…)`——`boto3.client()` **不接受** `profile_name`（那是
`boto3.Session()` 的參數），所以「未注入 client」的預設路徑對任何真實 boto3 都必炸 TypeError。
既有 16 個測試全部注入 fake client，故未暴露。建議修法（供後續工作包）：

```python
session = boto3.Session(profile_name=self.profile_name)
self.client = session.client("ssm", region_name=self.region_name)
```

### 4B 真實 rke2 token 生命週期（control node `i-089739bd5c907ece9`，經 SSM Run Command）

在真實 server 上跑完整「建立→列表→撤銷→驗證歸零」，**所有輸出遮罩（≥16 字元 → `[REDACTED]`），token 秘密不回傳、不落盤**：

| 步驟 | 指令（node 上實跑） | 結果 |
|---|---|---|
| 建立 | `rke2 token create --ttl 15m --description ku-live-probe` | **rc=0** ✅；輸出遮罩後為 `[REDACTED]::[REDACTED]` 格式 |
| 列表 | `rke2 token list -o json` | rc=0；entry keys=`[description, expires, groups, token, usages]`；**`token` 欄位被 server 遮罩為 `{}`**（list 永不暴露秘密）✅ |
| token 後設 | 同上 | `expires=2026-12-16T09:55:57Z`（建立時刻＋**精確 15 分鐘**→ TTL 由 server 強制）✅；`usages=[authentication, signing]`、`groups=[system:bootstrappers:rke2:default-node-token]` |
| 撤銷（＝DoD「Node 出現後立即撤銷」的真實 API） | `rke2 token delete hbq7qr`（token ID 由 kube-system bootstrap-token Secret 名取得，**非秘密**） | `bootstrap token "hbq7qr" deleted`、rc=0 ✅ |
| 驗證歸零 | `rke2 token list -o json` → `[]`；kube-system `type=bootstrap.kubernetes.io/token` Secret → **count=0** | ✅（rke2 token delete 同時清掉 rke2 store 與 k8s Secret；無殘留） |

command ids：`a8a238ad-cda0-4a52-8fb7-3b0911baef30`（create 成功）、`ceaf3b84-…`（list 遮罩驗證）、
`a5a25037-d406-44c3-851f-8807ce83ad2a`（delete＋驗證）、`f2a23760-…`（最終歸零確認）。

**額外發現（寫進文件供後續包）**：
1. rke2 server **不** enforcing 900s 上限（`--ttl` 接受任意時長、default 24h）——900s 上限是 node-broker
   `TokenService` 的政策（已有單元測試）；真實環境需兩層都守。
2. `rke2 token list` 遮罩 token 值 → 真實 TokenService 必須在 **create 當下**擷取 token 值（經 SSM 交付），
   不能靠 list 回撈；這與 `token.py` 現有設計（create 即持有 secret）一致。
3. token ID 為 6 字元（`hbq7qr`），删除以 ID 為鍵；kube-system Secret 名＝`bootstrap-token-<id>`。

### 4C 端到端「token 經 SSM 寫入租戶節點」——本輪無法實跑（原因明確）

- Lab 5 個 instance **全部無 `tenant` tag**（第三步）→ node-broker 預檢（設計行為）拒絕對其送達；
- 建租戶節點需 `iam:CreateRole`（Lab implicit deny，WORKPKG-I/JD 已記）＋ RunInstances（超出本包範圍）；
- 對共享 worker 實跑 `deliver()` 的 script 會 `systemctl restart rke2-agent`（干擾集群）——刻意不執行。
- **已實跑替代**：真實 SSM Run Command 通道本身（4A 探測＋第二步健康探測，均 Success）；真實 rke2 token
  create/delete（4B）。未實跑的最後一哩＝「對有 tenant tag 的真實 instance 執行 token-file 寫入 script」，
  需正式環境租戶節點。

## 第五步：attestor 登錄表整合實測（1.27a）✅（跨語言全鏈路）

### 5A Python 端：node-broker 完整流程實跑（真實 repo 模組，SSM 用 MockSSMClient）

腳本 `step5_broker_flow.py`（scratch，不改 repo）。實跑結果：

| 階段 | 動作 | 結果 |
|---|---|---|
| 1.26 | `create_node(aku)` → 建角色／SG／LT → RunInstances → **啟動前登錄** | `i-0002` 建立；`registry={'i-0002':'aku'}` ✅（DoD 1.27a「啟動前登錄」） |
| 1.26 | 同租戶第二節點＋異租戶（bemi／windows） | `i-0003`（aku）、`i-0005`（bemi, windows）✅ OS 參數化 |
| 1.27 | `mark_running` → `deliver_token` | SSM `cmd-0001`（AWS-RunShellScript、2 條命令）、state→`token-delivered`、`tok-0001` ✅ |
| 1.27 | `on_node_appear`（Node 出現） | 登錄表核對一致 → **立即撤銷 token**（`revoked=True`）→ state→`ready` ✅；撤銷後再交付被拒（`TokenExpiredError：已刪除`）✅ |
| 1.27a | 不在登錄表的節點 `i-fake-not-registered` | **拒絕**（`不在登錄表或租戶不符`，fail-closed）✅ |
| 1.27 | `replace_if_unhealthy(node2, healthy=False)` | 回收順序完整：`drain→terminate→unregister→delete-sg` → 新節點 `i-0006` → 新 token `tok-0003`／`cmd-0002` ✅（健康檢查失敗自動替換） |
| 1.27a | 登錄表匯出 JSON | `{i-0002:aku, i-0005:bemi, i-0006:aku}` → scratch `ku-registry.json` |

### 5B Go 端：真實 attestor 程式碼＋真實登錄表 JSON（跨語言整合）

`go-attest-integ/main.go`（scratch module，`replace` 指向真實 `hwyuan-operators`，**編譯真實 `attestor.go`／`aws_client.go`**）；
`JSONRegistrationStore` 實作 `RegistrationStore` 介面讀 5A 匯出的 JSON（真實部署時為 S3／API，屬部署層）。

| 情境 | 輸入 | 結果 |
|---|---|---|
| 1 專屬節點通過 | `i-0002`（登錄 aku）＋EC2 tag `aku`、AZ 一致 | `Attested=true`、`Pool=dedicated`、Labels=`{pool:dedicated, tenant:aku}`、移除 startup taint、**無告警** ✅ |
| 2 租戶 tag 不符 | `i-0005`（登錄 bemi）＋EC2 tag `bemi-mismatch` | 拒絕、AlertType=`tenant-mismatch`、SNS 送出 1 ✅ |
| 3 手動加入 | `i-not-in-registry`、無 ASG、不在登錄表 | 拒絕、AlertType=`manual-join`、**保留 taint**（TaintsToRemove 空）、SNS 1 ✅ |
| 4 登錄表不可讀 | 登錄表檔案不存在 | **fail-closed**：拒絕、AlertType=`registry-unavailable` ✅ |

**`INTEGRATION: PASS（4/4 情境，跨語言 登錄表→attestor 全鏈路）`**——registry.py（Python）匯出的登錄表，
經 JSON 適配直接被真實 Go attestor 讀取，標籤／taint／告警決策全部正確。

### 5C 未實跑部分（原因明確）

- 真實登錄表來源（S3／API）：屬部署層，需架構決策（AE 包未解決事項已記）；本輪以 JSON 檔適配證明**介面形狀可直接對接**。
- attestor 為 static pod 部署進 rke2 集群：需 aws-sdk-go-v2 綁定＋部署（AE 包「未做」清單）。

## 結論（DoD 對照）

| DoD | 本輪狀態 | 證據 |
|---|---|---|
| 1.26 建立節點 | mock 全流程＋真實 client 構造/預檢實測；**真實 boto3 預設路徑有 bug**（4A-1a）；Lab 禁建 role 故無真實 RunInstances | 第二步～4A |
| 1.27 token 交付與健康 | **真實 SSM Run Command 通道實測 Success**（探測＋5 節點健康檢查）；**真實 rke2 token create/delete 生命週期實測**（TTL 15m 強制、撤銷、歸零）；端到端「寫入租戶節點」需租戶節點（Lab 無） | 第二步、4A、4B、4C |
| 1.27a 登錄表比對 | **跨語言整合實測 PASS 4/4**（registry.py→JSON→真實 Go attestor）；真實來源（S3／API）屬部署層 | 5A、5B |

矩陣狀態建議（屬維護者職責，本包不改 STATUS-MATRIX.md）：1.26／1.27／1.27a 維持「部分」，但備註可更新為
「SSM 通道與 rke2 token 生命週期已 Lab 實測（2026-12-16 KU）；發現 BotoSSMClient 預設路徑 bug；端到端交付待租戶節點」。

## 證據索引

| 證據 | 位置／ID |
|---|---|
| 基線測試 | pytest 55 passed／go test ok 0.021s／go vet 通過（第一步） |
| 集群健康 | kubectl conditions（DiskPressure=False ×5）；SSM 健康探測 `ea2401d4-1907-4963-bade-9a5811dc7df5`（5/5 Success） |
| SSM 探測 | `d567e315-8e26-4af3-88a2-6e3ff92fe4aa`（Success／rc=0） |
| rke2 token 生命週期 | `a8a238ad-…`（create）、`ceaf3b84-…`（list 遮罩）、`a5a25037-…`（delete）、`f2a23760-…`（歸零確認） |
| 4A 預檢腳本 | scratch `ku/step4_client_guard.py`（bug 重現＋5 項預檢） |
| 5A 流程腳本 | scratch `ku/step5_broker_flow.py`；登錄表 `ku-registry.json` |
| 5B 整合程式 | scratch `ku/go-attest-integ/`（`INTEGRATION: PASS 4/4`） |

## 未解決事項（供後續工作包）

1. **BUG（blocking 1.27 真實使用）**：`BotoSSMClient` 未注入 client 的預設路徑必炸 TypeError（`boto3.client()` 不接受 `profile_name`）；修法見 4A。既有測試全注入 fake 故未暴露——建議後續包修＋補「真實 boto3 構造」測試（可離線：monkeypatch boto3.Session）。
2. **端到端 token 交付**：需有 `tenant` tag 的真實租戶節點（正式環境）；Lab 無（建節點需 `iam:CreateRole`，implicit deny）。
3. **RegistrationStore 真實實作**（S3／API）：屬部署層，需架構決策；本輪 JSON 適配已證明介面可對接。
4. **900s TTL 雙層守**：rke2 server 不強制 900s 上限（default 24h）；node-broker `TokenService` 已守（單元測試），部署時 IAM policy／程序應再加一道。
5. **健康檢查自動替換的真實端**：`replace_if_unhealthy` 的回收／建立仍為 mock；真實 drain（cordon＋evict）與 terminate 待集群正式租戶節點。
6. **attestor 部署**：static pod＋aws-sdk-go-v2 綁定未做（AE「未做」清單沿用）。

## 限制遵守

- 只寫 `docs/WORKPKG-KU.md`（本檔）；未改任何 operators 程式碼、STATUS.md、STATUS-MATRIX.md。
- 未刪除／搬移任何檔案；scratch 腳本全在 `~/.hermes/profiles/mian/cache/scratch/ku/`。
- 未寫入任何金鑰：token 輸出全程遮罩（≥16 字元→`[REDACTED]`）、token 值不回傳本機、測試用 token 已撤銷且集群無殘留（count=0）。
- 同一步驟失敗未達 3 次即停手（4B 清理階段曾 3 次調整方法，最終成功；無步驟達停手線）。