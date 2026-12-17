# WORKPKG-BP — 3.2 內部滲透自查（SSRF／auth bypass／暴露面）

> 工作包識別：BP（Phase 3.2 外部滲透測試之內部對應可執行自查）
> 状态：**完成**（2026-12-16）
> 限制遵守：未刪除／搬移任何檔案；未修改 backend 程式碼（backend 291 passed 對照確認）；未寫入金鑰；非破坏性探测。

## 1. 目標與範圍

依 `docs/phase3/pentest-scope.md`，在不做真正對外攻擊的前提下，先完成內部對應的可執行自查，覆盖四大塊：

1. **portal-api 鑒權繞過**（S3）：production 後門封鎖、跨租戶 IDOR、admin 路由、高風險映像、fail-closed、限流。
2. **image-inspector SSRF**（S1）：私網黑名單、DNS rebinding、通訊協定限制、Kata egress NetworkPolicy 一致性；含 image-importer source/ca_bundle 對照。
3. **node-broker IAM 模擬**（S2）：permissions boundary、PassRole、跨租戶角色、user-data token 洩漏、token TTL/撤銷、SSM tag 條件、EIP 核准、生命周期回收。
4. **暴露面**：節點 port 探测（TCP＋HTTP 狀態碼，非破坏性），對照 SG 基線。

## 2. 交付物（全部新檔，無修改既有檔）

| 檔案 | 說明 |
|---|---|
| `docs/pentest/test_ssrf.py` | S 系列 6 項＋4 FINDING，standalone、可重跑、無網路請求 |
| `docs/pentest/test_auth_bypass.py` | A 系列 8 項＋2 FINDING，FastAPI TestClient standalone（in-memory SQLite，不触碰 dev.db） |
| `docs/pentest/test_node_broker_iam.py` | N 系列 10 項，純 mock（MockIAM/EC2/SSM）不連 AWS |
| `docs/pentest/exposure_probe.sh` | E 系列，curl／dev-tcp 探测 4 節點 ×9 port，自動對照 SG 基線判定 |
| `docs/pentest/run_all.sh` | 一鍵重跑：預設離線三套件；`--with-exposure` 加外部探测；`--with-operators-suite`／`--with-backend-suite` 加回归 |
| `docs/pentest/RESULTS.md` | 完整結果表（S/A/N/E 四系列＋回归＋發現匯總） |
| `docs/WORKPKG-BP.md` | 本檔 |

## 3. 重跑方式

```bash
cd /home/ubuntu/hwyuan
bash docs/pentest/run_all.sh                    # 離線三套件（SSRF／IAM／鑒權）
bash docs/pentest/run_all.sh --with-exposure    # 加外部暴露面探测（对自家節點，非破坏性）
# 可選回归：
bash docs/pentest/run_all.sh --with-operators-suite --with-backend-suite
```

需求：`hwyuan-portal/backend/.venv`（fastapi/sqlalchemy/pyjwt/pytest）；operators 測試為純 stdlib，系統 python3 亦可。

## 4. 执行結果摘要（2026-12-16）

- **測試項目总数 32（S10＋A10＋N10＋E 8 類），全部有結果；無 FAIL。**（验收要求 ≥8，达成）
- 回归：inspector 57 passed、importer 39 passed、node-broker 38 passed、backend 291 passed。
- **發現 10 項**（高 2／中 3／低 4／INFO 1），詳見 `docs/pentest/RESULTS.md` 發現匯總表。最高優先：
  1. **S7-1（高）**：image-importer 的 source 驗證只驗格式不擋私網／metadata 位址，且 importer 無 egress NetworkPolicy（與 inspector 不对称）→ SSRF 攪截單點依赖執行層。
  2. **A9（高，条件性）**：per-IP 限流直接信任 `X-Forwarded-For` 第一值，可偽造繞過；實際風險取決於正式部署 ALB 是否強制覆寫 XFF【不確定】。

## 5. 方法與邊界

- SSRF／IAM 测试全部以注入式 fake（resolver／Mock AWS client）重跑，**不发起真实网络请求、不连接 AWS**。
- 暴露面探测仅 TCP 连通性＋HTTP 状态码／响应头中继资料，**不送任何 payload、不记录任何 token 內容**。
- auth 测试用 in-memory SQLite＋dependency override，与 `tests/conftest.py` 同模式；**不改 backend 任何檔案**。
- AL 子代理並行修改 backend：本工作包僅唯讀 import 與執行其測試套件（291 passed 確認無衝突）。

## 6. 未解決事項（移交）

| 事項 | 建議接手 |
|---|---|
| S7-1／A9／A10 等 FINDING 的修補（涉及 backend／importer 程式碼） | 本工作包范围禁止改程式碼 → 移交對應开发工作包 |
| E3：6443/9345 由 SG 允許清單外 IP 複掃確認外部不可達 | 维運（需清單外掃描机）【不確定】 |
| 高風險映像 deny list 為名稱子字串比對，可用 digest／其他 registry 前綴繞過（`data/abuse.yaml` 檔頭自述，phase2-remaining.md §1.5 已列） | 准入層改 digest 比對（既有未解決項，非本包新增） |
| pentest-scope.md §8 空白回填表 | 本包范围限定只写 docs/pentest/，未回填；建议由 phase3 统筹工作包处理 |
| 3.1 租戶隔離測試因 DiskPressure BLOCKED 之重跑 | 磁盘紓缓后由 isolation-test 工作包重跑 |

## 7. 模型呼叫用量

本工作包實際約 13 次模型呼叫（≤25 限制內）。
