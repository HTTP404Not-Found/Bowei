# hwyuan-portal backend (FastAPI) — arm64/arm7 相容（python:3.12-slim 為多架構映像）
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# 先複製 requirements 以善用 layer cache
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./
# 工作包 HD：runtime 設定檔（data/abuse.yaml 等）；缺檔會使 POST /v1/apps 回 500
COPY data ./data

# 工作包 RG1：kubectl binary —— ``K8S_LOG_BACKEND=kubectl``（真 pod 日誌）與
# ``PORTAL_CLUSTER_BACKEND=kubectl``（rebalance cordon／drain）倚賴本 binary；
# ``K8S_EXEC_BACKEND=kubernetes`` 走 python kubernetes 套件、不倚賴。
# 版本對齊 lab 集群 apiserver minor（RKE2 v1.37，見 docs/WORKPKG-RG1.md）。
ARG KUBECTL_VERSION=v1.37.3
RUN set -eux; \
    arch="$(dpkg --print-architecture)"; \
    case "$arch" in amd64|arm64|arm) k8s_arch="$arch" ;; *) echo "unsupported arch: $arch" >&2; exit 1 ;; esac; \
    python -c "import urllib.request; urllib.request.urlretrieve('https://dl.k8s.io/release/' + '${KUBECTL_VERSION}' + '/bin/linux/' + '${k8s_arch}' + '/kubectl', '/usr/local/bin/kubectl')"; \
    chmod +x /usr/local/bin/kubectl; \
    kubectl version --client

# 非 root 執行
RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]