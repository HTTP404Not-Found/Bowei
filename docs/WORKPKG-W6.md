# WORKPKG-W6｜UA14 續：2.8 Sysbox 受控重測與衝突評估

> 日期：2026-12-17（CST；實驗窗口 UTC 2026-12-16 23:41–23:49）｜ predecessor：WORKPKG-UA14「⚠️ 待處理（1 項）」
> 範圍：`docs/evaluations/sysbox.md`（追加 §10，原文零修改）＋ worker-kvm 節點配置（受控變更＋還原）
> 環境：KUBECONFIG=`~/hwyuan/lab/kubeconfig.yaml`；AWS_PROFILE=hwyuan（SSM，us-west-2）
> 規則遵守：不刪不搬檔（測試產物即測即清）；不改 STATUS-MATRIX.md；繁體中文；模型呼叫預算 ≤80（實際約 30 次工具呼叫，遠低於預算）

## 1. 任務

UA14 2.8 sysbox 煙霧 2/2 失敗，根因線索【推定】：RH1 為修 whoami CrashLoop 把 worker-kvm 的 containerd drop-in 改回 `enable_unprivileged_ports=true`，與 sysbox-runc 衝突（LD 測通時為 `false`）。W6：評估能否兩全（per-handler false／whoami 改 non-root port／改 :8080），能試就試（受控變更＋還原）；若不行，定案「Sysbox 與 whoami 不兼容，優先 whoami」。

## 2. 做了什麼

1. **唯讀盤點**（kubectl＋SSM）：`RuntimeClass/sysbox` 定義（handler sysbox、nodeSelector 釘 worker-kvm）；whoami spec（test-app：`traefik/whoami:v1.10.2`、drop ALL、:80；demo：無 securityContext、:80）；platform traefik 监听端口（9100/8080/8000/8443，全 ≥1024）；worker-kvm 35 個 pod；drop-in 現值＋sha256 基線 `ea7c8c1f…`；sysbox 服務全 active（sysbox/mgr pid 581/fs pid 870）；host `ip_unprivileged_port_start=1024`；containerd `v2.3.7-k3s1`。另查 containerd 官方文件確認 `enable_unprivileged_ports` 語義（節點级、for all containers、可被 PodSandboxConfig 覆蓋）與 whoami `port` flag／`WHOAMI_PORT_NUMBER` env。
2. **State A（true，基線）**：A1 whoami:80 臨時 pod → Running；A2 sysbox 煙霧 → `FailedCreatePodSandBox`（UA14 錯誤第 3 次重現、字字一致）。
3. **受控變更**：SSM sed drop-in `true→false`（兩個布林值）→ `systemctl restart rke2-agent` → containerd ~3s ready、服務全 active。
4. **State B（false）**：B1 sysbox → Running＋`uid_map 0 165536 65536`（與 LD §8 一致）；B2 whoami:80 drop-ALL → Error `bind: permission denied`（重現 RH1）；B3 whoami:8080 → Running；B4 whoami:80＋pod sysctl → Running；B5 whoami:80＋CAP_NET_BIND_SERVICE → Running。窗口内生產 pod restarts 零新增。
5. **還原**：sed `false→true` → sha256 校验＝基線 `ea7c8c1f…`（SHA-OK）→ rke2-agent 重啟 → 服務全 active。
6. **State C（還原後驗證）**：C1 whoami:80 → Running；生產 whoami `8plrm`／traefik restarts 不變（1/1）；5 節點全 Ready；8 個測試 pod 全清（`app=w6-probe` 無殘留）。
7. **文件**：sysbox.md 追加 §10；建立本檔。

## 3. 結果矩陣

| 狀態 | drop-in | 測試 | 結果 |
|---|---|---|---|
| A1 | true | whoami:80 drop-ALL | ✅ Running（`Starting up on port 80`） |
| A2 | true | sysbox 煙霧 | ❌ FailedCreatePodSandBox（sysctl permission denied） |
| B1 | false | sysbox 煙霧 | ✅ Running（uid_map `0 165536 65536`） |
| B2 | false | whoami:80 drop-ALL | ❌ `listen tcp :80: bind: permission denied` |
| B3 | false | whoami:8080（env） | ✅ Running |
| B4 | false | whoami:80＋pod sysctl `…port_start=0` | ✅ Running |
| B5 | false | whoami:80＋CAP_NET_BIND_SERVICE | ✅ Running |
| C1 | true（還原） | whoami:80 drop-ALL | ✅ Running |

