# OB-LAB-VERIFY — WORKPKG-OB 離線驗證證據（無叢集）

- 日期：2026-12-16（WORKPKG-OB）
- 前提：Lab 已於 19:26 中斷（`voc-cancel-cred` explicit deny；kube API `16.147.49.51:6443` 不可達）。本包**零叢集操作**，全部驗證為本機靜態／模擬。
- 對應報告：`docs/WORKPKG-OB.md`（逐項裁決）。

## V1 Shell 語法
- `bash -n lab/control-userdata.sh` → exit 0（CTRL_SYNTAX_OK）
- `bash -n lab/worker-userdata.sh` → exit 0（WORKER_SYNTAX_OK）

## V2 YAML 解析（lab/k8s 頂層 7 檔，PyYAML safe_load_all）
| 檔案 | kinds |
|---|---|
| 00-namespace.yaml | Namespace |
| 10-nginx.yaml | Deployment, Service |
| 20-whoami.yaml | Deployment, Service |
| 30-redis.yaml（本包新增） | Deployment |
| 40-postgres.yaml（本包新增） | PersistentVolumeClaim, Deployment |
| 50-whoami-hpa.yaml（本包新增） | HorizontalPodAutoscaler |
| hpa-test.yaml | HorizontalPodAutoscaler, Deployment |

全部通過，無例外。`iy/` 子目錄 3 檔本包未動、不在本次解析範圍。

## V3 config.yaml 生成模擬（抽出 config 區塊＋stub IMDS，路徑重定向至 scratch）
方法：`sed` 抽出兩支 userdata 腳本的 config 生成區塊，`/etc/rancher/rke2` 改寫至暫存目錄，以 stub curl 模擬 IMDS 回應；產出再以 PyYAML 解析＋斷言。

- **SIM1**（IMDS 正常：public=1.2.3.4、private=10.0.0.1）→ control 區塊 exit 0；
  keys=`[kubelet-arg, node-label, tls-san, token, write-kubeconfig-mode]`；
  `tls-san=[1.2.3.4]`；`kubelet-arg` 4 條（system-reserved 含 ephemeral-storage=1Gi／kube-reserved／eviction-hard=nodefs.available<1Gi,imagefs.available<1Gi／pod-max-pids=4096，即 FINAL-DECISION §7＋CF 修正參數）；`node-label=[node-role.hwyuan.uk/control-plane=true]`；token 传递 ✓ → SIM1_ASSERTS_PASS
- **SIM2**（IMDS 全不可用）→ exit 0；`tls-san=[]`（空清單，**不寫入過期 IP**）；其余 keys 保留 ✓ → SIM2_ASSERTS_PASS
- **SIM3**（worker 區塊）→ exit 0；`server=https://172.31.8.178:9345`＋`node-label=[hwyuan.uk/pool=shared]` ✓ → SIM3_ASSERTS_PASS

限制：靜態抽取模擬，**非實際開機**；Lab 恢復後需以新節點實測 userdata。

## V4 grep 契約斷言
- token 明碼 `hwyuan-lab-token-2026`：lab/ 內 **0 檔**；全 repo（排除 .git）**0 檔**（DEPLOY_STATE.md 舊值已 redact，權威來源指向 SSM `/hwyuan/rke2-token`）
- `PUBIP=44*` 硬編碼 fallback：control-userdata.sh **0 處**（舊值 44.247.27.229 僅存於註解作歷史說明）
- control-userdata.sh 含 `kubelet-arg:`／`pod-max-pids`／`nodefs.available`／`node-label:`（L141）✓
- worker-userdata.sh 含 `node-label:`（L120）＋`hwyuan.uk/pool=shared` ✓
- 20-whoami.yaml 含 `resources:`／`requests:`／`limits:` ✓

## V5 kubectl client dry-run — 不可執行（預期）
`kubectl apply --dry-run=client` 仍需 API discovery；`16.147.49.51:6443` 自 19:26 不可達 → timeout exit 124。以 V2 解析＋V3 模擬替代。

## V6 範圍檢查
- `find lab -type f -mmin -60` = 恰為本包 7 檔：DEPLOY_STATE.md、control-userdata.sh、worker-userdata.sh、k8s/20-whoami.yaml、k8s/30-redis.yaml、k8s/40-postgres.yaml、k8s/50-whoami-hpa.yaml
- STATUS-MATRIX.md：mtime `2026-12-16 20:45:55`（整合者 v11 更新，早於本包編輯視窗；`-mmin -15` 檢查 = 0）→ **本包未改** ✓
- lab/** 之外無任何檔案改動（任務要求產物 `docs/WORKPKG-OB.md` 與本檔除外）

## 已知限制（誠實聲明）
1. 模擬≠實際開機：userdata 變更（kubelet-arg、node-label、tls-san 退回邏輯）需 Lab 恢復後以新／重建節點實測。
2. 三個新 k8s manifest 為 MX 實測固化（`lab/MX-LAB-VERIFY.md` §3），集群恢復後需重新 apply 驗證；`50-whoami-hpa.yaml` 與 `hpa-test.yaml` 的 `whoami-hpa-test` **互斥**（兩 HPA 指向同一 Deployment 會互相競價；檔頭已註明，套用全套時以 50-whoami-hpa.yaml 為準）。
3. postgres 密碼為 lab 假值（MX-LAB-VERIFY §6 明載非真實憑證）；正式環境必须改用 Secret。
4. worker `server:` IP 硬編碼（172.31.8.178）屬 BL-010/BL-056 範疇，本包未動（腳本內已加註）。
