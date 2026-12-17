"""即時煙霧測試：以 offline fake 依赖啟動真實 uvicorn，供手動／CI 验证 HTTP 层。

用法::

    python3 scripts/live_smoke.py            # 前景启动，Ctrl-C 停止
    python3 scripts/live_smoke.py --check    # 自检模式：启动→打全部端点→输出结果后自动退出

依赖注入使用 ``FakeKubeClient``／``FakeTenantResolver``（不连网、不连叢集）。
S3 未配置时 download 端点依设计回 501（不假装成功）。
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path

# 让脚本无论从哪执行都能 import 套件（未 pip install 时）
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uvicorn

from tenant_backup_api.app import create_app
from tenant_backup_api.auth import FakeTenantResolver
from tenant_backup_api.service import BackupService, FakeKubeClient


def build_app():
    client = FakeKubeClient()
    service = BackupService(client=client)
    resolver = FakeTenantResolver(namespaces={"t-demo": "t-demo"})
    return create_app(service, resolver), client  # s3_bucket 空 → download 501


def run_server(host: str = "127.0.0.1", port: int = 8391):
    app, client = build_app()
    config = uvicorn.Config(app, host=host, port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    return server, thread, client


def self_check(port: int = 8391) -> int:
    import httpx

    server, thread, client = run_server(port=port)
    base = f"http://127.0.0.1:{port}"
    ok = True
    try:
        for _ in range(50):
            if server.started:
                break
            time.sleep(0.1)
        if not server.started:
            print("FAIL: server 未啟動")
            return 1

        tid = "t-demo"
        headers = {"Authorization": f"Bearer {tid}"}
        with httpx.Client(base_url=base, timeout=5) as c:
            # 1. healthz
            r = c.get("/healthz")
            print(f"GET /healthz → {r.status_code} {r.json()}")
            ok &= r.status_code == 200

            # 2. 无 token → 401
            r = c.get("/v1/tenants/t-demo/backups")
            print(f"GET backups (no token) → {r.status_code}")
            ok &= r.status_code == 401

            # 3. 建立備份 → 201
            r = c.post("/v1/tenants/t-demo/backups", headers=headers, json={})
            print(f"POST backups → {r.status_code} name={r.json().get('name')}")
            ok &= r.status_code == 201
            name = r.json().get("name", "")

            # 4. 列出 → 含刚建立的
            r = c.get("/v1/tenants/t-demo/backups", headers=headers)
            print(f"GET backups → {r.status_code} count={len(r.json())}")
            ok &= r.status_code == 200 and any(b["name"] == name for b in r.json())

            # 5. 跨租戶 → 401（未知租戶）
            r = c.get(
                "/v1/tenants/t-other/backups",
                headers={"Authorization": f"Bearer {'t-other'}"},
            )
            print(f"GET backups t-other → {r.status_code}")
            ok &= r.status_code == 401

            # 6. download（S3 未配置）→ 501
            r = c.post(f"/v1/tenants/t-demo/backups/{name}:download", headers=headers)
            print(f"POST :download (no S3) → {r.status_code}")
            ok &= r.status_code == 501

            # 7. 還原（備份未完成）→ 400（設計：未完成備份不可還原）
            r = c.post(
                "/v1/tenants/t-demo/restores",
                headers=headers,
                json={"backup_name": name},
            )
            print(f"POST restores (incomplete) → {r.status_code}")
            ok &= r.status_code == 400

            # 7b. 模擬 Velero 完成備份 → 還原 201
            client.set_phase("Backup", "velero", name, "Completed")
            r = c.post(
                "/v1/tenants/t-demo/restores",
                headers=headers,
                json={"backup_name": name},
            )
            print(f"POST restores (completed) → {r.status_code} name={r.json().get('name')}")
            ok &= r.status_code == 201

            # 8. 列出 restores
            r = c.get("/v1/tenants/t-demo/restores", headers=headers)
            print(f"GET restores → {r.status_code} count={len(r.json())}")
            ok &= r.status_code == 200

            # 9. 删除 → 204
            r = c.delete(f"/v1/tenants/t-demo/backups/{name}", headers=headers)
            print(f"DELETE backup → {r.status_code}")
            ok &= r.status_code == 204

        print("RESULT:", "PASS" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        server.should_exit = True
        thread.join(timeout=5)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="自检模式")
    parser.add_argument("--port", type=int, default=8391)
    args = parser.parse_args()
    if args.check:
        return self_check(args.port)
    print(f"listening on 127.0.0.1:{args.port} (Ctrl-C 停止)")
    app, _ = build_app()
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    sys.exit(main())
