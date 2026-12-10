"""Project integrations over Genie's existing durable development catalog."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from ..development.store import DevelopmentStore, ProjectRecord


class IntegrationRegistry:
    """Registered services provide runtime state; catalog-only projects remain editable."""

    def __init__(self, store: DevelopmentStore | None) -> None:
        self.store = store
        self._services: dict[str, tuple[str, str, Any]] = {}

    def register(self, key: str, name: str, purpose: str, service: Any) -> None:
        self._services[key] = (name, purpose, service)

    def service(self, key: str) -> Any | None:
        item = self._services.get(key)
        return item[2] if item else None

    def add_project(self, path: str) -> ProjectRecord:
        if self.store is None:
            raise ValueError("Project catalog is unavailable.")
        root = Path(path).expanduser().resolve()
        if not path.strip() or root == self.store.genie_root:
            raise ValueError("Choose another project's folder.")
        return self.store.add_project(root)

    def snapshots(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        connected_paths: set[Path] = set()
        for key, (name, purpose, service) in self._services.items():
            snapshot = service.snapshot()
            connected_paths.add(service.project.resolve())
            rows.append({"id": key, "name": name, "purpose": purpose, "connected": True,
                         "can_develop": service.project.is_dir(), **snapshot, "can_remove": False})
        for project in self.store.list_projects() if self.store is not None else ():
            if project.is_genie or project.path.resolve() in connected_paths:
                continue
            rows.append({"id": project.id, "name": project.name, "project": str(project.path),
                         "purpose": "Available for development. Background service not connected.",
                         "connected": False, "running": False, "enabled": False,
                         "status": "Development only", "can_develop": project.path.is_dir(),
                         "sent": 0, "failed": 0, "activity": [], "can_remove": True})
        return rows

    def project_path(self, key: str) -> Path | None:
        service = self.service(key)
        if service is not None:
            return service.project
        project = self.store.get_project(key) if self.store is not None else None
        return project.path if project is not None else None
