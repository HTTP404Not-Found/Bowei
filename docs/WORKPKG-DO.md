# WORKPKG-DO — 修 BP 高風險 FINDING：image-importer SSRF 守衛（S7-1）；XFF 限流問題移交（A9）

> 工作包識別：DO（BP 未解決事項之開發移交）
> 状态：**完成**（2026-12-16）
> 范围：`hwyuan-operators/image-importer/`＋本檔。**未修改 backend**（CO 在跑後端）；未刪除／搬移任何檔案；未寫入金鑰。

## 1. 目標

修 `docs/pentest/RESULTS.md` 兩項高風險 FINDING：

1. **S7-1（高）importer source 無 SSRF 守衛** — `validate_source` 接受
   `169.254.169.254:5000/metadata/latest`，`build_crane_command` 未呼叫
   `assert_public_host`；且 image-importer 目錄無任何 egress NetworkPolicy
   產生器（與 image-inspector 不对称）。→ **本包已修**。
2. **A9（高）X-Forwarded-For 偽造繞過 per-IP 限流** —
   `backend/app/middleware.py:36-37` 直接取 XFF 第一值作為 per-IP 鍵；
   limit=3 時带 7 個不同偽造 XFF 值全部 200。→ **僅寫建議，移交 CO**
   （後端在 CO 手，本包不改 backend 程式碼）。

## 2. S7-1 修正內容（已實作＋測試）

### 2.1 新增 `image_importer/ssrf.py`（SSRF 守衛）

與 image-inspector `assert_public_host` 同構的守衛，可注入 resolver：

| 函式／常數 | 說明 |
|---|---|
| `is_private_address(host)` | IP 字面量比對私網黑名單（含 IPv4-mapped 展開） |
| `assert_public_host(host, *, resolver=None, allowed_schemes=("http","https"))` | IP 字面量直接檢查；主機名格式檢查＋（有 resolver 時）解析逐一位址檢查（DNS rebinding：混合回覆含私網即拒）；URL 仅 http/https；纯數字/點形式（`0177.0.0.1`、`2130706433`）直接拒絕；畸形 URL 包成 `UnsafeURLError` 不抛裸 `ValueError` |
| `validate_source_public(source, *, resolver=None)` | 取 source 主機部分後套用守衛 |
| `extract_source_host(source)` | `registry:port/path` → 主機部分 |
| `EGRESS_BLOCKED_CIDRS` | 黑名單常數（與守衛、NetworkPolicy 共用同一份，測試驗證一致性） |
| `PrivateAddressError`／`UnsafeURLError` | 皆為 `PathRuleError` subclass — 呼叫端既有 fail-fast 捕獲語意不变 |

黑名單相对 inspector 额外涵盖 S7-3（中風險）点名的網段：
`100.64.0.0/10`（CGNAT）、`0.0.0.0/8`、IPv6 `fe80::/10`（link-local）。
（inspector 侧的 S7-3 未修 — 不在本包范围，見 §5。）

### 2.2 接線（命令產生層守衛，RESULTS.md 建議修法）

- `paths.validate_source(source, *, resolver=None)` — 格式檢查後立即套用
  SSRF 守衛（延遲 import 避免循環）。
- `crane.build_crane_command(request, target, *, resolver=None)` — 命令产生前
  對 `request.source` 守衛（直接堵死「命令层组合出指向 metadata 的 crane pull」路徑）。
- `planner.ImportPlanner(existing_digests=(), *, resolver=None)` — resolver 注入
  贯穿 validate→build_crane_command，供正式執行層做 DNS rebinding 檢查。
- `resolver=None`（預設）：只做 IP 字面量／主機名格式檢查，**不發任何網路請求**
  — 离線單元測試語意不变（既有 39 測試全数保留通過）；正式執行層（Kata Job）
  应注入 resolver，並由 §2.3 的網路層政策兜底。
- `__init__.py` 导出新公開 API。

### 2.3 新增 `image_importer/egress_policy.py`（第二層防護）

`build_egress_network_policy(job_name, *, namespace="hwyuan-import")` —
importer Job 的「只出不進、僅網際網路＋DNS」Egress NetworkPolicy，與
inspector `kata_job.build_egress_network_policy` 同款語意：

- `0.0.0.0/0` minus `EGRESS_BLOCKED_CIDRS`（含 `169.254.0.0/16` metadata），僅 TCP 443/80。
- DNS 放行限縮 kube-system（53 UDP/TCP）。
- podSelector：`app.kubernetes.io/name: image-importer` ＋ `job-name`。
- job_name／namespace 格式驗證（防注入）；只产生 YAML 字串，不連叢集。
- NetworkPolicy ipBlock 不支援 IPv6 — IPv6 私網由 ssrf.py 應用層守衛处理。

### 2.4 新增 `tests/test_ssrf.py`（66 測試）

纯本地逻辑、resolver 全部注入 fake、無任何真實網路呼叫。覆盖：

