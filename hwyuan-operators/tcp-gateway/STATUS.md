# tcp-gateway（任務 1.30）STATUS

## 狀態：核心邏輯與單元測試完成 ✅

實作內容（Python 3.14，純記憶體 mock，不連 AWS、無真實網路呼叫）：

| 檔案 | 內容 |
|---|---|
| `tcp_gateway/capacity.py` | 容量計算：每台 NLB 可用 listener 數 = `min(50, floor(500 / 工作節點數))`（R6）；含反向計算 `max_workers_for_listeners` |
| `tcp_gateway/ports.py` | 埠分配表：NodePort 範圍 30000–32767、登記、釋放、释放池 FIFO 重用、偏好埠向後掃描 |
| `tcp_gateway/nlb.py` | `MockNLBClient`（listener / target group / target 註冊，纯記憶體）＋ `plan_sync` 期望狀態同步 |
| `tcp_gateway/gateway.py` | `TcpGateway`：建路由（分配埠 → 同號 listener + target group → 註冊所有工作節點實例）、CA 增減節點同步（`sync_all_workers`）、专属方案只註冊專屬節點、池滿拋 `PoolFullError` 提示改用專屬方案、删路由释放埠 |
| `tcp_gateway/dns.py` | `<應用>-<用戶>.tcp.hwyuan.uk` 名稱產生與驗證 |
| `tests/test_tcp_gateway.py` | 15 個單元測試全過 |

## 測試覆蓋

容量公式邊界（0/1/10/11/100/500/501 節點）、池滿、NodePort 分配、释放重用、偏好埠 fallback、同號 listener 建立、CA 扩容/縮容同步、专属節點隔離、删路由释放埠、DNS 名稱驗證。

## 未做（超出本任務範圍）

- 真实 AWS NLB client、external-dns 記錄、NodePort Service 的 Kubernetes 資源操作（DoD 中 `nc` 连通性實測屬整合測試，需真实環境）。
- IRSA（`irsa-tcp-gateway`）為部署層設定，非本元件邏輯。

## 2026-12-16 工作包 BJ 回顧（1.30）

- 上节「未做」中的「真实 AWS NLB client」已由工作包 AQ 补上介面层：`tcp_gateway/nlb_real.py`（`BotoNLBClient`：boto3 elbv2 延遲 import；`SubprocessNLBClient`：aws cli runner 可注入；皆实作 `nlb.NLBClient` Protocol）＋`tests/test_nlb_real.py` 13 測試；本元件現在共 **28 passed**（15 核心＋13 real-client）。詳見 `docs/WORKPKG-AQ.md`。
- 剩余缺口（需真实環境，仍未做）：真实 NLB 建立與外部 `nc` TCP/UDP 连通實測、external-dns 記錄、NodePort Service 的 Kubernetes 資源操作。
- 本包改動：僅本回顾节（无代码改动）；测试重跑 28 passed。

## 2026-12-16 工作包 ND 對照（1.30）

- IS-1 修正（WORKPKG-IS 未解事項 1，明示留主 agent）：`nlb_real.py` 兩種 client 的 `create_target_group` 缺 `VpcId`（真實環境必失敗）。現改為：建構子 `vpc_id` 顯式注入優先；未注入時以 `describe_load_balancers`／`aws elbv2 describe-load-balancers` 由 NLB ARN 反查並記憶體快取（每 instance 只查一次）；`make_boto_nlb_client`／`make_cli_nlb_client` 同步透傳 `vpc_id`。
- `tests/test_nlb_real.py` 新增 5 測試（VpcId 帶入、顯式注入跳過反查、快取只反查一次、CLI argv 含 `--vpc-id`）；本元件現在共 **33 passed**（原 28＋5）。
- 1.30 列對照結論見 `docs/WORKPKG-ND.md`；測試重跑 33 passed。