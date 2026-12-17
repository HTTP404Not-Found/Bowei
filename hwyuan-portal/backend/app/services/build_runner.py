"""任務 2.7：Git repo 建置 runner（skeleton，工作包 NZ）。

DoD：BuildKit 在 Kata 內建置、推到 ``tenants/<租戶>/`` 倉庫、以 digest 部署。
真正的 BuildKit executor 需要集群（Kata node＋registry push），Lab 已中斷且
本工作包不得依賴集群——因此這裡提供 **runner 骨架＋注入 seam**：

- ``make_build_runner(executor)`` 回傳 ``builds.set_build_runner`` 預期的
  ``Callable[[BuildJob], None]``：呼叫 executor 取得映像 digest，推进
  building → pushing → succeeded 狀態機並寫入 ``image_digest``。
- executor 未注入（預設）時 fail-loud：抛 ``RuntimeError``，由
  ``builds.dispatch_build`` 捕獲標記 ``failed``（不偽造 digest）。
- 未来接線：executor 實作（BuildKit in Kata via k8s exec／buildkitd）注入
  ``set_build_runner(make_build_runner(my_executor))`` 即可，portal 本體不動。

設計邊界：不寫任何憑據；registry 認證由集群側（imagePullSecrets／IRSA）處理。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable, Protocol

from app.models import BuildJob, BuildStatus


class BuildExecutor(Protocol):
    """BuildKit executor 契約：對 job 建置＋推送，回傳映像 digest。

    回傳值必須為 ``sha256:<hex>`` 形式（DoD「以 digest 部署」）；無效回傳
    視為失敗（不写入 ``image_digest``）。
    """

    def __call__(self, job: BuildJob) -> str: ...


def image_repo_path(job: BuildJob, tenant_namespace: str, registry: str) -> str:
    """推送目標倉庫路徑：``<registry>/tenants/<tenant_namespace>/<image_name>``。

    DoD 的 ``tenants/<租戶>/`` 慣例落點；實際 registry 位址與憑據由 executor
    （集群側）決定，本函式只組路徑字串。
    """
    return f"{registry.rstrip('/')}/tenants/{tenant_namespace}/{job.image_name}"


def make_build_runner(
    executor: BuildExecutor | None = None,
) -> Callable[[BuildJob], None]:
    """組 ``builds.dispatch_build`` 用的 runner（同步骨架）。

    狀態推進由本 runner 負責（``dispatch_build`` 已先標 ``building`` 並 commit；
    runner 內對 job 的修改在正常返回後由 dispatch commit，抛例外則標 failed）：
    executor 回傳有效 digest → ``pushing``（内存中间态）→ ``succeeded`` ＋
    ``image_digest`` ＋ ``finished_at``。
    """

    def runner(job: BuildJob) -> None:
        if executor is None:
            raise RuntimeError(
                "BuildKit 建置 executor 未接線：任務 2.7 需要 Kata 节点内 BuildKit "
                "建置並推送至 tenants/<租戶>/ 倉庫回傳 digest；離線／Lab 環境未接線"
                "（set_build_runner(make_build_runner(executor)) 注入）"
            )
        job.status = BuildStatus.PUSHING
        digest = executor(job)
        digest = str(digest or "").strip()
        if not digest.startswith("sha256:"):
            raise RuntimeError(f"executor 未回傳有效 digest（sha256:<hex>）：{digest!r}")
        job.image_digest = digest
        job.status = BuildStatus.SUCCEEDED
        job.finished_at = datetime.now(timezone.utc)

    return runner