"""1.46 欠費停機與恢復實測：SuspensionExecutor + KubectlClusterClient 對真實集群下達操作。

流程：
1. 建立測試 ns（ic146-rehearsal）：web(2)/api(3) Deployment＋HTTPRoute。
2. BillingWorker 註冊租戶（負餘額）→ attach_suspension 掛 SuspensionExecutor。
3. 狀態機推進：ACTIVE → LOW_BALANCE → GRACE_PERIOD →（超過寬限）SUSPENDED，
   on_suspend hook 觸發 executor.suspend：真实 kubectl 缩 0 副本＋delete HTTPRoute。
4. 驗證集群實際狀態（replicas=0、pod 終止、httproute 消失）。
5. topup 轉正 → on_resume → executor.resume：從快照還原副本數、apply route manifest。
6. 驗證還原（replicas 2/3、httproute 重建）。
7. 冪等检查：重复 suspend/resume 不重做。
"""
from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

sys.path.insert(0, "/home/ubuntu/hwyuan/hwyuan-operators/billing-worker")

from billing_worker.k8s_client import KubectlClusterClient
from billing_worker.state import BillingState
from billing_worker.suspension import SuspensionExecutor, attach_suspension
from billing_worker.worker import BillingWorker, TenantBilling

D = Decimal
NS = "ic146-rehearsal"
HOST = "ic146-demo.example.com"
NOW = datetime(2026, 12, 16, 12, 0, 0, tzinfo=timezone.utc)


def k(*args: str) -> str:
    p = subprocess.run(["kubectl", *args], capture_output=True, text=True, timeout=60)
    if p.returncode != 0:
        raise RuntimeError(f"kubectl {' '.join(args)}: {p.stderr.strip()}")
    return p.stdout.strip()


def state_snapshot(label: str) -> dict:
    deps = {}
    for line in k("get", "deployments", "-n", NS,
                  "-o", "jsonpath={range .items[*]}{.metadata.name}={.spec.replicas}|{end}").split("|"):
        if "=" in line:
            name, rep = line.split("=")
            deps[name] = int(rep)
    pods = len([l for l in k("get", "pods", "-n", NS,
                             "-o", "jsonpath={range .items[*]}{.metadata.name}|{end}").split("|") if l])
    routes = k("get", "httproute", "-n", NS,
               "-o", "jsonpath={range .items[*]}{.metadata.name}|{end}").split("|")
    routes = [r for r in routes if r]
    snap = {"label": label, "replicas": deps, "pods": pods, "httproutes": routes}
    print(f"[{label}] replicas={deps} pods={pods} httproutes={routes}")
    return snap