## 4. 路徑評估（任務例示）

- **(a) per-handler false**：❌ 不可行——containerd 官方：此選項為節點级 CRI 設定（`[plugins.'io.containerd.cri.v1.runtime']`），「for all containers which are not using host network」，無 handler 粒度。惟「節點级 false」（只 worker-kvm）可行且已實測（B 狀態），其他節點不受波及。
- **(b) whoami 改 port（:8080）**：✅ 實測可行（B3），但需連動 Service targetPort／IngressRoute／NLB health check，爆炸半径较大。
- **(c) whoami 加 cap（NET_BIND_SERVICE）**：✅ 實測可行（B5），轻微弱化 drop-ALL 姿勢。
- **(d) pod sysctl（本輪新發現，建議）**：✅ 實測可行（B4）且变更最小——whoami deployment 加一行 `sysctls: [{name: net.ipv4.ip_unprivileged_port_start, value: "0"}]`，无需改 port／cap。containerd 官方明示節點默认「if it is not overwritten by PodSandboxConfig」；kubelet 於 v1.37.3 直接接受（configz `allowedUnsafeSysctls` 僅 ip_forward 兩項）。集群升級後需重驗 safe list。

## 5. 結論

- **「Sysbox 與 whoami 不兼容，優先 whoami」作為絕對結論不成立**。精確表述：不相容存在於「節點级 `true`＋production whoami spec（drop ALL＋:80）」這個组合；**兩全方案＝節點 `false`＋whoami 一行 pod sysctl**（已實測）。
- **default 判定不變**：Kata＋dind 仍為 docker.sock 类工作负载 default（sysbox 巢狀容器網路不相容，見 sysbox.md §8；隔离弱於 Kata）。sysbox 重启用属集群配置決策，需 owner 核准（GitOps 变更超出本包範圍，未動）。
- UA14 §9 根因由【推定】升级為**實測證實**（受控 A/B 閉合）。
- 任務 2.8 维持「部分」（§5-3 Kyverno 互動、§5-5 上游維護狀態仍未實測）。

## 6. 改了哪些檔／哪些節點設定

- `docs/evaluations/sysbox.md`：追加 §10（原 86 行零修改）。
- `docs/WORKPKG-W6.md`：新建（本檔）。
- 節點 `hwyuan-worker-kvm`（`i-0eacd984ee9376403`）drop-in `10-sysbox.toml`：`true→false`（受控，sha256 `ea7e740e…`）→ `false→true`（還原，sha256＝基線 `ea7c8c1f85c00b42373e54a57b7bc20d3987f32afcd72b107dd52af9821c3694` 校验一致）。rke2-agent 重啟 2 次（每次 containerd ~3s ready）。
- **未動**：GitOps repo（whoami deployment、Service、IngressRoute）、STATUS-MATRIX.md、既有集群物件（`RuntimeClass/sysbox`、`sysbox-test` ns、生產 pod）、任何其他節點。

## 7. 驗證

- **還原驗證**：drop-in sha256＝基線；`rke2-agent`／`sysbox`／`sysbox-mgr`／`sysbox-fs` 全 active；C1 whoami:80 Running（`Starting up on port 80`）。
- **生產影響**：false 窗口内 whoami `8plrm`／traefik restarts 不變；5 節點全程 Ready。
- **清理**：8 個測試 pod（w6-w80-a、w6-sys-a、w6-sys-b、w6-w80-b、w6-w8080-b、w6-wsys-b、w6-wcap-b、w6-w80-c）全數刪除，無殘留。
- **SSM**：4 次 send-command（含前置勘察）全 Success；無任何密鑰内容落盤或列印。

## 8. 遺留建議

1. 若重启用 sysbox：worker-kvm drop-in 改 `false/false`＋whoami deployment 加 pod sysctl 一行（GitOps，需 owner 核准）；集群升級後重驗 kubelet safe sysctl 清单与 containerd 選項行為。
2. 若確認不再需要 sysbox：整體移除 drop-in＋`RuntimeClass/sysbox`（呼應 RH1 遺留建議 #1），worker-kvm 可回歸 Kata 用途。
3. UA14「待處理」項可由本包結案（受控重測已完成、根因已證實）。
4. sysbox 若重启用，§8 巢狀容器網路限制（bridge／host network 失敗）仍適用，docker.sock 类工作负载仍建議 Kata＋dind。