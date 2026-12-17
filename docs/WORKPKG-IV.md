# 工作包 IV：1.11a 叢集端 eviction 門檻與寫爆實測（emptyDir ephemeral-storage limit）

> 產生日期：2026-12-16。依據：`plan/docs/tasks.md` 1.11a DoD（行 128–129）、`docs/WORKPKG-Z.md` 未解決事項 6（1.11a 叢集層三項未做）、`docs/WORKPKG-CF.md`（控制節點 kubelet 硬化已實套）。
> 範圍聲明：只建測試 ns `wpiv-evict`（測畢已刪除）與本檔；未改 `hwyuan-infra`／`hwyuan-gitops`／STATUS-MATRIX；未寫入任何金鑰。
> 環境：5 節點 RKE2 Lab 叢集（v1.37.3+rke2r1，`KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml`）；4 worker（shared pool）＋1 control-plane（etcd）。

## 一、結論（DoD 逐項）

1.11a DoD 原文：「根磁碟大小與 kubelet eviction 門檻定案；LimitRange 預設 ephemeral-storage requests／limits；超過方案映像大小上限時部署精靈拒絕或導向專屬節點；寫爆 ephemeral storage 的 Pod 被驅逐而節點不進入 DiskPressure」。

| DoD 項目 | 狀態 | 證據 |
|---|---|---|
| 根磁碟大小定案 | ✅ 已定案（terraform）＋📝 1 節點不一致 | `rke2-node` module `root_volume_size_gb` 預設 30（gp3、encrypted；註解記「1.11 教訓：8GB 預設導致 DiskPressure」）；實測 capacity 30083776512B≈28.0GiB×4 節點，**`ip-172-31-6-23` 為 40483942400B≈37.7GiB（40GB 碟）**，与其他节点不一致（見未解決事項 4） |
| kubelet eviction 門檻定案 | ✅ 控制節點已定案實套；⚠️ worker 仍為 RKE2 預設 | 見 §二 |
| LimitRange 預設 ephemeral-storage requests／limits | ✅ 機制實測通過；⚠️ gitops 租戶模板未含 | 見 §三 |
| 部署精靈拒絕（映像大小上限） | ✅ 後端已做（WORKPKG-Z）；「導向專屬節點」路徑未做 | `WORKPKG-Z.md` §二；本包未重做 |
| 寫爆 Pod 被驅逐而節點不進入 DiskPressure | ✅ **實測通過**（兩條驅逐路徑） | 見 §四 |

## 二、根磁碟與 kubelet eviction 門檻現況（configz 實測）

來源：`kubectl get --raw /api/v1/nodes/<node>/proxy/configz`（kubeletconfig 段）。

| 項目 | control（ip-172-31-8-178） | worker（ip-172-31-30-184 等） |
|---|---|---|
| `evictionHard` | `nodefs.available<1Gi`、`imagefs.available<1Gi` | `nodefs.available<5%`、`imagefs.available<5%`（RKE2 預設） |
| `evictionMinimumReclaim` | `nodefs/imagefs.available<10%` | 同左（10%） |
| `evictionPressureTransitionPeriod` | `5m0s` | `5m0s` |
| `systemReserved` | `cpu=200m, memory=500Mi, ephemeral-storage=1Gi` | 無 |
| Allocatable ephemeral-storage | 27936292864B（capacity −2Gi，與 WORKPKG-CF 記錄精確吻合） | 28579587664B（capacity −5%，即 eviction 預設保留） |

**定案判讀**：
- 控制節點：WORKPKG-CF 已實套 `eviction-hard=nodefs.available<1Gi,imagefs.available<1Gi`（30GB 碟下 1Gi≈3.3%，比 RKE2 預設 5% 寬鬆；CF §未解決事項已記錄取捨）。**定案照 CF 參數**。
- Worker 節點：terraform `rke2-node` module 虽定义了 `kubelet_eviction_hard`／`kubelet_system_reserved` 變數並傳入 userdata template，但 **`worker-userdata.sh.tftpl` 沒有硬化區塊**（`enable_kubelet_hardening` 只在 `control-userdata.sh.tftpl` 生效）——與 configz 實測一致（worker 為預設 5%、無 system-reserved）。
- 30GB 根碟下 5%≈1.43Gi free 觸發 eviction；寫爆實測（§四）最大單 Pod 用量 500Mi，遠低於門檻，故節點未觸發 nodefs eviction。

## 三、LimitRange ephemeral-storage 預設（實測）

測試 ns `wpiv-evict` 建 LimitRange（`type: Container`）：

```yaml
defaultRequest: { cpu: 100m, memory: 128Mi, ephemeral-storage: 100Mi }
default:        { cpu: "1",  memory: 1Gi,   ephemeral-storage: 500Mi }
```

建不含任何 resources 宣告的 `pod-a-defaults`（busybox sleep），apiserver 自動注入：

```
requests: { cpu: 100m, memory: 128Mi, ephemeral-storage: 100Mi }
limits:   { cpu: "1",  memory: 1Gi,   ephemeral-storage: 500Mi }
```

✅ LimitRange 對 `ephemeral-storage` 的 default／defaultRequest 注入機制在 v1.37.3 正常運作。

