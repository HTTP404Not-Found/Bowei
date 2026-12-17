"""1.38 真实集群演练（工作包 IU）：KubectlArgoCDClient ↔ 真实 Argo CD。

演练对象：名为 ``iu138-rehearsal--probe`` 的测试 Application。
- project ``default``（绕开 tenants AppProject 的 t-*/ECR sourceRepos 限制）
- repoURL 采 gitops/AppProject 既有 placeholder（惰性位址；repo-server 抓取
  失败只会让 Application 标 ComparisonError，**不会部署任何资源**——无
  syncPolicy，manual sync）
- destination ns ``t-iu138-rehearsal``（不存在；同上，零资源落地）

步骤：
1. list（执行前，记录 managed app 数）
2. diff-before：Reconciler 应报 missing=1
3. dry-run apply（--dry-run=server 服务端校验）
4. 真实 create → list 读回（annotation round-trip：image/replicas/values）
5. converged（is_converged()）
6. drift：改 desired image/replicas → 侦测 drift → reconcile(apply=True) → converged
7. delete → list 确认消失
8. finally 清理保证（无论步骤成败都 delete）

所有 kubectl 呼叫用真实 runner（认证由 KUBECONFIG 环境提供，脚本不写任何凭据）。
输出存 scripts/iu138_rehearsal_output.txt。
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app_reconciler.k8s_client import KubectlArgoCDClient  # noqa: E402
from app_reconciler.mocks import InMemoryAppStore  # noqa: E402
from app_reconciler.models import AppSpec  # noqa: E402
from app_reconciler.reconciler import Reconciler  # noqa: E402

# gitops/bootstrap 与 AppProject tenants 的既有 placeholder（非凭据、惰性位址）
REPO_URL = os.environ.get(
    "ARGOCD_REPO_URL",
    "https://REPLACE_ACCOUNT.dkr.ecr.REPLACE_REGION.amazonaws.com/generic-app",
)
NAME = "iu138-rehearsal--probe"
RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


def main() -> int:
    client = KubectlArgoCDClient(repo_url=REPO_URL, project="default")
    dry = KubectlArgoCDClient(repo_url=REPO_URL, project="default", dry_run=True)
    spec1 = AppSpec(
        name=NAME, image="nginx:1.27-rehearsal", replicas=1,
        values={"os": "linux", "workpackage": "IU"},
    )
    store = InMemoryAppStore([spec1])
    rec = Reconciler(store, client)

    try:
        # 1. list before
        before = client.list_applications()
        check("1-list-before", True, f"managed apps={len(before)}")

        # 2. diff before create → missing
        report = rec.reconcile(apply=False)
        s = report.summary()
        check("2-diff-missing", s["missing"] == 1 and not report.clean, str(s))

        # 3. dry-run apply（服务端校验）
        dry.create_application(spec1)
        check("3-dry-run-apply", True, "--dry-run=server 通过")

        # 4. 真实 create → list round-trip
        client.create_application(spec1)
        time.sleep(5)  # 等 application-controller 写 status
        got = next((a for a in client.list_applications() if a.name == NAME), None)
        ok = (
            got is not None
            and got.image == spec1.image
            and got.replicas == spec1.replicas
            and got.values == spec1.values
        )
        check(
            "4-create-list-roundtrip", ok,
            f"actual={got.name if got else None} image={got.image if got else None} "
            f"replicas={got.replicas if got else None} values={got.values if got else None} "
            f"sync={got.sync_status if got else None} health={got.health_status if got else None}",
        )

        # 5. converged
        check("5-converged-after-create", rec.is_converged())

        # 6. drift → update → converged
        spec2 = AppSpec(
            name=NAME, image="nginx:1.28-rehearsal", replicas=2,
            values={"os": "linux", "workpackage": "IU"},
        )
        store.upsert(spec2)
        report2 = rec.reconcile(apply=False)
        s2 = report2.summary()
        check("6a-drift-detected", s2["drift"] == 1, str(s2))
        rec.reconcile(apply=True)
        check("6b-converged-after-update", rec.is_converged())

        # 7. delete → 消失
        client.delete_application(NAME)
        time.sleep(2)
        after = [a.name for a in client.list_applications()]
        check("7-delete-gone", NAME not in after, f"managed apps left={len(after)}")
    finally:
        # 8. 清理保证
        try:
            client.delete_application(NAME)
        except Exception as e:  # pragma: no cover - 清理路径
            print(f"[WARN] cleanup delete failed: {e}", file=sys.stderr)

    failed = [n for n, ok, _ in RESULTS if not ok]
    print(f"\n{'ALL PASS' if not failed else 'FAILED: ' + ', '.join(failed)}"
          f" ({len(RESULTS)} checks)")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
