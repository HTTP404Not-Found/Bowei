# archive/
不被 ApplicationSet（platform/*）掃描的封存元件。
- efs-csi：2026-12-18 自 platform/ 移入。目前租戶只用 gp3（EBS），無 EFS／RWX 使用者；要啟用時移回 platform/efs-csi 並確認 EFS 檔案系統與 mount target 仍在。