- **S7-1 回歸**：pentest 原始挑釁 source `169.254.169.254:5000/metadata/latest`
  经 `validate_source`／`ImportPlanner.plan`／`build_crane_command` 三層均拒绝。
- 私網字面量矩阵（127/8、10/8、172.16/12、192.168/16、169.254/16、CGNAT、
  0.0.0.0/8、::1、fc00::/7、fe80::/10、IPv4-mapped）。
- 十進位/整數 IP 變體（`127.1`、`2130706433`）拒绝。
- DNS rebinding：混合回覆（公開＋私網）拒绝；纯公開通过；无法解析拒绝。
- URL 形式：metadata URL 拒绝、file/gopher/dict 協定拒绝、畸形 URL 包成
  `UnsafeURLError`、`host:port` 形式、空 host。
- **不誤殺**：`docker.io`／`ghcr.io`／`nvcr.io`／`mcr.microsoft.com`／
  `registry.corp.example[:5000]` 等既有測試來源仍通過。
- Policy YAML 解析驗證：blocked CIDR 與守衛黑名單一致、port 443/80/53、
  kube-system DNS 限縮、podSelector、非法 job_name/namespace 拒绝。

## 3. 执行結果（2026-12-16，Python 3.14.9、pytest 9.2.0）

| 套件 | 指令 | 結果 |
|---|---|---|
| image-importer | `python3 -m pytest tests/ -q` | **105 passed**（原 39 全数保留＋新 66） |
| image-inspector | `python3 -m pytest . -q` | 57 passed（未改，回归確認） |
| node-broker | `python3 -m pytest tests -q` | 38 passed（未改，回归確認） |
| backend | `.venv/bin/python -m pytest tests -q` | 291 passed（未改，回归確認） |

修改檔案清單（全部在 `hwyuan-operators/image-importer/`）：

- 新增：`image_importer/ssrf.py`、`image_importer/egress_policy.py`、`tests/test_ssrf.py`
- 修改：`image_importer/paths.py`（validate_source 接守衛）、
  `image_importer/crane.py`（build_crane_command 接守衛）、
  `image_importer/planner.py`（resolver 注入）、
  `image_importer/__init__.py`（導出）、`STATUS.md`（DO 回顾节）
- 新增：`docs/WORKPKG-DO.md`（本檔）

## 4. A9 移交建議（XFF 限流 — 不改 backend，僅建議）

现象：`hwyuan-portal/backend/app/middleware.py:36-37`：

```python
ip = request.headers.get("x-forwarded-for", request.client.host if request.client else "unknown")
ip = ip.split(",")[0].strip()
```

XFF 完全由客戶端可控；任何攻擊者每个請求带不同偽造 XFF 值即可无限繞過
per-IP 限流（pentest 實測 limit=3、7 個偽造值全部 200）。

建议（依优先级）：

1. **確認前置 ALB/WAF 是否强制覆寫 XFF**（RESULTS.md 標【不確定】）。若 ALB 以
   「附加而非保留」模式重寫 XFF（追加真实 client IP 到右側、丢弃客戶端自帶值），
   风险已缓解 → 記錄為已緩解即可。**先做這個確認，再决定改不改程式碼。**
2. 若無强制覆寫：改用 `request.client.host`（TCP 連線來源，不可偽造）作为
   per-IP 鍵，或在明确知道proxy 链長度时取 XFF **倒数第 N 值**（N＝可信 proxy 數），
   而非第一值。
3. 纵深防御：ALB/WAF 层限流（per-source-IP）作为第一道；应用层 middleware
   定位为 testable 的第二道（其 docstring 已自述此意）。
4. 无论采哪种方案，补一条回归测试：limit=N 时带 M>N 个不同偽造 XFF 值的請求
   应收到 429（可直接扩展现有 `docs/pentest/test_auth_bypass.py` A 系列）。

## 5. 未解决事项（移交）

| 項目 | 严重度 | 说明 |
|---|---|---|
| A9 XFF 限流 | 高 | 本包仅建议（§4）；backend 在 CO 手 |
| `docs/pentest/test_ssrf.py` S7 段落 | — | S7-1 已修，但该腳本 s7() 假设 `validate_source` 不抛錯，重跑会在 S7 段落抛 `PrivateAddressError` 中断（这本身即是修正生效的证明）。建议后续工作包更新腳本：S7-1 改为断言拒绝（回归测试），并同步 RESULTS.md |
| S7-2 ca_bundle 路徑未驗證 | 低 | importer `ImportRequest.ca_bundle` 可为任意路径；建议限制租户专属目录前缀（未在本包范围） |
| S7-3 inspector 侧私網黑名單缺口 | 中 | `image-inspector/inspector.py` 的 `is_private_address` 仍未涵盖 fe80::/10、100.64.0.0/10、0.0.0.0/8 — importer 侧已涵盖（本包），inspector 侧未动 |
| A10 fallback JWKS `verify_iss=False` | 中 | backend 侧，未动 |
