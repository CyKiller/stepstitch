"""Setup blockers in plain words: one table, one place to keep the wording.

The readiness items name the exact setting to change, which is right for the compiler header
and wrong for a first-run console. This table says the same thing in sentences a developer
can read without knowing what any setting is called. ``field`` is a machine key naming the
inline control that can fix the blocker; it is never shown as text.

The drift guard in ``tests/test_blockers.py`` runs every readiness builder and fails when one
emits an id this table does not explain.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from .node_tools import MIN_NODE_MAJOR


def unreachable_sentence(base_url: Optional[str] = None) -> str:
    """The one sentence for an app that could not be opened. The runner (with the address it
    tried) and the blocker table (without one) both build it here, so they cannot drift."""
    where = f" at {base_url}" if base_url else ""
    return f"Couldn't reach the app{where}. Start it, then run the test again."


BLOCKERS: Dict[str, Dict[str, Optional[str]]] = {
    "base_url": {
        "sentence": "Tests do not know which running copy of your app to open.",
        "field": "base_url",
    },
    "route_params": {
        "sentence": ("This page has an id in its address, and tests need a real one to open it."),
        "field": "route_params",
    },
    "input_values": {
        "sentence": "A form in this flow needs a test value to type, and none is set.",
        "field": "input_values",
    },
    "auth": {
        "sentence": ("No sign-in is set up, so tests run signed out. "
                     "That is fine if the flow needs no login."),
        "field": "auth",
    },
    "browser": {
        "sentence": "The browser that runs tests is not installed on this machine yet.",
        "field": None,
    },
    "app_unreachable": {
        "sentence": unreachable_sentence(),
        "field": None,
    },
    "npx_missing": {
        "sentence": ("Node is not installed, so tests cannot start. "
                     f"Install Node {MIN_NODE_MAJOR} or newer."),
        "field": None,
    },
}

_PARAM = re.compile(r"':([A-Za-z_][A-Za-z0-9_]*)'")
# repro_config.readiness: "needs a test value for <sel>, <sel> \u2014 set input_values..."
_INPUTS = re.compile(r"needs a test value for (.+?)(?: \u2014 |$)")
_ROUTE_PARAM = re.compile(r":[A-Za-z_][A-Za-z0-9_]*")


def _route_sentence(
    item: Dict[str, Any], footsteps: List[Dict[str, Any]]
) -> Tuple[str, Optional[str]]:
    names = _PARAM.findall(str(item.get("detail", "")))
    template = next(
        (str(s.get("route")) for s in footsteps or []
         if str(s.get("type", "")).lower() == "navigation"
         and _ROUTE_PARAM.search(str(s.get("route", "")))),
        None,
    )
    where = f" ({template})" if template else ""
    missing = ", ".join(names) if names else None
    if names == ["id"] or not names:
        return (f"This page has an id in its address{where}, and tests need a real one to open it.",
                missing)
    return (f"This page has changing parts in its address{where}, and tests need real values "
            "to open it.", missing)


def _names(ident: str, item: Dict[str, Any]) -> List[str]:
    """What the inline fix asks for: route param names, or the form fields needing values."""
    detail = str(item.get("detail", ""))
    if ident == "route_params":
        return _PARAM.findall(detail)
    if ident == "input_values":
        hit = _INPUTS.search(detail)
        return [s for s in hit.group(1).split(", ") if s] if hit else []
    return []


def explain(item: Dict[str, Any], footsteps: List[Dict[str, Any]]) -> Dict[str, Any]:
    """One readiness item in plain words: ``{id, sentence, missing, names, field}``.

    ``names`` lists what the inline fix asks for (route param names, form selectors).
    """
    ident = str(item.get("id", ""))
    entry = BLOCKERS.get(ident)
    if entry is None:
        return {"id": ident, "sentence": str(item.get("title", ident)),
                "missing": None, "names": [], "field": None}
    if ident == "route_params":
        sentence, missing = _route_sentence(item, footsteps)
        return {"id": ident, "sentence": sentence, "missing": missing,
                "names": _names(ident, item), "field": entry["field"]}
    return {"id": ident, "sentence": entry["sentence"], "missing": None,
            "names": _names(ident, item), "field": entry["field"]}
