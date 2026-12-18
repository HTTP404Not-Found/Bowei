# WORKPKG-QA6 probe（唯讀定位，2026-12-18）

## 結論
- Gateway Timeout 根因：git app 用的是 **GitLab CE** 映像（1.3GB），memory limit 僅 1Gi → pod **OOMKilled 反覆 crash**（restartCount=4，lastState=OOMKilled exit 1）。啟動中/崩溃時不 ready，ingress 即回 Gateway Timeout。路由層（svc/ingressroute/endpoints）皆正常。
- QD1 **已完成並 commit**（非半途而廢）：gitops log `f027fec`（backend 預設 250m→100m）＋`6d5b0fe`（digest 補正）；working tree 乾淨。唯 `docs/WORKPKG-QD1.md` 不存在（文件未寫）。

## 證據
- Pod `c8818350d02170d02680--git-58d9647c58-74vhb`：Running、RESTARTS 4（最近 5m 前）、node ip-172-31-10-44；requests cpu 100m/mem 512Mi，limits cpu 1/mem 1Gi。
- Events：36m 前 FailedScheduling（3 節點 Insufficient cpu）→已排上；`BackOff restarting failed container`（22m）；`SandboxChanged`（12m）；Kyverno PolicyViolation（mutate-cel 未 apply、validate 報 nodeName）存在但未阻擋排程。
- svc `--git` ClusterIP 10.43.10.54（22/80/443）、ingressroute `--git` 65m、endpoints 10.42.5.151:80/443/22 皆在。
- DB（backend pod sqlite）apps `name='git'`：status RUNNING（過時）、image=gitlab-ce、subdomain `git-c8818350d02170d02680.apps.hwyuan.uk`、run_options `cpu_request_millicores:100`、plan shared-mini、memory_mb 512、created 09:39、updated 10:10、未刪除。
- QD1 痕跡：DeployWizard.tsx L611-614 有 QD1 註解、`cpu_request_millicores: Math.max(50, cpuVcpu*200)`（0.5 vCPU→100m）；compose_convert.py L336-339 預設 `cpu_millicores:100`；deploy requests.cpu 分佈：100m×8（512Mi×4、256Mi×4）、250m×2（舊有）。
- gitops：`6d5b0fe`/`f027fec` 為 QD1 commit；status --short 無輸出。

## 未解決
- GitLab CE 在 1Gi limit 下必然 OOM；修法（調高 memory／換 gitea／改 plan）屬修改範圍，未做。
- Kyverno mutate-cel PolicyViolation 是否影響其它租戶【不確定】。
- 同 namespace 多 pod 於 ~13m 前集體重啟（app/my-stack-web/redis/ubuntu3/4），原因未查。
