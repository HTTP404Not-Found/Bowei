# image-inspector Kata Job 映像（WORKPKG-JA，任務 1.36 実跑）
# 元件原始碼（inspector.py）自 hwyuan-operators/image-inspector/ 唯讀拷入，未修改。
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# crane v0.20.7（linux/amd64 靜態二進位，供 tag→digest／manifest／config 抓取）
COPY crane /usr/local/bin/crane
RUN chmod +x /usr/local/bin/crane

COPY inspector.py /opt/inspector/inspector.py
COPY inspector_cli.py /usr/local/bin/inspector
RUN chmod +x /usr/local/bin/inspector

ENV PYTHONDONTWRITEBYTECODE=1
USER 65534
ENTRYPOINT ["inspector"]
