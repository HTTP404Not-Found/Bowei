"""In-memory fakes used by tests and local dry-runs (no cluster / DB needed)."""

from __future__ import annotations

from app_reconciler.models import ActualApplication, AppSpec


class InMemoryAppStore:
    """Fake portal DB: a fixed list of desired apps."""

    def __init__(self, apps: list[AppSpec] | None = None) -> None:
        self._apps = list(apps or [])

    def list_apps(self) -> list[AppSpec]:
        return list(self._apps)

    def upsert(self, spec: AppSpec) -> None:
        self._apps = [a for a in self._apps if a.name != spec.name] + [spec]

    def remove(self, name: str) -> None:
        self._apps = [a for a in self._apps if a.name != name]


class FakeArgoCDClient:
    """Fake Argo CD API: tracks applications + records every mutation."""

    def __init__(self, apps: list[ActualApplication] | None = None) -> None:
        self._apps: dict[str, ActualApplication] = {a.name: a for a in apps or []}
        self.calls: list[tuple[str, str]] = []  # (op, name) audit log

    def list_applications(self) -> list[ActualApplication]:
        return list(self._apps.values())

    def get(self, name: str) -> ActualApplication | None:
        return self._apps.get(name)

    def create_application(self, spec: AppSpec) -> None:
        self.calls.append(("create", spec.name))
        self._apps[spec.name] = ActualApplication(
            name=spec.name,
            image=spec.image,
            replicas=spec.replicas,
            values=dict(spec.values),
            sync_status="Synced",
            health_status="Healthy",
        )

    def update_application(self, spec: AppSpec) -> None:
        self.calls.append(("update", spec.name))
        self._apps[spec.name] = ActualApplication(
            name=spec.name,
            image=spec.image,
            replicas=spec.replicas,
            values=dict(spec.values),
            sync_status="Synced",
            health_status="Healthy",
        )

    def delete_application(self, name: str) -> None:
        self.calls.append(("delete", name))
        self._apps.pop(name, None)
