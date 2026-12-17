"""Curated template catalog loader / validator / query (task 1.35).

Loads ``backend/data/templates.yaml``, validates every entry against the
schema below, and exposes lookup helpers for the catalog router.

Schema (each entry under the top-level ``templates:`` list):

- ``id``          str, unique, slug-style ``[a-z0-9-]+``
- ``name``        str, non-empty
- ``image``       str, non-empty (docker.io reference)
- ``category``    one of ``web | database | queue | devops | tool``
- ``ports``       list of ``{port: int(1-65535), protocol?: tcp|udp,
                  description?: str}`` — at least one entry
- ``env``         list of ``{key: str, description?: str, default?: any,
                  required?: bool}`` (may be empty)
- ``volume``      optional list of ``{path: str, description?: str}``
- ``persistent``  bool, **required**; database-like templates default true
- ``plan``        one of ``free | standard | pro``
- ``description`` str, non-empty (Traditional Chinese)

Validation errors raise :class:`TemplateSchemaError` with the offending
template id and field path, so operators can fix the YAML quickly.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

DEFAULT_TEMPLATES_PATH = Path(__file__).resolve().parents[2] / "data" / "templates.yaml"

VALID_CATEGORIES = {"web", "database", "queue", "devops", "tool"}
VALID_PLANS = {"free", "standard", "pro"}
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")

# 資料庫類（DoD 1.35：persistent 預設 true）
DATABASE_LIKE_CATEGORIES = {"database"}


class TemplateSchemaError(Exception):
    """Raised when templates.yaml violates the schema."""

    def __init__(self, template_id: str, field: str, message: str) -> None:
        self.template_id = template_id
        self.field = field
        super().__init__(f"template '{template_id}' field '{field}': {message}")


def _require(cond: bool, tid: str, field: str, msg: str) -> None:
    if not cond:
        raise TemplateSchemaError(tid, field, msg)


def validate_template(entry: Any, index: int) -> Dict[str, Any]:
    """Validate one template entry; returns the entry (normalised copy)."""
    _require(isinstance(entry, dict), f"#{index}", "entry", "must be a mapping")
    tid = str(entry.get("id", f"#{index}"))

    _require(isinstance(entry.get("id"), str) and ID_RE.match(entry["id"]),
             tid, "id", "must be a slug matching [a-z0-9-]+")
    _require(isinstance(entry.get("name"), str) and entry["name"].strip(),
             tid, "name", "must be a non-empty string")
    _require(isinstance(entry.get("image"), str) and entry["image"].strip(),
             tid, "image", "must be a non-empty string")
    _require(entry.get("category") in VALID_CATEGORIES,
             tid, "category", f"must be one of {sorted(VALID_CATEGORIES)}")
    _require(entry.get("plan") in VALID_PLANS,
             tid, "plan", f"must be one of {sorted(VALID_PLANS)}")
    _require(isinstance(entry.get("description"), str) and entry["description"].strip(),
             tid, "description", "must be a non-empty string (Traditional Chinese)")

    # ports
    ports = entry.get("ports")
    _require(isinstance(ports, list) and len(ports) >= 1, tid, "ports",
             "must be a non-empty list")
    for i, pt in enumerate(ports):
        _require(isinstance(pt, dict), tid, f"ports[{i}]", "must be a mapping")
        port = pt.get("port")
        _require(isinstance(port, int) and 1 <= port <= 65535,
                 tid, f"ports[{i}].port", "must be an integer in 1..65535")
        _require(pt.get("protocol", "tcp") in ("tcp", "udp"),
                 tid, f"ports[{i}].protocol", "must be 'tcp' or 'udp'")

    # env
    env = entry.get("env")
    _require(isinstance(env, list), tid, "env", "must be a list (may be empty)")
    for i, ev in enumerate(env):
        _require(isinstance(ev, dict), tid, f"env[{i}]", "must be a mapping")
        _require(isinstance(ev.get("key"), str) and ev["key"].strip(),
                 tid, f"env[{i}].key", "must be a non-empty string")
        _require(isinstance(ev.get("required", False), bool),
                 tid, f"env[{i}].required", "must be a boolean")

    # volume (optional)
    volume = entry.get("volume")
    if volume is not None:
        _require(isinstance(volume, list), tid, "volume", "must be a list")
        for i, vol in enumerate(volume):
            _require(isinstance(vol, dict), tid, f"volume[{i}]", "must be a mapping")
            _require(isinstance(vol.get("path"), str) and vol["path"].startswith("/"),
                     tid, f"volume[{i}].path", "must be an absolute path string")

    # persistent: required bool; database-like must be true (DoD 1.35)
    _require(isinstance(entry.get("persistent"), bool), tid, "persistent",
             "must be a boolean")
    if entry["category"] in DATABASE_LIKE_CATEGORIES:
        _require(entry["persistent"] is True, tid, "persistent",
                 "database-like templates must have persistent: true")

    return dict(entry)


def load_templates(path: Optional[Path] = None,
                   validate: bool = True) -> List[Dict[str, Any]]:
    """Load and (optionally) validate templates from the YAML file."""
    p = Path(path) if path else DEFAULT_TEMPLATES_PATH
    if not p.exists():
        raise FileNotFoundError(f"templates file not found: {p}")
    raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    _require(isinstance(raw, dict) and isinstance(raw.get("templates"), list),
             "-", "templates", "top level must be a mapping with a 'templates' list")
    entries = raw["templates"]
    if validate:
        entries = [validate_template(e, i) for i, e in enumerate(entries)]
    ids = [e["id"] for e in entries]
    dups = sorted({i for i in ids if ids.count(i) > 1})
    _require(not dups, "-", "id", f"duplicate template ids: {dups}")
    return entries


class TemplateCatalog:
    """In-memory query facade over the loaded template list."""

    def __init__(self, templates: List[Dict[str, Any]]) -> None:
        self._templates = templates
        self._by_id = {t["id"]: t for t in templates}

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "TemplateCatalog":
        return cls(load_templates(path))

    def all(self) -> List[Dict[str, Any]]:
        return list(self._templates)

    def count(self) -> int:
        return len(self._templates)

    def get(self, template_id: str) -> Optional[Dict[str, Any]]:
        return self._by_id.get(template_id)

    def search(self, query: str = "", category: Optional[str] = None,
               plan: Optional[str] = None) -> List[Dict[str, Any]]:
        """Filter by free-text query (id/name/image/description), category, plan."""
        q = (query or "").strip().lower()
        out = []
        for t in self._templates:
            if category and t["category"] != category:
                continue
            if plan and t["plan"] != plan:
                continue
            if q:
                haystack = " ".join([t["id"], t["name"], t["image"],
                                     t["description"]]).lower()
                if q not in haystack:
                    continue
            out.append(t)
        return out


# 模块级单例（惰性加载，router 可直接 use）
_catalog: Optional[TemplateCatalog] = None


def get_catalog() -> TemplateCatalog:
    global _catalog
    if _catalog is None:
        _catalog = TemplateCatalog.load()
    return _catalog