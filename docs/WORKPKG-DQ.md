# WORKPKG-DQ — Lab 新 session：kubeconfig＋tls-san 更新、rke2-server 重啟、4 節點 Ready 驗証

> 〔BL-057 註記（WORKPKG-HH，2026-12-16）〕本檔為封存快照；引用節點位址以 `aws ec2 describe-instances` 為準，權威值（含新節點 `hwyuan-worker-kvm`）見 `docs/WORKPKG-GG.md` §2.1。

日期：2026-12-16（臺北時間）
執行者：子代理（工作包 DQ）
詳細記錄：`lab/RECOVERY2.md`

## 結論

**驗收达成**：`kubectl get nodes` 4 節點全 Ready；kubeconfig 與 control tls-san 均指向新公網 IP 16.147.49.51；rke2-server `active`；4 新公網 IP × 4 NodePort（30080/30081/30082/30090）共 16 組合全 HTTP 200。

## 做什麼

1. **kubeconfig 更新**：`sed` 將 `/home/ubuntu/hwyuan/lab/kubeconfig.yaml` 的 `server:` 由 `https://44.251.163.29:6443` 改為 `https://16.147.49.51:6443`。
2. **tls-san 檢查（SSM）**：SSM RunCommand 讀 control（i-089739bd5c907ece9）`/etc/rancher/rke2/config.yaml` → **tls-san 已含新 IP 16.147.49.51**，且 rke2-server 已於 15:20:51 CST 重啟中（平行工作包已完成此步驟；本包不重複 append 以免產生 duplicated entry，改為驗証最終狀態）。
3. **rke2-server 狀態**：SSM 確認 `systemctl is-active` = `active`。
4. **節點驗証**：`kubectl get nodes`（timeout 20s）→ 4 節點全 Ready（v1.37.3+rke2r1），kubectl 無 x509 SAN 錯誤。
5. **NodePort 驗証**：4 新公網 IP（16.147.49.51 / 54.184.57.55 / 34.212.27.127 / 44.243.159.68）× 4 連接埠 curl → 全 200。
6. **報告**：寫 `lab/RECOVERY2.md`＋本檔。

## 證據摘要

- STS：帳號 175827184138、`assumed-role/voclabs`（新憑証有效）。
- EC2：4 台 `running`，公網 IP 與任務簡報一致；Private IP 未變（worker→control 的 9345 設定無需更動）。
- SSM command `2d8fe3a3-5994-4aed-b547-32242bc0ddca`：config.yaml tls-san 含 16.147.49.51、rke2-server active。
- kubectl：ip-172-31-0-41 / -30-184 / -38-199 / -8-178 全 Ready。
- NodePort：16/16 = 200。SG 无需修改（NodePort 連接埠已 0.0.0.0/0）。

## 未解決事項／觀察

- 首次 NodePort 掃描 30082/30090 回 000（瞬時：pod 重啟中、endpoint 未填充；其他子代理正在 redeploy hwyuan-portal）。數分鐘後重測全 200，不影響驗收。
- hwyuan-portal 有新 ReplicaSet `frontend-666c7f8c7-2rqb9` 处于 ImagePullBackOff（ECR pull secret 12h 過期的已知問題）——属其他子代理工作範圍，本包未動。
- control 節點 EXTERNAL-IP annotation 殘留舊 IP 44.247.27.229（cloud-provider 中繼資料，不影響連線；同 WORKPKG-AB 記錄）。
- 未刪除或搬移任何檔案；同一步驟失敗未達 3 次。
