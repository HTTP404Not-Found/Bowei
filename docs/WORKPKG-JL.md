# 工作包 JL：1.39 Route 53 実書き込み（boto3 client 接上＋真建測試 record 後刪）

> 產生日期：2026-12-16。依據：`docs/WORKPKG-CO.md` §七（「Route 53 正式 client 未接：目前預設 in-memory，正式 boto3 client 待以 `set_route53_client()` 注入」）；`plan/docs/tasks.md` 1.39。
> 範圍聲明：只寫 `hwyuan-portal/backend/`（`app/`、`tests/`、`scripts/`、`requirements.txt`、`pyproject.toml`）與本檔；未改前端、未改 `hwyuan-gitops`、未改其他 `WORKPKG-*.md`；未刪除或搬移任何檔案；未寫入任何金鑰（憑據一律走 default credential chain：IAM role／`AWS_PROFILE`）。
> 測試基線：本包前 **371 passed** → 本包後 **420 passed**（新增 10 個測試＋兄弟工作包並行新增；JL 自身 10 個，舊測試零破壞）。重現：`cd hwyuan-portal/backend && .venv/bin/python -m pytest -q`。

## 一、任務內容

把工作包 CO 留下的 in-memory Route 53 skeleton 接上真 boto3 client，並對真 AWS 完成一次「建→驗→刪」寫入驗證。

| 項目 | 落點 |
|---|---|
| boto3 實作 | 新增 `app/services/route53_boto.py`：`BotoRoute53Client`（實作 CO 的 `Route53Client` Protocol：`upsert_record`／`delete_record`／`list_records`）、`create_boto_route53_client(profile, region)`、`apply_route53_backend()` |
| 注入點 | `app/main.py` lifespan 呼叫 `apply_route53_backend()`：`ROUTE53_BACKEND=boto3` 時經 `set_route53_client()` 注入真 client；預設 `memory`（離線／測試不打 AWS） |
| 依賴 | `requirements.txt`＋`pyproject.toml` 新增 `boto3>=1.35`（`route53_boto.py` 延遲 import boto3，未安裝 boto3 的環境骨架照常執行） |
| 離線測試 | 新增 `tests/test_workpkg_jl.py`（10 個，fake boto3 client，不打 AWS） |
| 真寫入驗證 | 新增 `scripts/verify_route53_live.py` |

## 二、實作細節

- **zone 解析**：`BotoRoute53Client` 以 `list_hosted_zones`（paginator）把委派網域名（`apps.hwyuan.uk` 等）解析成 hosted zone id 並快取；非委派網域拋 `Route53Error`（沿用 CO 的 `_validate_zone`）。
- **UPSERT／DELETE**：`change_resource_record_sets`；DELETE 前先用 `list_resource_record_sets` 查出既有 `ResourceRecords`（Route 53 DELETE 需完整記錄內容），記錄不存在時為 no-op（與 in-memory 冪等語義一致）。
- **值正規化**（Route 53 API 要求）：TXT 值自動加雙引號、CNAME 自動補尾點；`list_records` 讀回時還原（去引號／去尾點），應用層看到的格式不變。
- **型別過濾**：`list_records` 只回傳 `A`／`AAAA`／`CNAME`／`TXT`（NS／SOA 等系統記錄排除）。
- **憑據**：`boto3.Session(profile_name=...)`；`ROUTE53_AWS_PROFILE`／`ROUTE53_AWS_REGION` 環境變數可選；程式碼與本檔不含任何 access key。

## 三、真寫入驗證證據（2026-12-16）

AWS 帳號已有三個委派 zona（`aws route53 list-hosted-zones --profile hwyuan`）：

| Zone | Hosted Zone ID |
|---|---|
| tcp.hwyuan.uk | Z023188618NBGYXDCXUFP |
| node.hwyuan.uk | Z02644682AXFO1VE8B3Y1 |
| apps.hwyuan.uk | Z02622313PJERHS2R12NW |

執行（`cd hwyuan-portal/backend`）：

```
$ AWS_PROFILE=hwyuan .venv/bin/python scripts/verify_route53_live.py
[1/4] UPSERT jl-verify-1bf0541591.tcp.hwyuan.uk TXT ...
[2/4] LIST 驗證 ...
    OK：values=['workpkg-jl-live-verify'] ttl=60
[3/4] DELETE ...
[4/4] 確認已清除 ...
    OK：記錄已清除
RESULT: PASS        （exit code 0）
```

獨立清理確認（AWS CLI，真查真 zone）：

```
$ aws route53 list-resource-record-sets --profile hwyuan \
    --hosted-zone-id Z023188618NBGYXDCXUFP \
    --query "ResourceRecordSets[?contains(Name,'jl-verify')]" --output json
[]
```

→ 真 Route 53 寫入成功（UPSERT→LIST 驗證→DELETE→確認清除），無殘留記錄。

## 四、新增／修改檔案

- 新增：`app/services/route53_boto.py`、`tests/test_workpkg_jl.py`（10 測試）、`scripts/verify_route53_live.py`
- 修改：`app/main.py`（lifespan 注入 Route 53 backend）、`requirements.txt`／`pyproject.toml`（`boto3>=1.35`）

## 五、未解決／【不確定】

- **`ROUTE53_BACKEND=boto3` 尚未在正式部署啟用**：deploy 環境（ECS/EKS task role）需授予 `route53:ChangeResourceRecordSets`／`route53:ListResourceRecordSets`／`route53:ListHostedZones` 於三個委派 zona 後，設環境變數即可切換；本包只驗證本機 `AWS_PROFILE=hwyuan` 路徑。
- **`apps.hwyuan.uk` 萬用記錄未真寫**：依 architecture.md，`*.apps.hwyuan.uk` 由單一萬用記錄承接，1.39 分配不在該 zone 建 per-label 記錄；真寫入驗證選用 `tcp.hwyuan.uk`（per-label zona，語義正確）。萬用記錄本身若需建立屬基礎設施（terraform/dns）範疇。
- 測試基線 420 passed 含並行兄弟工作包新增的測試；JL 自身 10 個測試全過、舊測試零破壞。