**注意（准入）**：ns 名以 `t-` 開頭時，Kyverno VAP `tenant-images` 要求映像須為平台快取 ECR 前綴或 `tenants/<tenant>/` repo 且帶 `@sha256:` digest——本包測試因此使用非 `t-` 前綴 ns `wpiv-evict` 與 docker.io `busybox:1.36`。正式租戶 ns 的寫爆防护容器映像須走 ECR mirror。

**gap**：既有租戶 ns（`t-fb-test`、`t-hn-test` 的 `tenant-defaults` LimitRange）只有 cpu/memory，**無 ephemeral-storage**；gitops 的租戶 ns 模板需补（見未解決事項 2）。

## 四、寫爆驅逐實測（核心驗收）

兩個寫爆 Pod 均调度到 `ip-172-31-38-199`（30GB 碟，測試前 DiskPressure=False、free 充足），以 `dd if=/dev/zero bs=1M count=100` 每 2 秒寫 100MiB：

| Pod | 限制 | 寫入行為 | 結果 |
|---|---|---|---|
| `pod-b-writeburst` | 容器 `limits.ephemeral-storage: 500Mi`＋emptyDir `sizeLimit: 2Gi` | 循环写 100MiB×30 | **Evicted** @09:08:05Z，message：`Pod ephemeral local storage usage exceeds the total limit of containers 500Mi.` |
| `pod-c-emptydir` | 僅 emptyDir `sizeLimit: 300Mi`（容器無 limit，靠 LimitRange default 500Mi） | 循环写 100MiB×20 | **Evicted** @09:08:00Z，message：`Usage of EmptyDir volume "data" exceeds the limit "300Mi".` |

- 兩 Pod 09:07:07–08 啟動，約 **50–55 秒內被 kubelet 驅逐**（eviction manager housekeeping 週期內偵測到超限）。
- **全過程 5 節點 `DiskPressure` 皆為 False**（每 15 秒輪詢，含驱逐发生时刻）——「寫爆 Pod 被驅逐而節點不進入 DiskPressure」✅。
- 驅逐後 emptyDir 資料由 kubelet 回收，節點磁盘無殘留（ns 刪除後節點全 Ready）。
- 對照組 `pod-a-defaults`（無寫入）全程 Running，證明驱逐只针对超限 Pod。

**解讀**：Pod 級 `ephemeral-storage` limit（容器 writable layer＋emptyDir 合計）與 emptyDir `sizeLimit` 是两道独立的驱逐闸门；任一超限即驱逐该 Pod，无需节点达到 nodefs eviction 门槛。因此只要租户 Pod 都带 ephemeral-storage limit（LimitRange default 兜底），写爆会被限制在单 Pod 范围，节点DiskPressure 风险由 limit 总量控制。

## 五、清理

- ns `wpiv-evict`（含 LimitRange、3 Pod、2 Evicted 記錄）已刪除，確認 NotFound。
- 5 節點皆 Ready；未動其他 ns／資源。

## 六、未解決事項

1. **Worker 節點 kubelet 硬化未施加**：`worker-userdata.sh.tftpl` 缺 `enable_kubelet_hardening` 區塊，worker 仍跑 RKE2 預設（5%、無 system-reserved）。若要與控制節點定案一致（`eviction-hard=nodefs/imagefs.available<1Gi`＋`system-reserved ephemeral-storage=1Gi`），需在 worker template 补同款區塊並重建節點（terraform `kubelet_eviction_hard` 變數已就緒）。属 `hwyuan-infra`，本包範圍外。
2. **gitops 租戶 LimitRange 模板補 ephemeral-storage**：建議 `defaultRequest: 100Mi`／`default: 1Gi`【推定值，待與 1.11a 方案上限（plans.yaml `volume_max_size_gib` 同批）定案】。属 `hwyuan-gitops`。
3. **「導向專屬節點」路徑未做**：部署精靈目前對超限映像直接拒絕（422，WORKPKG-Z）；DoD 的「或導向專屬節點」 alternatives 未實作，需前端＋後端＋排程標籤联动（另案）。
4. **節點根磁碟大小不一致**：`ip-172-31-6-23`（70 分钟前加入）為 40GB 碟，其他節點 30GB。若為刻意（新批次），应记录；若非，terraform `root_volume_size_gb` 需对齐。
5. **節點級 DiskPressure 演練未做**：实际灌爆根碟（触发 nodefs.available<5%/1Gi 门槛）未在共享 Lab 叢集执行——风险高且 §四 已证明 Pod 级 limit 足以拦截写爆；若 DoD 要求节点级验证，建议在独立一次性节点上做（写 ~29GiB 至 emptyDir 无 limit Pod，观察 DiskPressure=True→恢复）。
6. **eviction 偵測延遲未量化基准**：本次观测 ~50s（housekeeping 默认 10s 週期＋写满速度）；如需 SLA 承诺（如「超限後 N 秒內驱逐」），应固定写入速率重测。

## 七、重現指令

```bash
export KUBECONFIG=/home/ubuntu/hwyuan/lab/kubeconfig.yaml
# 门槛现况
kubectl get --raw "/api/v1/nodes/<node>/proxy/configz" | jq .kubeletconfig.evictionHard
# 寫爆測試：建 ns wpiv-evict＋LimitRange（§三）＋兩寫爆 Pod（§四 manifest），
# 观察 kubectl -n wpiv-evict get pods 与 kubectl get nodes DiskPressure condition，
# 测毕 kubectl delete ns wpiv-evict
```
