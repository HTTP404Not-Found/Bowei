# image-importer Kata Job 映像（WORKPKG-JA，任務 1.36a 実跑）
# 元件原始碼（image_importer/ 套件）自 hwyuan-operators/image-importer/ 唯讀拷入，未修改。
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# crane v0.20.7（linux/amd64 靜態二進位，ImportPlanner 命令の実行に必要）
COPY crane /usr/local/bin/crane
RUN chmod +x /usr/local/bin/crane

COPY image_importer /opt/importer/image_importer
COPY importer_run.py /opt/importer/importer_run.py
RUN chmod +x /opt/importer/importer_run.py

ENV PYTHONDONTWRITEBYTECODE=1
USER 65534
CMD ["python3", "/opt/importer/importer_run.py"]
