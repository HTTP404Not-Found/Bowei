# WORKPKG-MK：attach 真實 k8s exec client 實作＋tests（task 1.40／IL-2 接線）

日期：2026-12-16 範圍：`hwyuan-portal/backend/`＋本檔（未刪除或搬移任何檔案；
`sibling` 工作包 MM 已先落 `trust_k8s.py`，本包僅調整共用依賴版本，見下）

## 結論

`POST /v1/apps/{id}/attach` 的設計性 501（`NotImplementedExecClient`）已替換為
**真實 k8s exec client**：新模組 `app/services/k8s_exec_real.py` 經
`kubernetes.aio`（官方 async client，`WsApiClient`）走 WebSocket exec/attach
（subprotocol `v4.channel.k8s.io`）。開關為 `K8S_EXEC_BACKEND=kubernetes`
（預設 `mock` 維持 501，現有測試協定不變、前端無需改——IL-2 預言成立）。

attach 端點接線後：有 `command` → 等待執行結束，回 200 附
`exit_code`／`timed_out`／`stdout`／`stderr`（64KB 截斷）；無 `command` →
attach-to-main-process 探測（handshake 成功即 `attached: true`）。錯誤映射：
pod 不存在 → 404、k8s API／WS 失敗 → 502、kubeconfig／套件缺失 → 503、
mock backend → 501。audit（`app.attach`）記錄 `implemented` 真假與結果。

**協定層已對真叢集實測驗證**（2026-12-16 18:5x，probe 腳本 see 下節）：
通道框架、stdout/stderr 分通道、error channel 結束碼（exit 3）、tty resize
（JSON `{"Width","Height"}` → `stty size` = `50 100`）、stdin、server close 1000。
完整 live 驗證腳本 `scripts/verify_k8s_exec_live.py` 已就緒，但執行期間
**lab 叢集控制面突發不可達**（`16.147.49.51:6443` ping 100% loss、curl 逾時，
外部事件、非本包變更所致——本包只建/刪 namespace 與 pod，不可能致 API
server 下線），故三步驟全綠 run 與殘留資源清理待叢集恢復後補做（見未解 1）。

測試：新增 `tests/test_workpkg_mk.py` **38 條**（純函數、session 通道框架、
client seam 注入、factory、attach 端點 200/404/501/502/503/422、audit）。
全量 `pytest -q`：**611 passed**（基線 573＋38；含 sibling MM 的測試）。
所有新測試離線可跑（注入 seam＋fake WebSocket，不需 kubernetes 套件、
不需叢集）；`kubernetes` 採延遲 import（CI `.[dev]` 未安裝亦可 import 模組，
與 `route53_boto.py` 同一模式）。

## 逐項內容

### 1. `app/services/k8s_exec.py`（介面層微調，向後相容）

- `ExecClient.open_session` 改 **async**（真實實作需非阻塞完成 pod 解析＋
  WS handshake）；`NotImplementedExecClient.open_session` 同步改 async 拋
  `NotImplementedError`（router 呼叫路徑一致）。
- 兩類別加 `implements_real_exec` 旗標（False／True），router 據此寫 audit。
- `get_exec_client()` factory：`K8S_EXEC_BACKEND=kubernetes` 時回傳
  `KubernetesExecClient` **singleton**（lazy import、kubeconfig 延遲載入）；
  否則 `NotImplementedExecClient`。新增 `aclose_exec_client()`（shutdown 用、
  未初始化時 no-op）。
- `KubectlLogStreamer`／`MockLogStreamer`／`pod_selector_for` 未動。

### 2. `app/services/k8s_exec_real.py`（新檔，核心實作）

- **通道框架**（live 實測對齊）：每幀首 byte 為通道——`0` stdin、`1` stdout、
  `2` stderr、`3` error/status（metav1.Status JSON）、`4` resize
  （JSON `{"Width": cols, "Height": rows}`）。
- `KubernetesExecSession`（實作 `ExecSession` protocol）：`send_input`（通道 0）、
  `receive_output`（回下一塊輸出；error channel／close 幀 → None 表結束；
  空幀不視為結束——probe 實測見過通道 1 空幀）、`resize`（通道 4 JSON）、
  `close`（冪等 best-effort）；附加 `wait_complete(timeout)`（指令模式讀到
  結束碼；逾時 `timed_out=True`）、`exit_code`、`is_open`、`stdout_text`／
  `stderr_text`（limit 截斷）。
