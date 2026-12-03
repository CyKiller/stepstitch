"""The blocker table must explain every setup item the product can emit."""
from __future__ import annotations

from stepstitch_service.blockers import BLOCKERS, explain
from stepstitch_service.repro_config import ReproConfig, readiness
from stepstitch_service.runner import BrowserIdentity, browser_readiness_item

_FORBIDDEN = ("route_params", "PUT", "/admin", "STEPSTITCH_", "base_url", "input_values")

_STEPS = [
    {"type": "navigation", "route": "/orders/:id"},
    {"type": "input", "route": "/orders/:id", "target": "#note"},
]


def _emitted_ids() -> set:
    ids = set()
    for cfg in (None, ReproConfig()):
        ids |= {i["id"] for i in readiness(cfg, _STEPS)}
    ids |= {i["id"] for i in readiness(None, [])}
    ids.add(browser_readiness_item(BrowserIdentity(present=False))["id"])
    return ids


def test_every_readiness_id_is_explained():
    ids = _emitted_ids()
    assert {"base_url", "route_params", "input_values", "auth", "browser"} <= ids
    assert ids - set(BLOCKERS) == set()
    assert "npx_missing" in BLOCKERS
    assert "app_unreachable" in BLOCKERS


def test_route_params_sentence_names_the_template():
    item = next(i for i in readiness(None, _STEPS) if i["id"] == "route_params")
    out = explain(item, _STEPS)
    assert out["sentence"] == (
        "This page has an id in its address (/orders/:id), and tests need a real one to open it.")
    assert out["missing"] == "id" and out["field"] == "route_params"


def test_sentences_use_no_config_names():
    for ident, entry in BLOCKERS.items():
        for bad in _FORBIDDEN:
            assert bad not in str(entry["sentence"]), (ident, bad)
    for item in readiness(None, _STEPS):
        out = explain(item, _STEPS)
        assert not any(bad in out["sentence"] for bad in _FORBIDDEN), out


def test_browser_and_npx_have_no_inline_field():
    assert BLOCKERS["app_unreachable"]["field"] is None
    assert BLOCKERS["browser"]["field"] is None
    assert BLOCKERS["npx_missing"]["field"] is None
    assert explain(browser_readiness_item(BrowserIdentity(present=False)), [])["field"] is None


def test_the_node_sentence_names_the_runners_floor():
    """One Node floor: the blocker sentence says the version the demo runner checks for."""
    from stepstitch_service.blockers import BLOCKERS
    from stepstitch_service.host.demo_runner import MIN_NODE_MAJOR as runner_floor
    from stepstitch_service.node_tools import MIN_NODE_MAJOR

    assert runner_floor == MIN_NODE_MAJOR == 20
    assert f"Install Node {MIN_NODE_MAJOR} or newer." in BLOCKERS["npx_missing"]["sentence"]
