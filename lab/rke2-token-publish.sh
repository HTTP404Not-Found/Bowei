#!/bin/bash
# ============================================================
# RKE2 token 發布腳本（WORKPKG-LJ，2026-12-16）
#
# 目的：在 control 節點上把目前有效的 RKE2 cluster token
#       （/var/lib/rancher/rke2/server/node-token）發布到 SSM
#       Parameter Store（SecureString），作為 worker join 的
#       工業化 token 來源（WORKPKG-LJ 決策：SSM 而非 cloud-init
#       直嵌 Secrets Manager，理由見 docs/WORKPKG-LJ.md §一）。
#
# 使用方式（在 control 節點上以 root 執行）：
#   bash rke2-token-publish.sh
#   # 或經 SSM Send-Command（base64 傳輸本腳本）
#
# 環境變數（皆可有可無）：
#   RKE2_TOKEN_SSM_PARAM   SSM 參數名（預設 /hwyuan/rke2-token）
#   RKE2_TOKEN_SSM_REGION  Region（預設：IMDS 自動偵測）
#   RKE2_NODE_TOKEN_PATH   來源檔（預設 /var/lib/rancher/rke2/server/node-token）
#
# 鐵律：
#   - 永不 print token 內容；只印來源、長度與 SSM 版本。
#   - 本腳本不含任何 token／金鑰明碼。
#   - 冪等：--overwrite，重複執行只更新版本。
# ============================================================
set -euo pipefail

PARAM="${RKE2_TOKEN_SSM_PARAM:-/hwyuan/rke2-token}"
REGION="${RKE2_TOKEN_SSM_REGION:-}"
SRC="${RKE2_NODE_TOKEN_PATH:-/var/lib/rancher/rke2/server/node-token}"

if [ ! -r "$SRC" ]; then
  echo "ERROR: 來源檔 $SRC 不存在或不可讀（請在 control 節點上執行）" >&2
  exit 1
fi

# --- 確保 boto3 可用 -------------------------------------------------------
if ! python3 -c 'import boto3' 2>/dev/null; then
  apt-get update -y >/dev/null 2>&1 || true
  apt-get install -y python3-boto3 >/dev/null 2>&1 \
    || pip3 install --break-system-packages -q boto3 >/dev/null 2>&1 \
    || { echo "ERROR: 無法取得 boto3" >&2; exit 2; }
fi

# --- 發布（token 只在 python 行程內，不落 shell 變數／日誌）----------------
PARAM="$PARAM" REGION="$REGION" SRC="$SRC" python3 - <<'PYEOF'
import os
import sys
import urllib.request


def imds_region(fallback: str = "us-west-2") -> str:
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
src = os.environ["SRC"]

with open(src) as fh:
    value = fh.read().strip()
if not value:
    print(f"ERROR: {src} 內容為空", file=sys.stderr)
    sys.exit(1)

try:
    import boto3

    client = boto3.client("ssm", region_name=region)
    tags = [
        {"Key": "project", "Value": "hwyuan"},
        {"Key": "managed-by", "Value": "rke2-token-publish.sh"},
    ]
    # 注意：SSM 限制 tags 與 Overwrite 不可同用 → 先試 overwrite（已存在），
    # ParameterNotFound 时才带 tags 新建。
    try:
        resp = client.put_parameter(
            Name=param, Type="SecureString", Value=value, Overwrite=True
        )
    except client.exceptions.ParameterNotFound:
        resp = client.put_parameter(
            Name=param, Type="SecureString", Value=value, Tags=tags
        )
except Exception as exc:  # noqa: BLE001
    print(f"ERROR: SSM 發布失敗（param={param} region={region}）: "
          f"{type(exc).__name__} {str(exc)[:160]}", file=sys.stderr)
    sys.exit(1)

# 只印 metadata，不印內容
print(f"TOKEN_PUBLISHED param={param} region={region} "
      f"version={resp['Version']} len={len(value)}")
PYEOF