- `KubernetesExecClient`：
  - kubeconfig 解析序：explicit → `K8S_EXEC_KUBECONFIG` → `KUBECONFIG`
    （支援 `os.pathsep` 多路徑）→ `~/.kube/config` → in-cluster SA
    （`KUBERNETES_SERVICE_HOST`）。`persist_config=False`：**只讀取、不寫回、
    不記錄任何金鑰內容**。
  - namespace 解析：優先 `app.tenant.namespace`（DB source of truth，現況
    `t-<username>`），fallback `pod_selector_for(app)` 的 `tenant-<tenant_id>`
    約定（lazy-load 異常亦 fallback）。
  - pod 選取：只取 `Running`；先 label `hwyuan.uk/app-id == app.id`
    （設計文件 §4 約定），再 fallback pod 名稱 `== app.name`（現行 Argo
    部署現實——真叢集 tenant pod 尚無此 label）；同組多 pod 依名稱排序取
    第一個（確定性）。無候選 → `PodNotFoundError`。
  - `command` 非空 → `connect_get_namespaced_pod_exec_without_preload_content`；
    空 → `connect_get_namespaced_pod_attach_without_preload_content`
    （kubectl attach 語意，設計文件 §5.2）。stdin/stdout/stderr 全開。
  - 測試 seam：`pod_lister`＋`ws_opener` 必須成對注入（單給 → ValueError）；
    注入時不載入任何 kubernetes 設定。`close()` 釋放自建 aiohttp 連線池。
- 例外：`ExecClientConfigError`（→503）、`PodNotFoundError`（→404）、
  `ExecError`（session 已關閉等操作錯誤）。

### 3. `app/routers/streams.py`（attach 端點接線）

- `app_attach` 改 `async def`；移除 decorator 上硬編的 `status_code=501`
  （成功路徑改回預設 200；501 由 `NotImplementedError` → HTTPException 拋出，
  detail 保留「尚未接線」字樣——AK 測試協定不破）。
- 新增 query `timeout`（default 30、0<x≤300 秒）：指令模式等待上限。
- 成功 body：`{app_id, attached, mode(exec|attach), pod, namespace,
  exit_code, timed_out, stdout, stderr}`（探測模式無 exit_code 欄位）。
- audit：意圖列先寫（`implemented` 依 client 旗標）；成功後補記
  `pod`／`result`（結束碼）／`timed_out` 同一列。
- 串流中斷（`wait_complete` 拋例外）→ 502；`finally` 必 close session。
- 模組 docstring 同步更新（attach 協定表：200/400/404/501/502/503）。

### 4. `app/main.py`（lifespan）

shutdown 時 `await aclose_exec_client()`（mock backend 時 no-op）。

### 5. 依賴聲明

- `requirements.txt`：`kubernetes>=30`（sibling MM 先加）→ **`>=37.0.0`**
  （`kubernetes.aio` 自 37.0 起提供；MM 的同步 client 在 37 相容，全量測試
  含 MM 測試通過）。註解並記 MM／MK 兩用途。
- `pyproject.toml`：新增 optional extra `k8s = ["kubernetes>=37.0.0"]`
  （対齊 `aws` extra 模式；CI `.[dev]` 不裝、延遲 import 不受影響）。

### 6. `scripts/verify_k8s_exec_live.py`（新檔，live 驗證）

自建 temporarily namespace（`mk-exec-live-*`）＋ labeled busybox pod，三步驟：
① exec 指令（stdout/stderr 分通道＋exit 7）② tty resize → `stty size`
③ attach 探測（pods/attach handshake）。`finally` 必清理（刪 pod＋ns 並確認）。
同步 client 呼叫加 `_request_timeout=(5,30)`、非同步步驟加 `wait_for` 上限
（本輪遭遇叢集不可達時舊版會永阻塞——已修）。kubeconfig 只讀取。

### 7. `tests/test_workpkg_mk.py`（新檔，38 條）

純函數（kubeconfig 解析序／multipath、namespace fallback、pod 選取
label>name>Running>確定性、exit status 解析含防御路徑）、session（通道 0/4
寫幀位元組、stdout/stderr/空幀/error/close、wait_complete 結束碼與逾時、
close 冪等＋關閉後操作拋錯、截斷）、client seam（exec/attach 模式分派、
PodNotFound、seam 成對校驗、close no-op）、factory（mock 預設、singleton、
aclose、NotImplemented async 拋錯）、端點（501 mock＋audit implemented False、
200 指令模式含輸出/結束碼/audit implemented True、200 探測模式＋session 必
close、404、502、503、timeout 驗證 422）。

## Live probe 證據（2026-12-16 18:5x，叢集尚可達時）

probe 腳本（`kubernetes.aio` `WsApiClient` 直連，與本包實作同一 transport）：

