"""App names and owners — pure, no I/O.

A trace carries an ``app_id`` (an identifier such as ``checkout-web``). The people reading a
failure want the app's name and the team that owns it, so an operator stores a small map from
id to name once. This module validates that map and answers lookups.

Names and owners are plain text of at most ``MAX_LEN`` characters. An app with no entry is
shown by its raw id, and a host with no entries at all behaves exactly as it did before.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

__all__ = ["AppLabels", "MAX_LEN", "MAX_APPS"]

MAX_LEN = 80
MAX_APPS = 200


def _text(value: Any, what: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{what} must be text")
    value = value.strip()
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError(f"{what} must be plain text, without control characters")
    if len(value) > MAX_LEN:
        raise ValueError(f"{what} must be at most {MAX_LEN} characters")
    return value


@dataclass(frozen=True)
class AppLabels:
    """``apps`` maps an app id to ``{"name": str, "owner": str | None}``."""

    apps: Dict[str, Dict[str, Optional[str]]] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, raw: Any) -> "AppLabels":
        if raw is None:
            raw = {}
        if not isinstance(raw, dict):
            raise ValueError("app labels must be an object")
        apps = raw.get("apps", {})
        if apps is None:
            apps = {}
        if not isinstance(apps, dict):
            raise ValueError("apps must be an object keyed by app id")
        if len(apps) > MAX_APPS:
            raise ValueError(f"at most {MAX_APPS} apps can be named")
        clean: Dict[str, Dict[str, Optional[str]]] = {}
        for app_id, entry in apps.items():
            key = _text(app_id, "an app id")
            if not key:
                raise ValueError("an app id must not be empty")
            if not isinstance(entry, dict):
                raise ValueError(f"the entry for {key!r} must be an object")
            name = _text(entry.get("name"), f"the name of {key!r}")
            if not name:
                raise ValueError(f"the name of {key!r} must not be empty")
            owner_raw = entry.get("owner")
            owner = _text(owner_raw, f"the owner of {key!r}") if owner_raw is not None else None
            clean[key] = {"name": name, "owner": owner or None}
        return cls(apps=clean)

    def as_dict(self) -> Dict[str, Any]:
        return {"apps": {k: dict(v) for k, v in self.apps.items()}}

    def name(self, app_id: str) -> str:
        entry = self.apps.get(app_id)
        return str(entry["name"]) if entry else app_id

    def owner(self, app_id: str) -> Optional[str]:
        entry = self.apps.get(app_id)
        return entry.get("owner") if entry else None
