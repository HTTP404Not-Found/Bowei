#!/bin/bash
# ============================================================
# RKE2 token SSM 取用腳本（WORKPKG-LJ，2026-12-16）
#
# 目的：把 RKE2 cluster token 的來源工業化為 SSM Parameter Store
#       （SecureString，預設路徑 /hwyuan/rke2-token），節點開機或
#       維運時以本腳本拉取並寫入本地 token 檔，供userdata／
#       load_rke2_token() consume。
#
# 使用方式（在節點上以 root 執行）：
#   bash rke2-token-ssm.sh
#   # 或經 SSM Send-Command（先 base64 傳輸本腳本，避免引號問題）
#
# 環境變數（皆可有可無）：
#   RKE2_TOKEN_SSM_PARAM   SSM 參數名（預設 /hwyuan/rke2-token）
#   RKE2_TOKEN_SSM_REGION  Region（預設：IMDS 自動偵測，fallback us-west-2）
#   RKE2_TOKEN_FILE        寫入目標（預設 /etc/hwyuan/rke2-token，0600）
#
# 鐵律：
#   - 永不 print token 內容；只印狀態與長度。
#   - 本腳本不含任何 token／金鑰明碼。
#   - 依賴 python3＋boto3（節點若無會尝试 apt/pip 安裝；失敗則 exit 2）。
# ============================================================
set -euo pipefail

PARAM="${RKE2_TOKEN_SSM_PARAM:-/hwyuan/rke2-token}"
FILE="${RKE2_TOKEN_FILE:-/etc/hwyuan/rke2-token}"
REGION="${RKE2_TOKEN_SSM_REGION:-}"

# --- 確保 boto3 可用（Ubuntu 24.04：apt 優先，pip fallback）---------------
if ! python3 -c 'import boto3' 2>/dev/null; then
  apt-get update -y >/dev/null 2>&1 || true
  apt-get install -y python3-boto3 >/dev/null 2>&1 \
    || pip3 install --break-system-packages -q boto3 >/dev/null 2>&1 \
    || { echo "ERROR: 無法取得 boto3（apt python3-boto3 與 pip 均失敗）" >&2; exit 2; }
fi

# --- 拉取並寫入（python3 heredoc；token 只在行程內，不落 shell 變數）------
PARAM="$PARAM" FILE="$FILE" REGION="$REGION" python3 - <<'PYEOF'
import os
import sys
import urllib.request


def imds_region(fallback: str = "us-west-2") -> str:
    """IMDSv2 偵測 region；失敗回 fallback。"""
    try:
        req = urllib.request.Request(
            "http://169.254.169.254/latest/api/token",
            method="PUT",
            headers={"X-aws-ec2-metadata-token-ttl-seconds": "300"},
        )
        tok = urllib.request.urlopen(req, timeout=5).read().decode()
        req2 = urllib.request.Request(
            "http://169.254.169.254/latest/meta-data/placement/region",
            headers={"X-aws-ec2-metadata-token": tok},
        )
        return urllib.request.urlopen(req2, timeout=5).read().decode().strip()
    except Exception:
        return fallback


region = os.environ.get("REGION") or imds_region()
param = os.environ["PARAM"]
path = os.environ["FILE"]

try:
    import boto3

    value = boto3.client("ssm", region_name=region).get_parameter(
        Name=param, WithDecryption=True
    )["Parameter"]["Value"].strip()
except Exception as exc:  # noqa: BLE001
    # 只印例外型別與截斷訊息，不印參數值
    print(f"ERROR: SSM 取用失敗（param={param} region={region}）: "
          f"{type(exc).__name__} {str(exc)[:160]}", file=sys.stderr)
    sys.exit(1)

if not value:
    print(f"ERROR: SSM 參數 {param} 內容為空", file=sys.stderr)
    sys.exit(1)

parent = os.path.dirname(path)
if parent:
    os.makedirs(parent, exist_ok=True)
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as fh:
    fh.write(value)
os.chmod(path, 0o600)
# 只印路徑與長度，不印內容
print(f"TOKEN_WRITTEN path={path} len={len(value)}")
PYEOF
