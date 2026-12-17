#!/usr/bin/env python3
"""WORKPKG-NY（任務 1.36a）：自簽 CA＋自架 registry 本機 smoke test。

重現 2026-12-16 的實測鏈路（不依赖 Lab 叢集，只需本機 docker＋crane＋openssl）：
1. openssl 產生自我簽名 CA 與 localhost 伺服器憑證；
2. 以 TLS 啟動 registry:2（127.0.0.1:<随机端口>）；
3. crane pull 公開小映像（alpine）→ OCI layout → crane push 到 TLS registry
   （SSL_CERT_FILE=*** CA，验证自簽 CA 前綴機制）；
4. 用 image_importer.CraneExecutor（真实 subprocess runner）從 registry pull 回来：
   - 带 SSL_CERT_FILE → 必须成功；
   - 不带 → 必须失败（x509: certificate signed by unknown authority）；
5. 清理容器与暂存目录。

用法：python3 scripts/selfsigned_registry_smoke.py
缺 docker／crane／openssl 或无网时以 exit 2 skip（不判失败）。
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import tempfile

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, REPO_ROOT)

from image_importer import CraneExecutor, parse_command  # noqa: E402


def _which(cmd: str) -> str | None:
    return shutil.which(cmd)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _run(argv: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(argv, capture_output=True, text=True, **kw)


def main() -> int:
    for tool in ("docker", "openssl"):
        if not _which(tool):
            print(f"SKIP: 缺 {tool}")
            return 2
    crane = _which("crane") or "/tmp/crane-arm64-bin"
    if not os.path.exists(crane):
        print("SKIP: 缺 crane（go-containerregistry）")
        return 2

    work = tempfile.mkdtemp(prefix="ny-136a-smoke-")
    certs = os.path.join(work, "certs")
    os.makedirs(certs)
    container = "ny-136a-smoke-registry"
    port = _free_port()
    rc = 0
    try:
        # 1) 自我簽名 CA＋伺服器憑證（SAN: localhost/127.0.0.1）
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
             "-keyout", f"{certs}/ca-key.pem", "-out", f"{certs}/ca.pem",
             "-days", "2", "-subj", "/CN=NY-Smoke-CA"],
            check=True, capture_output=True)
        subprocess.run(
            ["openssl", "req", "-newkey", "rsa:2048", "-nodes",
             "-keyout", f"{certs}/server-key.pem", "-out", f"{certs}/server.csr",
             "-subj", "/CN=localhost"],
            check=True, capture_output=True)
        ext = os.path.join(work, "ext.cnf")
        with open(ext, "w") as fh:
            fh.write("subjectAltName=DNS:localhost,IP:127.0.0.1\n")
        subprocess.run(
            ["openssl", "x509", "-req", "-in", f"{certs}/server.csr",
             "-CA", f"{certs}/ca.pem", "-CAkey", f"{certs}/ca-key.pem",
             "-CAcreateserial", "-out", f"{certs}/server.pem", "-days", "2",
             "-extfile", ext],
            check=True, capture_output=True)
        ca = f"{certs}/ca.pem"

        # 2) TLS registry
        _run(["docker", "rm", "-f", container])
        r = _run(["docker", "run", "-d", "--name", container,
                  "-p", f"127.0.0.1:{port}:5000",
                  "-v", f"{certs}:/certs:ro",
                  "-e", "REGISTRY_HTTP_ADDR=0.0.0.0:5000",
                  "-e", "REGISTRY_HTTP_TLS_CERTIFICATE=/certs/server.pem",
                  "-e", "REGISTRY_HTTP_TLS_KEY=/certs/server-key.pem",
                  "registry:2"])
        if r.returncode != 0:
            print(f"SKIP: registry 容器啟動失敗（可能缺 registry:2 映像且無網）：{r.stderr[:200]}")
            return 2
        import time
        time.sleep(3)

        # 3) 公開映像 → OCI layout → push 到 TLS registry（带 CA）
        layout = os.path.join(work, "layout")
        r = _run([crane, "pull", "--format=oci", "--platform", "linux/arm64",
                  "docker.io/library/alpine:3.20", layout], timeout=300)
        if r.returncode != 0:
            print(f"SKIP: 无法从 Docker Hub 拉取基准映像（无网？）：{r.stderr[:200]}")
            return 2
        env = {**os.environ, "SSL_CERT_FILE": ca}
        r = _run([crane, "push", layout, f"127.0.0.1:{port}/smoke/alpine:ny"],
                 env=env, timeout=300)
        if r.returncode != 0:
            print(f"FAIL: push 到自簽 TLS registry 失败：{r.stderr[:300]}")
            return 1
        digest = r.stdout.strip().split("digest: ")[-1].split(" ")[0] if "digest:" in r.stdout else ""
        ref = f"127.0.0.1:{port}/smoke/alpine"
        if digest:
            ref = f"{ref}@{digest}"
        else:
            ref = f"{ref}:ny"

        # 4) CraneExecutor 真实回 pull：带 CA 成功、不带 CA 必须 x509 失败
        bin_dir = os.path.join(work, "bin")
        os.makedirs(bin_dir)
        os.symlink(crane, os.path.join(bin_dir, "crane"))
        ex = CraneExecutor(base_env={"PATH": f"{bin_dir}:{os.environ['PATH']}"}, timeout=300)
        target_ok = os.path.join(work, "target-ok.tar")
        target_noCA = os.path.join(work, "target-noca.tar")
        cmd_ok = f"SSL_CERT_FILE={shlex_quote(ca)} crane pull --platform linux/arm64 {ref} {target_ok}"
        env_over, argv = parse_command(cmd_ok)
        assert env_over.get("SSL_CERT_FILE") == ca, "SSL_CERT_FILE 前缀解析失败"
        r_ok = ex.run(cmd_ok)
        print(f"WITH CA → ok={r_ok.ok} rc={r_ok.returncode}")
        if not r_ok.ok or not os.path.exists(target_ok):
            print(f"FAIL: 带 CA pull 失败：{r_ok.stderr[:300]}")
            return 1
        r_no = ex.run(f"crane pull --platform linux/arm64 {ref} {target_noCA}")
        print(f"NO CA  → ok={r_no.ok} x509={('x509' in r_no.stderr)}")
        if r_no.ok or "x509" not in r_no.stderr:
            print("FAIL: 不带 CA 应当因 x509 失败")
            return 1

        print("PASS: 自簽 CA＋自架 registry 全鏈路（push→SSL_CERT_FILE pull→無 CA 拒绝）")
        return 0
    finally:
        _run(["docker", "rm", "-f", container])
        shutil.rmtree(work, ignore_errors=True)


def shlex_quote(s: str) -> str:
    import shlex
    return shlex.quote(s)


if __name__ == "__main__":
    sys.exit(main())