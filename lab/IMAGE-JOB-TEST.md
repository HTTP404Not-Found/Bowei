# IMAGE-JOB-TEST：image-inspector / image-importer Job 流程実跑記錄（WORKPKG-DE）

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本文件引用之節點位址以 `aws ec2 describe-instances` 為準；`kubectl get nodes` 顯示之 EXTERNAL-IP 可能殘留舊值，Lab 重建後公網 IP 也會變動。2026-12-16 權威值為 5 台（含新節點 `hwyuan-worker-kvm`：i-0eacd984ee9376403、172.31.6.23／184.35.219.188），詳見 `docs/WORKPKG-GG.md` §2.1。

- 日期：2026-12-16（実跑時間 15:12–15:13 CST）
- 目的：1.36／1.36a 的 Kata Job 因 t3.large 無 KVM 阻塞（`lab/KATA-TEST.md`），且 Learner Lab 已撤銷（集群 API 不可達、ECR explicit deny，見 `STATUS-MATRIX.md`）→ 改以**普通容器（無 runtimeClassName）**在本地把 Job 流程端到端実跑一次。
- 結果摘要：**28/28 檢查項全數通過**；Kata Job YAML 設計完成（含普通 pod 變體），待 KVM／集群恢復提交。
- 詳見 `docs/WORKPKG-DE.md`。

## 1. 環境

| 項 | 值 |
|---|---|
| 宿主 | Linux aarch64、docker 29.1.3（overlayfs） |
| 容器 | `python:3.14-slim`（Docker Hub 官方映像） |
| registry 工具 | gcrane v0.20.7（宿主 aarch64 二進位掛入容器，符號連結為 `crane`） |
| 元件碼 | `/home/ubuntu/hwyuan/hwyuan-operators/image-inspector/`、`image-importer/`（唯讀掛入 `/code`） |
| 測試映像 | `docker.io/library/redis:7-alpine`（公開、anonymously 可讀；無任何凭據） |
| 集群 | ⛔ 不可用：`kubectl` → `dial tcp 44.251.163.29:6443: i/o timeout`；`voc-cancel-cred` explicit deny（EC2／ECR 403） |

## 2. 実行方式

```bash
mkdir -p /tmp/img-de-test/out
docker run --rm \
  -v ~/hwyuan/hwyuan-operators:/code:ro \
  -v /tmp/img-de-test/job_flow.py:/work/job_flow.py:ro \
  -v /tmp/img-de-test/out:/work \
  -v ~/go/bin/gcrane:/usr/local/bin/gcrane:ro \
  python:3.14-slim bash -c \
  'ln -sf /usr/local/bin/gcrane /usr/local/bin/crane && python3 /work/job_flow.py'
```

`job_flow.py`（暫存於 `/tmp/img-de-test/`）在容器內模擬 batch/v1 Job 的單次執行（`docker run --rm` ≡ restartPolicy: Never），流程：

1. **inspector**：`gcrane digest`（tag→digest）→ `gcrane manifest`／`config` → `inspector.inspect()` → 結構化 JSON（stdout，等價 Job 收集點）。
2. **SSRF 守衛**：公開 host 通過＋私網／非 http(s) 拒絕。
3. **importer**：`ImportPlanner.plan()` → `CraneExecutor.run()` 実跑 `crane pull --platform linux/amd64 …@sha256:… mirror-public/<digest>` → tarball 驗證 → 同 digest 第二次 plan 去重。
4. **租戶路徑**：`tenants/demo01/mirror/<digest>` 同流程。
5. **YAML 產生**：`kata_job.build_inspection_bundle()`（ns=`img-de-test`）＋普通 pod 變體（移除 runtimeClassName 行）。

注意：`gcrane pull` 不會自建目標父目錄，腳本以 `os.makedirs` 先建 `mirror-public/`、`tenants/demo01/mirror/`（模擬儲存盤初始化；生產上由 orchestration 層負責）。

## 3. 完整実跑輸出（28 項檢查）

