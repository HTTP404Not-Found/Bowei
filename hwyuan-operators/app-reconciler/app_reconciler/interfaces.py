"""Injectable interfaces (Protocols) so real DB / Argo CD clients can be swapped."""

from __future__ import annotations

from typing import Protocol

from app_reconciler.models import ActualApplication, AppSpec


class AppStore(Protocol):
    """Desired state source (portal DB)."""

    def list_apps(self) -> list[AppSpec]:
        """Return every app the portal wants deployed."""
        ...


class ArgoCDClient(Protocol):
    """Actual state source + mutation target (Argo CD API)."""

    def list_applications(self) -> list[ActualApplication]:
        """Return every Application currently managed by Argo CD."""
        ...

    def create_application(self, spec: AppSpec) -> None:
        """Create an Application from the desired spec."""
        ...

    def update_application(self, spec: AppSpec) -> None:
        """Patch an existing Application to match the desired spec."""
        ...

    def delete_application(self, name: str) -> None:
        """Remove an orphaned Application."""
        ...