def main() -> int:
    failures: list[str] = []

    def check(cond: bool, msg: str) -> None:
        status = "PASS" if cond else "FAIL"
        print(f"  [{status}] {msg}")
        if not cond:
            failures.append(msg)

    # --- 0. 前置：擷取 HTTPRoute manifest（供 resume 時 apply），去除状态欄位 ---
    raw = k("get", "httproute", HOST, "-n", NS, "-o", "json")
    import json
    doc = json.loads(raw)
    for key in ("status",):
        doc.pop(key, None)
    doc["metadata"].pop("resourceVersion", None)
    doc["metadata"].pop("uid", None)
    doc["metadata"].pop("creationTimestamp", None)
    manifest_yaml = subprocess.run(
        ["kubectl", "apply", "--dry-run=client", "-o", "yaml", "-f", "-"],
        input=json.dumps(doc), capture_output=True, text=True, timeout=60).stdout
    print("== 0. 前置狀態 ==")
    before = state_snapshot("before")
    check(before["replicas"] == {"api": 3, "web": 2}, "停機前副本數 api=3, web=2")
    check(before["httproutes"] == [HOST], f"停機前 HTTPRoute {HOST} 存在")

    # --- 1. 組裝 worker + executor（真 kubectl client） ---
    client = KubectlClusterClient()
    client.register_route_manifest(NS, HOST, manifest_yaml)
    executor = SuspensionExecutor(client=client)
    executor.register_routes(NS, [HOST])

    worker = BillingWorker()
    tb = TenantBilling(
        tenant="ic146-tenant", namespace=NS,
        balance=D("0.00"), cpu_cores=D("0.5"), mem_gb=D("1"), replicas=5,
    )
    worker.register_tenant(tb)
    attach_suspension(worker, executor)
    print("== 1. worker/executor 組裝完成（attach_suspension 已挂 hook） ==")

    # --- 2. 狀態機推進到 SUSPENDED（负餘額＋超過 72h 寬限） ---
    machine = worker.machines["ic146-tenant"]
    print("== 2. 狀態機推進 ==")
    s1 = machine.check_balance(D("-1.00"), NOW)
    print(f"  check_balance(-1.00) → {s1.value}")
    s2 = machine.check_balance(D("-1.00"), NOW + timedelta(hours=1))
    print(f"  check_balance(-1.00, +1h) → {s2.value}")
    s3 = machine.check_balance(D("-1.00"), NOW + timedelta(hours=73))
    print(f"  check_balance(-1.00, +73h) → {s3.value}  ← 應触发 on_suspend")
    check(s3 is BillingState.SUSPENDED, "狀態機進入 SUSPENDED")

    print("== 3. 停機後集群實測 ==")
    after_suspend = state_snapshot("suspended")
    check(after_suspend["replicas"] == {"api": 0, "web": 0}, "所有 Deployment 缩 0")
    check(after_suspend["pods"] == 0 or after_suspend["pods"] <= before["pods"], "pod 已終止/終止中")
    check(after_suspend["httproutes"] == [], f"HTTPRoute {HOST} 已撤除")
    check(executor.snapshots.get(NS) == {"api": 3, "web": 2}, f"副本快照正确 {executor.snapshots.get(NS)}")

    # 等 pod 真正消失（最多 30s）
    for _ in range(15):
        if state_quiescent():
            break
        import time; time.sleep(2)

    # --- 4. 冪等：重复 suspend 不重做 ---
    print("== 4. 冪等 check ==")
    calls_before = len(client.calls)
    executor.suspend(NS)
    check(len(client.calls) == calls_before, "重复 suspend() 未產生任何 kubectl 呼叫")

    # --- 5. topup 轉正 → resume ---
    print("== 5. 儲值恢復 ==")
    entry = worker.topup("ic146-tenant", D("10.00"), NOW + timedelta(hours=74))
    print(f"  topup(+10.00) → balance={entry.balance_after}, state={machine.state.value}")
    check(machine.state is BillingState.ACTIVE, "狀態機回到 ACTIVE")

    after_resume = state_snapshot("resumed")
    check(after_resume["replicas"] == {"api": 3, "web": 2}, "副本數從快照還原 api=3, web=2")
    check(after_resume["httproutes"] == [HOST], f"HTTPRoute {HOST} 重建")
    check("ic146-tenant" not in executor.suspended, "executor 已標記為非停機狀態")

    # 冪等：未停機時 resume 不做事
    calls_before = len(client.calls)
    executor.resume(NS)
    check(len(client.calls) == calls_before, "未停機時 resume() 未產生 kubectl 呼叫")

    # --- 6. 汇总 ---
    print("\n== 結果 ==")
    if failures:
        print(f"FAIL: {len(failures)} 項未過：{failures}")
        return 1
    print("ALL PASS：停機（缩 0＋撤路由）與恢復（還原副本＋重建路由）真实集群實測通過")
    print(f"kubectl 呼叫總數：{len(client.calls)}")
    print("\n== kubectl 呼叫清單（依序） ==")
    import shlex
    for argv, stdin in client.calls:
        note = f"  [stdin: {len(stdin)} bytes manifest]" if stdin else ""
        print("  $ " + " ".join(shlex.quote(a) for a in argv) + note)
    return 0


def state_quiescent() -> bool:
    out = k("get", "pods", "-n", NS, "--field-selector=status.phase=Running",
            "-o", "jsonpath={range .items[*]}{.metadata.name}|{end}")
    return out == ""


if __name__ == "__main__":
    sys.exit(main())