```
=== 1. inspector：tag → digest → manifest/config → inspect() ===
[PASS] tag→digest 解析 — sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe
[PASS] 平台 digest 解析 — linux/amd64 → sha256:e4ee3e03ce8f75471f40937a7c6b2b0e500390b6812fcdf5cb32c01295ded446
[PASS] os=linux
[PASS] architecture=amd64
[PASS] platforms 多条 (>1) — 16 條
[PASS] ExposedPorts 含 6379 — {'6379/tcp': {}}
[PASS] compressed_size>0（layers 總和） — 16414673
[PASS] Entrypoint/Cmd 讀出
[PASS] schemaVersion=2 — 2
=== 2. SSRF 守衛 ===
[PASS] 公開 host 通過 — registry-1.docker.io（真實 DNS 解析）
[PASS] 拒絕私網 169.254.169.254
[PASS] 拒絕私網 127.0.0.1
[PASS] 拒絕私網 10.0.0.5
[PASS] 拒絕私網 192.168.1.1
[PASS] 拒絕私網 172.16.0.9
[PASS] 拒絕非 http(s) 協定
=== 3. importer：plan → CraneExecutor 實跑（mirror-public） ===
[PASS] plan 產生命令 — crane pull --platform linux/amd64 docker.io/library/redis@sha256:e4ee3e03ce8f75471f40937a7c6b2b0e500390b6812fcdf5cb32c01295ded446 mirror-public/sha256:e4ee3e03ce8f75471f40937a7c6b2b0e500390b6812fcdf5cb32c01295ded446
[PASS] crane pull exit 0 — rc=0 stderr=
[PASS] tarball 檔存在 — /work/mirror-public/sha256:e4ee3e03ce8f75471f40937a7c6b2b0e500390b6812fcdf5cb32c01295ded446
[PASS] tarball 可解析且含 manifest/blobs — 9 entries, 16,429,056 bytes
[PASS] 同 digest 去重（第二次 plan=None） — None
=== 4. importer：租戶路徑 tenants/<tenant>/mirror/ ===
[PASS] 租戶命令含 tenants 路徑 — crane pull --platform linux/amd64 docker.io/library/redis@sha256:e4ee… tenants/demo01/mirror/sha256:e4ee…
[PASS] 租戶路徑 pull exit 0 — rc=0 stderr=
[PASS] 租戶 tarball 存在 — 16,429,056 bytes
=== 5. Kata Job YAML 產生 + 普通 pod 變體 ===
[PASS] bundle 產生（Job+NetworkPolicy）
[PASS] Job 含 runtimeClassName: kata
[PASS] 普通變體無 runtimeClassName
[PASS] 普通變體仍可解析為 YAML — 已存 plain-inspection-bundle.yaml
=== 結果：全部通過 ===
```

inspect 結果 JSON 摘要（`out/inspect-result.json`，4,510 bytes）：

```json
{
  "digest": "sha256:e4ee3e03ce8f75471f40937a7c6b2b0e500390b6812fcdf5cb32c01295ded446",
  "schema_version": 2, "os": "linux", "architecture": "amd64",
  "platforms": 16,
  "exposed_ports": {"6379/tcp": {}}, "volumes": {"/data": {}},
  "env": ["PATH=…", "REDIS_VERSION=7.4.12"],
  "entrypoint": ["docker-entrypoint.sh"], "cmd": ["redis-server"],
  "working_dir": "/data", "compressed_size": 16414673
}
```

## 4. 單元測試回歸（宿主，同一日）

```bash
cd ~/hwyuan/hwyuan-operators/image-inspector && python3 -m pytest test_inspector.py test_kata_job.py -q   # 57 passed
cd ~/hwyuan/hwyuan-operators/image-importer && python3 -m pytest tests/ -q                                # 39 passed
```

## 5. 産物清單（`/tmp/img-de-test/out/`，暫存）

| 檔案 | 説明 |
|---|---|
| `inspect-result.json` | inspector 結構化輸出（4,510 bytes） |
| `kata-inspection-bundle.yaml` | Job（runtimeClassName: kata）＋Egress NetworkPolicy，ns=img-de-test |
| `plain-inspection-bundle.yaml` | 普通 pod 變體（diff 僅移除 `runtimeClassName: "kata"` 一行） |
| `mirror-public/sha256:e4ee…d446` | crane pull tarball，16,429,056 bytes |
| `tenants/demo01/mirror/sha256:e4ee…d446` | 租戶路徑 tarball，16,429,056 bytes |

YAML 驗證：PyYAML `safe_load_all` 两檔各解析出 `Job/inspect-e4ee3e03ce8f`＋`NetworkPolicy/inspect-e4ee3e03ce8f-egress`。
`kubectl apply --dry-run=client` 無法使用（即使 `--validate=false` 仍需連線 server 取現有資源狀態；API 不可達）→【不確定】cluster 恢復後是否需補做 server-side dry-run。

## 6. 重跑／解鎖後重驗方式

```bash
# 本機重跑（需 docker＋網路＋~/go/bin/gcrane）：见 §2 指令；腳本在 /tmp/img-de-test/job_flow.py
# 注意 /tmp 重开机可能清空；重跑前確認腳本與 out/ 存在，或依 §2 說明重建。

# 集群/KVM 解鎖後（Kata 路径）：
export KUBECONFIG=<新集群 kubeconfig>
kubectl create ns img-de-test
kubectl apply -f /tmp/img-de-test/out/kata-inspection-bundle.yaml   # 或重建 YAML（kata_job.build_inspection_bundle）
kubectl -n img-de-test wait --for=condition=complete job/inspect-e4ee3e03ce8f --timeout=300s
kubectl -n img-de-test logs job/inspect-e4ee3e03ce8f                # 收集 inspect JSON
# 普通 pod 路徑（無 KVM 過渡方案）：apply plain-inspection-bundle.yaml（需先把 inspector_image 換成實際可拉取位址）
```

前置依賴：inspector 映像需含 `inspector inspect --image <ref>@<digest> --format json` CLI 入口（目前元件無 CLI wrapper，kata_job.py 已声明此依賴）；ECR 恢復後 build/push 並替換 YAML 內佔位字串 `docker.io/hwyuan/image-inspector:1`。

## 7. 清理聲明

- 本輪**未刪除、未搬移任何檔案**；元件碼唯讀掛入，未修改。
- 容器為 `--rm` 單次執行，無殘留容器；集群未做任何操作（不可達）。
- `/tmp/img-de-test/` 為暫存産物（含 ~32MB tarball），24h 內可重跑再生；未写入 repo。