# 工作包 JD：node-broker 1.28 回收與 EIP 例外——補強＋Lab 實測

> 2026-12-16 交付。目的：把 STATUS-MATRIX 1.28 列的「回收流程與 EIP 例外邏輯（純 mock）」補強為
> 「回收完整性邊界測試＋EIP 生命週期（含釋放）＋Lab 真實 EIP allocate/release 實測」。
> 限制遵守：未刪除或搬移任何檔案；未寫入任何金鑰；同一步驟失敗未達 3 次。

## 一、發現並修補的邏輯缺口（補強）

原有 `retire()`（回收）與 `request_eip()` 有兩個真實缺口，本輪修補：

| 缺口 | 風險（真實環境） | 修補 |
|---|---|---|
| `retire()` 不釋放已綁定的 EIP | 執行個體終止後 EIP 仍保留並**持續計費**（account-level idle EIP 費用），且 external-dns 記錄變成殭屍指向 | `node_broker/eip.py` 新增 `EipAllocator.release()`（移除 allocation＋DNS 記錄，**核准軌跡保留供稽核**）；`node_broker/ec2.py` 新增 `clear_eip()`；`broker.retire()` 在刪 SG 後、刪 IAM 角色前釋放 EIP（事件軌跡 `release-eip:`） |
| EIP 核准的連接埠從未同步到安全群組 | DoD 1.28 要求「安全群組只開核准的埠」，原實作核准 ports 只記錄、不生效 | `node_broker/ec2.py` 新增 `set_sg_allowed_ports()`；`broker.request_eip()` 配置 EIP 時把核准埠寫入節點 SG |

回收順序（含 EIP）定為：
`drain → terminate → unregister → delete-sg → release-eip（若有）→ delete-role（租戶無其他活躍節點時）→ 撤銷殘留 token`

## 二、新增測試（`tests/test_retire_eip.py`，17 個）

全部純記憶體 mock，不連 AWS：

**drain 狀态機（4）**
1. `test_drain_twice_rejected`：draining 節點不可再 drain。
2. `test_drain_terminated_node_rejected`：已終止節點不可 drain。
3. `test_retire_from_running_state`：running（未交付 token）節點可回收，登錄表同步清除。
4. `test_retire_launching_node_rejected`：launching 節點回收被狀态機拒絕（protect）。

**回收完整性與順序（5）**
5. `test_retire_order_with_eip_release`：有 EIP 節點的完整回收順序（含 `release-eip` 插入點）。
6. `test_retire_releases_eip_and_dns`：回收後 EIP 解除、DNS 記錄移除、`node.eip_allocation_id` 清空。
7. `test_retire_keeps_approval_record`：EIP 釋放但營運者核准軌跡保留（稽核）。
8. `test_retire_revokes_leftover_token`：未出現 Node 就回收 → 殘留 token 撤銷。
9. `test_retire_idempotent_no_double_role_delete`：回收事件軌跡只有一組。

**租戶多節點與角色刪除時機（2）**
10. `test_role_deleted_only_after_last_node`：三節點逐一回收，IAM 角色只在最後一個回收時刪除。
11. `test_retire_one_tenant_does_not_affect_other`：回收 jan 不影響 kim 的角色、實例與登錄。

**EIP 例外（6）**
12. `test_eip_syncs_sg_allowed_ports`：核准埠 (443, 8443) 同步到節點 SG。
13. `test_eip_approval_not_shared_across_tenants`：核准是（租戶、應用）配對，跨租戶拒絕。
14. `test_eip_approval_not_shared_across_apps`：同租戶不同應用拒絕。
15. `test_eip_second_request_without_new_approval`：同租戶＋應用第二節點沿用既有核准，DNS 記錄名各自正確。
16. `test_eip_release_idempotent`：release 冪等（第二次回 None，不炸）。
17. `test_eip_release_unknown_allocation_returns_none`：未知 allocation id 安全返回。

## 三、Lab 真實 EIP 實測（us-east-1，voclabs role）

真實 API 生命週期（allocate → describe → release → 確認歸零），可逆、無殘留費用：

| 步驟 | 指令 | 結果 |
|---|---|---|
| 配置 EIP（帶租戶 tag） | `aws ec2 allocate-address --domain vpc --tag-specifications ...Name=node-broker-jd-test,tenant=jd-lab` | `eipalloc-0c93a3750a96b7d1d` ✅ |
| 查詢確認 | `aws ec2 describe-addresses --allocation-ids ...` | PublicIp `54.227.214.71`、Domain `vpc`、兩個 tag 正確 ✅ |
| 釋放（回收流程對應動作） | `aws ec2 release-address --allocation-id ...` | exit 0 ✅ |
| 殘留檢查 | `aws ec2 describe-addresses` | `length(Addresses) = 0`（無計費殘留）✅ |

這驗證了補強後 `release()` 對應的真實 API 路徑可行，且 Lab 帳號權限允許 EIP 配置／釋放。
EIP 綁定到執行個體（`associate-address`）未測：Lab 無租戶節點（`describe-instances` 回空），
建執行個體超出本包範圍；綁定／解綁屬集群恢復後的 Lab 實測（維持矩陣原標記）。

## 四、測試證據（2026-12-16，本機）

```
$ cd /home/ubuntu/hwyuan/hwyuan-operators/node-broker && python3 -m pytest tests/ -q
.......................................................    [100%]
55 passed in 0.26s
```

- 原 38（22 核心＋16 AWS client 介面，WORKPKG-AE）全數不破壞。
- 新 17 ≥ 本包要求的補強數量。
- Python 3.14.9、pytest 9.2.0（同 VERIFY.md 環境）。

## 五、本輪改動檔案

- 修改：`hwyuan-operators/node-broker/node_broker/eip.py`（`EipAllocator.release()`）
- 修改：`hwyuan-operators/node-broker/node_broker/ec2.py`（`clear_eip()`、`set_sg_allowed_ports()`）
- 修改：`hwyuan-operators/node-broker/node_broker/broker.py`（`retire()` 釋放 EIP、`request_eip()` 同步核准埠）
- 新增：`hwyuan-operators/node-broker/tests/test_retire_eip.py`（17 tests）
- 修改：`hwyuan-operators/node-broker/STATUS.md`（JD 節）
- 新增：`docs/WORKPKG-JD.md`（本檔）

## 六、未解決事項（移交）

- **真實 IAM 回收**（`iam:DeleteRole`、boundary 政策文件）：Lab `iam:CreateRole` implicit deny
  （WORKPKG-I 已記），仍為 mock＋文件交付，標「正式環境驗證」。
- **EIP 綁定／解綁執行個體實測**：待集群 DiskPressure 解除、Lab 有節點後補測
  （`associate-address`／`disassociate-address`＋external-dns 記錄名 `<應用>-<用戶>.node.hwyuan.uk` 真實驗證）。
- **drain 的真實 Kubernetes 動作**（cordon＋evict）：DoD 為離集群邏輯驗證，mock 只標記狀态；
  實際 `kubectl drain` 屬整合測試。
- STATUS-MATRIX 1.28 列狀态建議由「部分」升為「邏輯補強完成＋EIP 真實 API 生命週期實測；
  IAM 回收與 EIP 綁定待正式環境／集群恢復」——矩陣更新屬 matrix 維護者職責，本包未改。
