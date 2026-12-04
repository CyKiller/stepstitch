"""The API reference cannot drift from the router.

``docs/api/openapi.json`` is generated from ``create_stepstitch_router`` by
``scripts/build_api_reference.py``. ``docs/api-reference.md`` is written by hand around it. Three
things are held to the code here:

- the committed JSON against a fresh build: paths, methods, parameters, request bodies;
- every route named in the markdown, with the credential it asks for;
- the agent scopes the markdown states, against the scope table the host enforces.

What is not compared: ``info.version``, descriptions, titles, and the generated schema names.
Those change with a package release or a FastAPI or Pydantic upgrade and say nothing about the
contract. ``copilot/openapi-v2.json`` is the separate 13-path agent contract; it is not read here.
"""
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
COMMITTED = REPO / "docs" / "api" / "openapi.json"
REFERENCE = REPO / "docs" / "api-reference.md"
BASE = "/api/stepstitch/v1"


def _load_builder():
    spec = importlib.util.spec_from_file_location(
        "build_api_reference", REPO / "scripts" / "build_api_reference.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


builder = _load_builder()


def _resolve(doc, node):
    """Follow a ``$ref`` into ``components`` so schemas compare by content, not by name."""
    seen = 0
    while isinstance(node, dict) and "$ref" in node and seen < 10:
        target = doc
        for part in node["$ref"].lstrip("#/").split("/"):
            target = target[part]
        node = target
        seen += 1
    return node


def _shape(doc, node):
    """A schema reduced to what a caller can observe: names, types, requiredness, enums.
    Titles, descriptions and examples are dropped on purpose."""
    node = _resolve(doc, node)
    if isinstance(node, list):
        return [_shape(doc, n) for n in node]
    if not isinstance(node, dict):
        return node
    keep = {}
    for key, value in node.items():
        if key in ("title", "description", "examples", "example"):
            continue
        if key == "properties":
            keep[key] = {name: _shape(doc, sub) for name, sub in sorted(value.items())}
        elif key == "required":
            keep[key] = sorted(value)
        else:
            keep[key] = _shape(doc, value)
    return keep


def _parameters(doc, op):
    out = []
    for param in op.get("parameters", []):
        param = _resolve(doc, param)
        out.append((param["in"], param["name"], bool(param.get("required")),
                    json.dumps(_shape(doc, param.get("schema", {})), sort_keys=True)))
    return sorted(out)


def _body(doc, op):
    body = op.get("requestBody")
    if not body:
        return None
    body = _resolve(doc, body)
    content = body.get("content", {})
    return {
        "required": bool(body.get("required")),
        "content": {kind: _shape(doc, media.get("schema", {}))
                    for kind, media in sorted(content.items())},
    }


def _contract(doc):
    out = {}
    for method, path in builder.operations(doc):
        op = doc["paths"][path][method.lower()]
        out[(method, path)] = {"parameters": _parameters(doc, op), "body": _body(doc, op)}
    return out


def test_committed_openapi_matches_the_router():
    assert COMMITTED.exists(), "run scripts/build_api_reference.py"
    committed = json.loads(COMMITTED.read_text(encoding="utf-8"))
    fresh = builder.build_openapi()

    assert builder.operations(committed) == builder.operations(fresh), (
        "routes added or removed; run scripts/build_api_reference.py and update "
        "docs/api-reference.md")
    old, new = _contract(committed), _contract(fresh)
    changed = sorted(f"{m} {p}" for (m, p) in new if old[(m, p)] != new[(m, p)])
    assert not changed, (
        "parameters or request bodies changed; run scripts/build_api_reference.py: "
        + ", ".join(changed))


def test_committed_openapi_is_written_canonically():
    raw = COMMITTED.read_bytes()
    assert b"\r" not in raw, "the committed JSON must use LF line endings"
    assert raw.endswith(b"\n") and not raw.endswith(b"\n\n")
    doc = json.loads(raw.decode("utf-8"))
    assert raw.decode("utf-8") == builder.canonical_json(doc), (
        "the committed JSON must be sorted-key, two-space indented")


def test_the_builder_does_not_depend_on_the_machine():
    first = builder.canonical_json(builder.build_openapi())
    second = builder.canonical_json(builder.build_openapi())
    assert first == second
    doc = json.loads(first)
    assert doc["info"]["title"] == "StepStitch API"
    assert all(path.startswith(BASE) for path in doc["paths"])


def _reference_text():
    assert REFERENCE.exists(), "docs/api-reference.md is missing"
    return REFERENCE.read_text(encoding="utf-8")


_ROW = re.compile(r"^\|\s*`(GET|POST|PUT|PATCH|DELETE)\s+(/[^`]*)`\s*\|(.*)\|\s*$", re.M)


def _rows():
    """Every table row of the form ``| `METHOD /path` | credential | agent scopes | ... |``."""
    rows = {}
    for method, path, rest in _ROW.findall(_reference_text()):
        cells = [c.strip().strip("`") for c in rest.split("|")]
        rows[(method, path)] = cells
    return rows


def test_every_route_is_in_the_reference():
    text = _reference_text()
    committed = json.loads(COMMITTED.read_text(encoding="utf-8"))
    rows = _rows()
    missing = []
    for method, full in builder.operations(committed):
        short = full[len(BASE):]
        if short not in text or (method, short) not in rows:
            missing.append(f"{method} {short}")
    assert not missing, "docs/api-reference.md has no table row for: " + ", ".join(missing)
    known = {(m, p[len(BASE):]) for m, p in builder.operations(committed)}
    stale = sorted(f"{m} {p}" for (m, p) in rows if (m, p) not in known and p.startswith("/")
                   and not p.startswith("/admin") and p not in _HOST_PATHS)
    assert not stale, "the reference lists routes the router does not have: " + ", ".join(stale)


# Routes the host mounts outside the v1 router. They are listed in the hand-written section.
_HOST_PATHS = {"/healthz", "/metrics", "/dashboard"}

_CREDENTIAL_WORDS = {
    ("ingest",): "ingest",
    ("admin",): "admin",
    ("destructive",): "destructive admin",
    ("admin", "ingest"): "admin or ingest",
}


def test_the_credential_stated_for_each_route_is_the_one_it_asks_for():
    wrong = []
    for (method, path), names in builder.route_credentials().items():
        cells = _rows().get((method, path))
        assert cells, f"no row for {method} {path}"
        expected = _CREDENTIAL_WORDS[tuple(names)]
        if cells[0] != expected:
            wrong.append(f"{method} {path}: says {cells[0]!r}, code asks for {expected!r}")
    assert not wrong, "\n".join(wrong)


def test_the_agent_scopes_stated_for_each_route_match_the_scope_table():
    from stepstitch_service.host.agents import SCOPES, scope_allows

    wrong = []
    for (method, path), cells in _rows().items():
        if path.startswith("/admin") or path in _HOST_PATHS:
            continue
        allowed = [s for s in SCOPES if scope_allows(s, method, BASE + path.split("?")[0])]
        stated = [] if cells[1] in ("none", "") else [s.strip() for s in cells[1].split(",")]
        if stated != allowed:
            wrong.append(f"{method} {path}: says {stated}, rules allow {allowed}")
    assert not wrong, "\n".join(wrong)


def test_reference_examples_parse_as_json():
    blocks = re.findall(r"```json\n(.*?)```", _reference_text(), flags=re.S)
    assert blocks, "the reference should carry response examples"
    for block in blocks:
        try:
            json.loads(block)
        except ValueError as exc:  # pragma: no cover - the message is the point
            pytest.fail(f"an example is not valid JSON ({exc}):\n{block}")


def test_the_event_types_in_the_reference_are_the_ones_the_feed_emits():
    from stepstitch_service.events import EVENT_TYPES

    text = _reference_text()
    for kind in EVENT_TYPES:
        assert f"`{kind}`" in text, f"event type {kind} is not documented"
    documented = set(re.findall(r"^\| `((?:report|test|fix|link)\.[a-z_]+)` \|", text, re.M))
    assert documented == set(EVENT_TYPES)
    assert "test.written" in text, "the reference must say why there is no test.written event"


def test_the_reference_shows_example_values_that_are_obviously_fake():
    text = _reference_text()
    assert "example.test" in text
    assert "—" not in text, "no em dashes in the reference"