```
PODS: [('mk-probe', 'Running')]
WS1: ClientWebSocketResponse protocol: None closed: False
WS1: STATUS-CHANNEL: b'{"status":"Failure",...,"reason":"NonZeroExitCode",
      "details":{"causes":[{"reason":"ExitCode","message":"3"}]}}'
WS1: CLOSE 1000
WS1: FRAMES: [(1, b''), (1, b'hello-mk\n'), (2, b'err-mk\n'), (3, b'{...exit 3...}')]
WS2: TTY-OUT: b'/ # \r/ # \x1b[J\r\n/ # stty size\r\n50 100\r\n/ # '
PROBE-DONE
```

解讀：stdout(1)／stderr(2) 分通道、結束碼 3 經 error channel(3) metav1.Status、
resize(4) JSON `{"Width":100,"Height":50}` → `stty size` = `50 100`（rows cols）、
stdin 可寫、server 於 status 後 close 1000。`parse_exit_status` 與之対齊。

## 修改檔案

| 檔案 | 變更 |
|---|---|
| `app/services/k8s_exec_real.py` | **新檔**：真實 exec client／session、kubeconfig 解析、namespace／pod 解析、seam 注入、延遲 import |
| `app/services/k8s_exec.py` | `open_session` 改 async＋`implements_real_exec` 旗標；`get_exec_client()` factory（`K8S_EXEC_BACKEND`）＋singleton；`aclose_exec_client()` |
| `app/routers/streams.py` | attach 端點 async 接線（200/404/501/502/503、timeout 參數、audit 結果補記、finally close）；docstring 更新 |
| `app/main.py` | lifespan shutdown 呼叫 `aclose_exec_client()` |
| `requirements.txt` | `kubernetes>=30` → `>=37.0.0`（aio 需要；MM 同步 client 相容） |
| `pyproject.toml` | 新增 `k8s` optional extra |
| `scripts/verify_k8s_exec_live.py` | **新檔**：live 三步驟驗證＋必清理＋有界 timeout |
| `tests/test_workpkg_mk.py` | **新檔**：38 條離線測試 |

## 驗證

```
$ .venv/bin/python -m pytest -q
611 passed, 1 warning in 28.83s        # 基線 573＋MK 38；含 sibling MM 測試
$ .venv/bin/python -m pytest tests/test_workpkg_mk.py -q
38 passed
$ KUBECONFIG=... scripts/verify_k8s_exec_live.py   # 待叢集恢復（未解 1）
```

## 未解決事項

1. **live 三步驟全綠 run＋殘留清理**：執行期間 lab 叢集控制面
   （16.147.49.51:6443）突發不可達（ping 100% loss、curl／kubectl 全逾時；
   外部事件，非本包所致）。恢復後需：① 跑
   `scripts/verify_k8s_exec_live.py` 確認三步驟 PASS；② 清理可能殘留的
   `mk-exec-probe`（18:3x protocol probe 所建，ns＋pod sleep 600 自終）與
   `mk-exec-live-*` namespace（若 setup 曾成功）。腳本已具 finally 清理＋
   有界 timeout，重跑安全。
2. **namespace／label 約定落差**：`pod_selector_for` 的 `tenant-<tenant_id>`
   與實際租戶 ns `t-<username>`（`Tenant.namespace`）不一致；且 Argo 部署的
   tenant pod 尚無 `hwyuan.uk/app-id` label（真叢集實測）。本包以
   tenant.namespace 優先＋名稱 fallback 覆蓋現況；正式落地需
   app-reconciler／tenant chart 補 label（或統一 ns 約定）後收緊為
   label-only。
3. **terminal WS 仍為 mock echo**（IL-3，另行工作包）：`KubernetesExecSession`
   已備好 `send_input`／`receive_output`／`resize`／`close`＋`wait_complete`，
   terminal 橋接（browser WS ↔ k8s exec WS、背壓、閒置逾時）可直接復用到。
4. **每租戶 concurrent session 上限**（設計文件 §4.3：建議 5、超出 close
   4429）：屬 terminal WS 接線範圍，本包（attach REST）未實作。
5. **in-cluster RBAC**：portal backend 的 ServiceAccount 需
   `pods/exec`＋`pods/attach`＋tenant ns 內 `pods list` 權限
   （`deploy/backend.yaml` 現無 SA／RBAC）；上線前需補（gitops 側）。
6. **`openapi.json`（backend 根）為舊快照**：attach 端點描述／狀態碼已變
   （無測試凍結該檔）；如需同步可經 `app.openapi()` 重新生成。
7. **sibling 協調**：MM 的 `requirements.txt` pin 由 `>=30` 提升為
   `>=37.0.0`（取交集；MM 同步 client 在 37 相容，全量測試通過）。若 MM
   後續有版本需求需兩包協調。