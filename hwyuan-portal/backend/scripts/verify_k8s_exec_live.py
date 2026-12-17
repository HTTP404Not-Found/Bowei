#!/usr/bin/env python
"""工作包 MK：真實 k8s exec client — live 驗證（task 1.40／IL-2）。

透過 ``app/services/k8s_exec_real.py`` 的 ``KubernetesExecClient`` 對真叢集
執行三項驗證；全程在自建 temporarily namespace 內、結束必清理：

1. exec 指令模式：stdout／stderr 分通道＋結束碼（error channel status）。
2. tty resize：通道 4 JSON ``{"Width","Height"}`` → ``stty size`` 反映新尺寸。
3. attach 探測：無 command → ``pods/attach`` handshake 成功。

kubeconfig 只讀取（``persist_config=False``）、不寫回、不記錄任何金鑰內容。

用法：
    KUBECONFIG=/path/kubeconfig.yaml .venv/bin/python scripts/verify_k8s_exec_live.py
    # 或 --kubeconfig /path/kubeconfig.yaml --timeout 30

結束時離開碼 0（全通過）或 1（失敗）；namespace／pod 一定被清理（finally）。
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import time
import uuid

sys.path.insert(0, ".")

from app.services.k8s_exec_real import KubernetesExecClient, resolve_kubeconfig

APP_ID = f"mkexec{uuid.uuid4().hex[:12]}"
IMAGE = "busybox:1.36"


class _StubTenant:
    def __init__(self, namespace: str) -> None:
        self.namespace = namespace


class _StubApp:
    """App 樣板：只帶 resolve_namespace／select_pod 用到的欄位。"""

    def __init__(self, app_id: str, namespace: str) -> None:
        self.id = app_id
        self.tenant_id = "live-verify"
        self.name = app_id
        self.tenant = _StubTenant(namespace)


async def _verify(kubeconfig, namespace, app_id, timeout):
    client = KubernetesExecClient(config_file=kubeconfig)
    app = _StubApp(app_id, namespace)
    results = []
    # 每步獨立上限：避免 API server 無回應時 asyncio/aiohttp 呼叫永阻塞
    # （live 驗證曾遇 cluster 不可達，同步 client 無 timeout 會卡死）。
    step_budget = timeout * 3 + 30
    try:
        # 1) exec 指令模式：stdout／stderr 分通道＋結束碼
        session = await asyncio.wait_for(
            client.open_session(
                app,
                command=["sh", "-c", "echo mk-live-out; echo mk-live-err 1>&2; exit 7"],
                tty=False,
            ),
            timeout=step_budget,
        )
        code = await session.wait_complete(timeout)
        out = session.stdout_text()
        err = session.stderr_text()
        results.append(
            (
                "exec-command（exit=7＋stdout／stderr 分通道）",
                code == 7 and "mk-live-out" in out and "mk-live-err" in err,
                f"exit_code={code} stdout={out.strip()!r} stderr={err.strip()!r}",
            )
        )
        await session.close()

        # 2) tty resize → stty size 反映 100x50
        session = await asyncio.wait_for(
            client.open_session(app, command=["sh"], tty=True),
            timeout=step_budget,
        )
        await session.resize(100, 50)
        await asyncio.sleep(0.5)
        await session.send_input("stty size\n")
        deadline = time.monotonic() + timeout
        buf = ""
        while "50 100" not in buf:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            try:
                chunk = await asyncio.wait_for(
                    session.receive_output(), timeout=remaining
                )
            except asyncio.TimeoutError:
                break
            if chunk is None:
                break
            buf += chunk
        results.append(
            (
                "tty-resize（stty size → 50 100）",
                "50 100" in buf,
                f"tail={buf[-60:]!r}",
            )
        )
        await session.close()

        # 3) attach 探測（無 command → pods/attach handshake）
        session = await asyncio.wait_for(
            client.open_session(app, command=[], tty=True),
            timeout=step_budget,
        )
        results.append(
            (
                "attach-probe（pods/attach handshake）",
                session.mode == "attach" and session.is_open,
                f"mode={session.mode} is_open={session.is_open}",
            )
        )
        await session.close()
    finally:
        try:
            await asyncio.wait_for(client.close(), timeout=30)
        except Exception:
            pass
    return results


def _setup(core, namespace):
    from kubernetes.client import (
        V1Container,
        V1Namespace,
        V1ObjectMeta,
        V1Pod,
        V1PodSpec,
    )

    # 同步 client 預設無 timeout：API server 無回應時會永阻塞，故顯式上限。
    rt = (5, 30)  # (connect, read) seconds
    core.create_namespace(
        V1Namespace(
            metadata=V1ObjectMeta(name=namespace, labels={"hwyuan.uk/workpkg": "MK"})
        ),
        _request_timeout=rt,
    )
    core.create_namespaced_pod(
        namespace,
        V1Pod(
            metadata=V1ObjectMeta(
                name=APP_ID,
                namespace=namespace,
                labels={"hwyuan.uk/app-id": APP_ID},
            ),
            spec=V1PodSpec(
                containers=[
                    V1Container(name="main", image=IMAGE, command=["sleep", "600"])
                ]
            ),
        ),
        _request_timeout=rt,
    )
    for _ in range(60):
        pod = core.read_namespaced_pod(APP_ID, namespace, _request_timeout=rt)
        if pod.status and pod.status.phase == "Running":
            return True
        time.sleep(2)
    return False


def _teardown(core, namespace):
    rt = (5, 30)
    try:
        core.delete_namespaced_pod(APP_ID, namespace, _request_timeout=rt)
    except Exception:
        pass
    try:
        core.delete_namespace(namespace, _request_timeout=rt)
    except Exception:
        pass
    for _ in range(30):
        try:
            core.read_namespace(namespace, _request_timeout=rt)
        except Exception:
            return True  # 已刪除（含 NotFound）
        time.sleep(2)
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description="工作包 MK live 驗證")
    parser.add_argument("--kubeconfig", default=None)
    parser.add_argument("--namespace", default=None)
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args()

    kubeconfig = resolve_kubeconfig(args.kubeconfig)
    if not kubeconfig:
        print(
            "FAIL：找不到 kubeconfig"
            "（--kubeconfig／K8S_EXEC_KUBECONFIG／KUBECONFIG／~/.kube/config）"
        )
        return 1
    namespace = args.namespace or f"mk-exec-live-{uuid.uuid4().hex[:8]}"

    from kubernetes import client as kclient
    from kubernetes import config as kconfig

    kconfig.load_kube_config(config_file=kubeconfig, persist_config=False)
    core = kclient.CoreV1Api()

    print(f"namespace={namespace} pod={APP_ID} image={IMAGE}")
    if not _setup(core, namespace):
        print("FAIL：pod 未於 120s 內 Running")
        _teardown(core, namespace)
        return 1
    try:
        results = asyncio.run(_verify(kubeconfig, namespace, APP_ID, args.timeout))
    finally:
        cleaned = _teardown(core, namespace)
        print(f"cleanup：namespace 已刪除={cleaned}")

    ok = True
    for name, passed, detail in results:
        print(f"{'PASS' if passed else 'FAIL'}｜{name}｜{detail}")
        ok = ok and passed
    print("LIVE-VERIFY:", "ALL-PASS" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())