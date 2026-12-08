"""The headless console example speaks only the real API and renders safely.

``examples/headless-console`` is a page and a script a team can copy to start its own
console. These tests keep it honest: every route its script names exists in the generated
OpenAPI file, it never uses the DOM and storage calls the README promises to avoid, and the
requests it makes answer 200 against the in-process app with the credentials the README
recommends. When node is present the script's pure functions run on real responses.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from server.audit import make_db_audit
from server.auth import build_auth
from server.host import build_app
from server.localdb import build_local_db_callables, connect_local

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "headless-console"
SCRIPT = EXAMPLE / "console.js"
PAGE = EXAMPLE / "index.html"
README = EXAMPLE / "README.md"
OPENAPI = ROOT / "docs" / "api" / "openapi.json"

ADMIN = "admin-secret"
INGEST = "ingest-secret"
_PFX = "/api/stepstitch/v1"
_PAYLOAD = {
    "app_id": "checkout-web",
    "footsteps": [{"timestamp": "t", "type": "api_error", "route": "/cart",
                   "label": "[masked]", "metadata": {"status": 500}}],
    "metadata": {"sdk_version": "0.4.0"},
}
LINK = {"kind": "pull_request", "label": "Fix the pay button",
        "url": "https://git.example.test/pr/12", "status": "claimed_fixed"}


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _bearer(tok):
    return {"Authorization": f"Bearer {tok}"}


def _routes_in_script() -> set:
    """Every string literal in the script that looks like a route, with the prefix added.

    The script keeps its routes in one table of string literals. A new call to a route is
    a new literal, so it lands here and is checked against the generated OpenAPI file."""
    source = _text(SCRIPT)
    literals = re.findall(r"""["'](/[A-Za-z0-9_{}/\-.]+)["']""", source)
    return {lit for lit in literals if lit != _PFX and len(lit) > 1}


def test_the_example_files_exist_and_use_lf():
    for path in (PAGE, SCRIPT, README):
        raw = path.read_bytes()
        assert raw.count(b"\r\n") == 0, f"{path.name} has CRLF line endings"
        assert raw.endswith(b"\n"), f"{path.name} has no trailing newline"


def test_every_route_the_script_calls_exists_in_the_openapi_file():
    paths = json.loads(_text(OPENAPI))["paths"]
    routes = _routes_in_script()
    # The three the example is built on. If a refactor loses one, say so here.
    assert {"/shapes", "/events", "/session/{trace_id}/links"} <= routes
    for route in routes:
        full = _PFX + route
        assert full in paths, f"console.js names {route}, which the API does not have"
        assert "get" in paths[full], f"console.js reads {route}, which has no GET"


def test_the_script_only_reads():
    source = _text(SCRIPT)
    methods = set(re.findall(r"""method\s*:\s*["'](\w+)["']""", source))
    assert methods <= {"GET"}, f"the example is read-only, found {methods}"
    assert len(re.findall(r"\bfetch\(", source)) == 1, "all requests go through one function"


def test_nothing_is_stored_and_no_html_is_built_from_data():
    banned = ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write",
              "localStorage", "sessionStorage", "document.cookie", "indexedDB", "eval(",
              "new Function")
    for path in (SCRIPT, PAGE):
        text = _text(path)
        for word in banned:
            assert word not in text, f"{path.name} uses {word}"


def test_the_page_pulls_nothing_from_outside():
    page = _text(PAGE)
    assert not re.search(r"""(src|href)\s*=\s*["']\s*(https?:)?//""", page)
    assert "@import" not in page and "url(http" not in page
    scripts = re.findall(r"<script[^>]*>", page)
    assert scripts and all('src="console.js"' in s for s in scripts)
    assert "<link" not in page
    assert "onclick" not in page.lower() and "onload" not in page.lower()


def test_links_become_anchors_only_for_http_and_https_with_a_safe_rel():
    source = _text(SCRIPT)
    assert "noopener noreferrer" in source and "_blank" in source


def test_the_readme_states_the_facts_the_code_decides():
    readme = _text(README)
    for route in ("/shapes", "/events", "/session/{trace_id}/links"):
        assert route in readme
    assert "test.written" in readme            # says the feed does not emit it
    assert "repros" in readme                  # names the least privileged agent scope
    assert "CORS" in readme
    assert "localStorage" in readme or "memory" in readme
    assert "—" not in readme              # no em dashes


def _stack(tmp_path):
    conn = connect_local(tmp_path / "local.db")
    execute, fetchone, fetchall = build_local_db_callables(conn)
    get_user_id, require_admin = build_auth(ADMIN, INGEST)
    app = build_app(
        get_user_id=get_user_id, require_admin=require_admin,
        execute=execute, fetchone=fetchone, fetchall=fetchall,
        audit=make_db_audit(execute), admin_token=ADMIN, ingest_token=INGEST)
    return TestClient(app), conn


def _agent(client, name, scope):
    r = client.post("/admin/agents", json={"name": name, "scope": scope},
                    headers=_bearer(ADMIN))
    assert r.status_code == 200, r.text
    return r.json()["token"]


def _seed(client):
    tid = client.post(f"{_PFX}/session", json=_PAYLOAD,
                      headers=_bearer(INGEST)).json()["trace_id"]
    assert client.post(f"{_PFX}/session/{tid}/links", json=LINK,
                       headers=_bearer(ADMIN)).status_code == 200
    return tid


def _the_calls_the_script_makes(client, token, tid):
    """The same GETs, in the same shapes, as console.js. Returns shapes, events, links."""
    shapes = client.get(f"{_PFX}/shapes", headers=_bearer(token))
    events = client.get(f"{_PFX}/events", params={"limit": 200}, headers=_bearer(token))
    links = client.get(f"{_PFX}/session/{tid}/links", headers=_bearer(token))
    return shapes, events, links


def test_the_admin_token_builds_the_whole_queue(tmp_path):
    client, conn = _stack(tmp_path)
    tid = _seed(client)
    shapes, events, links = _the_calls_the_script_makes(client, ADMIN, tid)
    assert (shapes.status_code, events.status_code, links.status_code) == (200, 200, 200)
    shape = shapes.json()["shapes"][0]
    for key in ("shape_id", "plain_summary", "stage", "occurrences", "apps", "trace_ids",
                "newest_link"):
        assert key in shape, key
    assert shape["apps"][0]["name"] == "checkout-web"
    assert tid in shape["trace_ids"]
    for key in ("label", "url", "status", "kind"):
        assert key in shape["newest_link"], key
    body = events.json()
    assert body["next"]
    for event in body["events"]:
        for key in ("id", "type", "at", "trace_id", "app_id", "stage"):
            assert key in event, key
    again = client.get(f"{_PFX}/events", params={"after": body["next"], "limit": 50},
                       headers=_bearer(ADMIN))
    assert again.status_code == 200 and again.json()["events"] == []
    assert links.json()["links"][0]["url"] == LINK["url"]
    conn.close()


def test_a_repros_agent_reads_events_and_links_but_not_shapes(tmp_path):
    client, conn = _stack(tmp_path)
    tid = _seed(client)
    token = _agent(client, "console", "repros")
    shapes, events, links = _the_calls_the_script_makes(client, token, tid)
    assert shapes.status_code == 403            # /shapes is not in the agent scope table
    assert events.status_code == 200 and links.status_code == 200
    body = events.json()
    types = [e["type"] for e in body["events"]]
    assert types[0] == "report.received" and "link.updated" in types
    assert body["events"][0]["app_id"] == "checkout-web"
    link = links.json()["links"][0]
    for key in ("label", "url", "status", "kind"):
        assert key in link, key
    # A scope below repros reads neither, so repros is the least that works.
    low = _agent(client, "too-low", "summaries")
    assert client.get(f"{_PFX}/events", headers=_bearer(low)).status_code == 403
    assert client.get(f"{_PFX}/session/{tid}/links", headers=_bearer(low)).status_code == 403
    conn.close()


def test_a_wrong_token_is_refused(tmp_path):
    client, conn = _stack(tmp_path)
    _seed(client)
    for route in ("/shapes", "/events"):
        assert client.get(_PFX + route, headers=_bearer("nope")).status_code in (401, 403)
    conn.close()


NODE = shutil.which("node")


def _node(script: str, payload: dict) -> dict:
    harness = (
        "const vm = require('vm');\n"
        "const mod = { exports: {} };\n"
        "// The repo is an ES module project, so load the classic script in a sandbox.\n"
        "vm.runInNewContext(require('fs').readFileSync(process.argv[1], 'utf8'),\n"
        "  { module: mod, URL });\n"
        "const c = mod.exports;\n"
        "let raw = '';\n"
        "process.stdin.on('data', d => raw += d);\n"
        "process.stdin.on('end', () => {\n"
        "  const input = JSON.parse(raw);\n"
        f"  const out = (function (c, input) {{ {script} }})(c, input);\n"
        "  process.stdout.write(JSON.stringify(out));\n"
        "});\n"
    )
    proc = subprocess.run([NODE, "-e", harness, str(SCRIPT)], input=json.dumps(payload),
                          capture_output=True, text=True, timeout=30, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


@pytest.mark.skipif(NODE is None, reason="needs node to run the example's functions")
def test_the_pure_functions_read_real_responses(tmp_path):
    client, conn = _stack(tmp_path)
    tid = _seed(client)
    shapes, events, links = _the_calls_the_script_makes(client, ADMIN, tid)
    out = _node(
        "return {"
        " queue: c.queueFromShapes(input.shapes),"
        " fromEvents: c.queueFromEvents(input.events.events),"
        " cursor: c.nextCursor('old', input.events),"
        " keep: c.nextCursor('old', {events: [], next: null}),"
        " url: c.buildUrl('http://127.0.0.1:8321/', '/session/{trace_id}/links',"
        "   {trace_id: 'a b'}, {limit: 5}),"
        " bad: c.buildUrl('javascript:alert(1)', '/events', {}, {}),"
        "};",
        {"shapes": shapes.json(), "events": events.json()})
    row = out["queue"][0]
    assert row["traceId"] == tid
    assert row["app"] == "checkout-web"
    assert row["stage"] and row["summary"]
    assert row["link"]["url"] == LINK["url"] and row["link"]["label"] == LINK["label"]
    assert out["fromEvents"][0]["traceId"] == tid
    assert out["fromEvents"][0]["app"] == "checkout-web"
    assert out["cursor"] == events.json()["next"]
    assert out["keep"] == "old"
    assert out["url"] == ("http://127.0.0.1:8321/api/stepstitch/v1/session/a%20b/links"
                          "?limit=5")
    assert out["bad"] is None
    conn.close()


@pytest.mark.skipif(NODE is None, reason="needs node to run the example's functions")
def test_only_http_and_https_addresses_can_become_anchors():
    out = _node(
        "return input.map(u => c.isHttpUrl(u));",
        ["https://git.example.test/pr/1", "http://git.example.test/pr/1",
         "javascript:alert(1)", "data:text/html,x", "//evil.example.test/x", "/relative",
         "", None, "ftp://files.example.test/x", " https://git.example.test/"])
    assert out == [True, True, False, False, False, False, False, False, False, False]


@pytest.mark.skipif(NODE is None, reason="needs node to run the example's functions")
def test_fixed_failures_are_not_in_the_open_queue():
    shapes = {"shapes": [
        {"shape_id": "shp_a", "plain_summary": "A", "stage": "fixed", "occurrences": 9,
         "apps": [{"id": "x", "name": "x", "count": 9}], "trace_ids": ["t1"],
         "newest_link": None},
        {"shape_id": "shp_b", "plain_summary": "B", "stage": "untriaged", "occurrences": 2,
         "apps": [], "trace_ids": ["t2"], "newest_link": None},
    ]}
    out = _node("return c.queueFromShapes(input);", shapes)
    assert [r["id"] for r in out] == ["shp_b"]
    assert out[0]["app"] == "" and out[0]["link"] is None
