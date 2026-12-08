# ruff: noqa: E501  (the embedded JavaScript has long lines)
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
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from stepstitch_service.events import SETTLE_SECONDS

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


def test_every_request_names_a_route_from_the_table_and_no_route_is_built_by_hand():
    """api() is the one caller of fetch, and its route argument is always ROUTES.<name>.

    The route table holds plain string literals. Nothing may build a path from pieces, so
    the literal check above sees every route the script can call."""
    source = _text(SCRIPT)
    assert "`" not in source, "template literals can build a route the literal check misses"
    calls = re.findall(r"(?<!function )\bapi\(\s*\w+\s*,\s*([^,)]+?)\s*,", source)
    assert len(calls) >= 4, calls
    for route_arg in calls:
        assert re.fullmatch(r"ROUTES\.(shapes|events|links)", route_arg), route_arg
    table = re.search(r"var ROUTES = \{(.*?)\};", source, re.S).group(1)
    for value in re.findall(r":\s*(.+?)\s*,?\s*$", table, re.M):
        assert re.fullmatch(r"""["'][^"']+["']""", value), f"ROUTES holds a non-literal: {value}"
    assert source.count("buildUrl(") == 2, "buildUrl is defined once and called once, by api"


def test_nothing_is_stored_and_no_html_is_built_from_data():
    banned = ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write",
              "localStorage", "sessionStorage", "document.cookie", "indexedDB", "eval(",
              "new Function", "Reflect", "Proxy", "XMLHttpRequest", "sendBeacon", "WebSocket",
              "EventSource", "importScripts", "setAttribute", "__proto__", "constructor",
              "execCommand", "document.domain", "postMessage", "window.open", "location.href",
              "location.assign", "location.replace", "srcdoc", "createContextualFragment",
              "DOMParser")
    for path in (SCRIPT, PAGE):
        text = _text(path)
        for word in banned:
            assert word not in text, f"{path.name} uses {word}"
    source = _text(SCRIPT)
    # The Function constructor called without new, and a property reached by a computed
    # name: el["inner" + "HTML"], el[name + "x"], this[...], window[...].
    assert not re.search(r"\bFunction\s*\(", source)
    assert not re.search(r"[\w$)\]]\s*\[[^\]\n]*[\"'`]", source), "a bracket access with a string in it"
    assert not re.search(r"\b(window|globalThis|self|root|this|document)\s*\[", source)
    assert not re.search(r"\bwith\s*\(", source)
    assert not re.search(r"\.(innerHTML|outerHTML|srcdoc|onclick|onload|onerror)\b", source)
    # The only properties the script sets on the nodes it makes.
    assigned = set(re.findall(r"\b(?:node|a|cell)\.(\w+)\s*=[^=]", source))
    assert assigned <= {"textContent", "className", "href", "target", "rel", "colSpan"}, assigned


def test_the_page_pulls_nothing_from_outside():
    page = _text(PAGE)
    assert not re.search(r"""(src|href)\s*=\s*["']\s*(https?:)?//""", page)
    assert "@import" not in page and "url(http" not in page
    scripts = re.findall(r"<script[^>]*>", page)
    assert scripts and all('src="console.js"' in s for s in scripts)
    assert "<link" not in page
    assert "onclick" not in page.lower() and "onload" not in page.lower()


def test_the_page_has_a_csp_and_no_form_around_the_token():
    page = _text(PAGE)
    meta = re.search(r'<meta http-equiv="Content-Security-Policy" content="([^"]+)"', page)
    assert meta, "the page has no Content-Security-Policy meta tag"
    policy = {d.split()[0]: d.split()[1:] for d in meta.group(1).split(";") if d.strip()}
    assert policy["default-src"] == ["'none'"]
    assert policy["script-src"] == ["'self'"]       # no inline script, no eval
    assert policy["connect-src"] == ["'self'"]      # the page's own origin, which is the only
    assert "'unsafe-eval'" not in meta.group(1)     # origin the host's missing CORS allows
    assert policy["base-uri"] == ["'none'"] and policy["form-action"] == ["'none'"]
    assert "<form" not in page.lower()
    assert re.search(r'<input id="token" type="password"', page)


def test_the_readme_states_the_facts_the_code_decides():
    readme = _text(README)
    for route in ("/shapes", "/events", "/session/{trace_id}/links"):
        assert route in readme
    assert "test.written" in readme            # says the feed does not emit it
    assert "repros" in readme                  # names the least privileged agent scope
    assert "CORS" in readme
    assert "localStorage" in readme or "memory" in readme
    assert "—" not in readme              # no em dashes
    assert "bind 127.0.0.1" in readme and "http://127.0.0.1:8080 {" in readme
    assert "repository" in readme and "example to adapt" in readme
    assert "Catching up" in readme and "Link not looked up" in readme
    assert "fix.verified" in readme and "401" in readme


def _after_the_settle_wait():
    """The feed hands out an event once it is SETTLE_SECONDS old. These tests read right
    after writing, so the host's clock reads a moment past that wait."""
    return datetime.now(timezone.utc) + timedelta(seconds=SETTLE_SECONDS + 1)


def _stack(tmp_path):
    conn = connect_local(tmp_path / "local.db")
    execute, fetchone, fetchall = build_local_db_callables(conn)
    get_user_id, require_admin = build_auth(ADMIN, INGEST)
    app = build_app(
        get_user_id=get_user_id, require_admin=require_admin,
        execute=execute, fetchone=fetchone, fetchall=fetchall,
        audit=make_db_audit(execute), admin_token=ADMIN, ingest_token=INGEST,
        clock=_after_the_settle_wait)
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
        assert client.get(_PFX + route, headers=_bearer("nope")).status_code == 401
    conn.close()


NODE = shutil.which("node")

# Helpers every node test can use: a fake page, fake timers and a fake host.
_JS_HELPERS = r"""
const settle = () => new Promise(r => setImmediate(r));
const PFX = '/api/stepstitch/v1';
const pathOf = u => new URL(u).pathname.replace(PFX, '');
const res = (status, body) => Promise.resolve({
  ok: status < 300, status,
  json: () => body === undefined ? Promise.reject(new SyntaxError('not json')) : Promise.resolve(body)
});
function makeUi() {
  const ui = { status: null, bad: false, queue: null, queueDraws: 0, catchUps: [], caught: 0,
               stamps: [], events: 0, warning: '', mode: null, cleared: 0, order: [] };
  ui.clear = () => { ui.cleared++; };
  ui.setStatus = (t, bad) => { ui.status = t; ui.bad = !!bad; };
  ui.setWarning = t => { ui.warning = t; };
  ui.stamp = t => { ui.stamps.push(t); };
  ui.setMode = m => { ui.mode = m; };
  ui.renderQueue = rows => { ui.queue = rows; ui.queueDraws++; ui.order.push('queue'); };
  ui.renderEvents = ev => { ui.events += ev.length; };
  ui.catchUp = (n, hide) => { ui.catchUps.push([n, hide]); ui.order.push('catch'); };
  ui.caughtUp = () => { ui.caught++; ui.order.push('caught'); };
  return ui;
}
function makeEnv() {
  const env = { timers: [], next: 1, pageOrigin: null };
  env.setTimeout = (fn, ms) => { const t = { id: env.next++, fn, ms, off: false, ran: false }; env.timers.push(t); return t.id; };
  env.clearTimeout = id => { const t = env.timers.find(x => x.id === id); if (t) t.off = true; };
  env.pending = () => env.timers.filter(t => !t.off && !t.ran);
  env.runNext = async () => {
    const t = env.pending()[0];
    if (!t) return null;
    t.ran = true;
    await t.fn();
    await settle();
    return t.ms;
  };
  return env;
}
// A fake host. `events` is read live, so a test can push more. `opts` can override the routes.
function fakeHost(events, opts) {
  opts = opts || {};
  const log = [];
  const host = (u, o) => {
    const url = new URL(u);
    const p = pathOf(u);
    log.push({ path: p, method: o.method, auth: o.headers.Authorization,
               limit: url.searchParams.get('limit'), after: url.searchParams.get('after') });
    if (p === '/shapes') return opts.shapes ? opts.shapes() : res(403, {});
    if (p === '/events') {
      if (opts.events) { const r = opts.events(); if (r) return r; }
      const after = url.searchParams.get('after');
      const start = after === null ? 0 : Number(after);
      const slice = events.slice(start, start + Number(url.searchParams.get('limit')));
      return res(200, { events: slice, next: slice.length ? String(start + slice.length) : null });
    }
    if (p.startsWith('/session/')) return opts.links ? opts.links(p) : res(200, { links: [] });
    return res(404, {});
  };
  host.log = log;
  return host;
}
const received = (i) => ({ id: 'r' + i, type: 'report.received', trace_id: 't' + i, app_id: 'a', stage: 'untriaged' });
const verified = (i) => ({ id: 'v' + i, type: 'fix.verified', trace_id: 't' + i, app_id: 'a', stage: 'fixed' });
const shapesBody = [{ shape_id: 's1', plain_summary: 'Pay button', stage: 'reproduced', occurrences: 3,
                      apps: [{ id: 'a', name: 'a', count: 3 }], trace_ids: ['t0'], newest_link: null }];
"""


def _node(script: str, payload=None):
    """Run ``script`` (the body of an async function) against console.js in a sandbox.

    The script gets ``c`` (the script's exports), ``input`` and ``hooks``. Set
    ``hooks.fetch`` to the fake host the script's one ``fetch`` call should reach."""
    harness = (
        "const vm = require('vm');\n"
        "const mod = { exports: {} };\n"
        "const hooks = { fetch: null };\n"
        + _JS_HELPERS +
        "// The repo is an ES module project, so load the classic script in a sandbox.\n"
        "vm.runInNewContext(require('fs').readFileSync(process.argv[1], 'utf8'),\n"
        "  { module: mod, URL, fetch: (u, o) => hooks.fetch(u, o) });\n"
        "const c = mod.exports;\n"
        "let raw = '';\n"
        "process.stdin.on('data', d => raw += d);\n"
        "process.stdin.on('end', async () => {\n"
        "  try {\n"
        "    const input = JSON.parse(raw);\n"
        f"    const out = await (async function (c, input, hooks) {{ {script} }})(c, input, hooks);\n"
        "    process.stdout.write(JSON.stringify(out));\n"
        "  } catch (e) { process.stderr.write(String(e && e.stack || e)); process.exit(1); }\n"
        "});\n"
    )
    proc = subprocess.run([str(NODE), "-e", harness, str(SCRIPT)], input=json.dumps(payload),
                          capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


needs_node = pytest.mark.skipif(NODE is None, reason="needs node to run the example's functions")


@needs_node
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


@needs_node
def test_only_http_and_https_addresses_can_become_anchors():
    out = _node(
        "return input.map(u => c.isHttpUrl(u));",
        ["https://git.example.test/pr/1", "http://git.example.test/pr/1",
         "javascript:alert(1)", "data:text/html,x", "//evil.example.test/x", "/relative",
         "", None, "ftp://files.example.test/x", " https://git.example.test/"])
    assert out == [True, True, False, False, False, False, False, False, False, False]


@needs_node
def test_a_link_node_is_an_anchor_only_for_http_and_https_with_a_safe_rel():
    out = _node(
        r"""
        const doc = { createElement: tag => ({ tag, children: [], textContent: '', className: '',
                      appendChild(n) { this.children.push(n); } }) };
        const el = c.makeEl(doc);
        const anchors = n => [n].concat(n.children.flatMap(function f(k) { return [k].concat(k.children.flatMap(f)); })).filter(x => x.tag === 'a');
        const mk = url => anchors(c.linkNode(el, { kind: 'pull_request', label: 'Fix', url, status: 'x' }));
        const good = mk('https://git.example.test/pr/1')[0];
        return { good: { href: good.href, target: good.target, rel: good.rel },
                 js: mk('javascript:alert(1)').length, data: mk('data:text/html,x').length,
                 rel: mk('//evil.example.test/x').length,
                 none: c.linkNode(el, null).textContent, unread: c.linkNode(el, undefined).textContent };
        """)
    assert out["good"] == {"href": "https://git.example.test/pr/1", "target": "_blank",
                           "rel": "noopener noreferrer"}
    assert (out["js"], out["data"], out["rel"]) == (0, 0, 0)
    assert out["none"] == "No link yet" and out["unread"] == "Link not looked up"


@needs_node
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


@needs_node
def test_the_address_keeps_its_path_and_plain_http_to_another_machine_is_flagged():
    out = _node(
        "return {"
        " prefixed: c.buildUrl('https://proxy.example.test/stepstitch/', '/events', {}, {}),"
        " plain: c.buildUrl('http://127.0.0.1:8321', '/events', {}, {}),"
        " remote: ['http://10.0.0.5:8321', 'http://host.example.test', 'https://host.example.test',"
        "   'http://127.0.0.1:8321', 'http://localhost:8321', 'http://[::1]:8321',"
        "   'http://app.localhost', 'ftp://x'].map(u => c.insecureRemote(u)) };")
    assert out["prefixed"] == "https://proxy.example.test/stepstitch/api/stepstitch/v1/events"
    assert out["plain"] == "http://127.0.0.1:8321/api/stepstitch/v1/events"
    assert out["remote"] == [True, True, False, False, False, False, False, False]


# ---- fallback queue: a fixed report stays fixed (the example's half of the I2 finding) ----


@needs_node
def test_a_report_is_fixed_once_a_fix_verified_event_arrived_whatever_came_later():
    out = _node(
        r"""
        const rec = { id: 'r', type: 'report.received', trace_id: 't', app_id: 'a', stage: 'untriaged' };
        const ver = { id: 'v', type: 'fix.verified', trace_id: 't', app_id: 'a', stage: 'fixed' };
        const claimed = { id: 'c', type: 'fix.claimed', trace_id: 't', app_id: 'a', stage: 'reproduced' };
        const link = { id: 'l', type: 'link.updated', trace_id: 't', app_id: 'a', stage: null };
        const frozen = { id: 'f', type: 'test.failed_as_reported', trace_id: 't', app_id: 'a', stage: 'reproduced' };
        const bad = { id: 'p', type: 'fix.failed_proof', trace_id: 't', app_id: 'a', stage: 'fix_failed' };
        return {
          afterClaim: c.queueFromEvents([rec, ver, claimed, link]).length,
          afterLink: c.queueFromEvents([rec, ver, link, claimed, frozen]).length,
          claimedFirst: c.queueFromEvents([rec, claimed]).map(r => r.stage),
          reopened: c.queueFromEvents([rec, ver, bad]).map(r => r.stage),
          reverified: c.queueFromEvents([rec, ver, bad, ver]).length,
          counts: c.queueFromEvents([rec, claimed, link]).map(r => r.count),
        };
        """)
    assert out["afterClaim"] == 0 and out["afterLink"] == 0
    assert out["claimedFirst"] == ["reproduced"]
    assert out["reopened"] == ["fix_failed"]       # only a failed proof reopens a fixed report
    assert out["reverified"] == 0
    assert out["counts"] == [3]


# ---- catching up (I1) ----


@needs_node
def test_a_deep_feed_is_read_to_its_end_and_the_partial_queue_is_never_shown_as_current():
    out = _node(
        r"""
        const events = [];
        for (let i = 0; i < 3010; i++) events.push(received(i));      // 3010 reports
        for (let i = 0; i < 2990; i++) events.push(verified(i));      // 2990 of them fixed
        const host = fakeHost(events);                                // /shapes answers 403
        hooks.fetch = host;
        const ui = makeUi(), env = makeEnv();
        const ctl = c.makeController(ui, env);
        await ctl.connect('http://h.example.test', 'tok', 10);
        const perTick = [host.log.filter(r => r.path === '/events').length];
        let mark = perTick[0];
        while (ui.caught === 0 && env.pending().length) {
          const ms = await env.runNext();
          const n = host.log.filter(r => r.path === '/events').length;
          perTick.push(n - mark); mark = n;
          if (ui.caught === 0) { if (ms > 100) throw new Error('slow tick while behind: ' + ms); }
        }
        const firstCaught = ui.order.indexOf('caught');
        return {
          perTick, limits: [...new Set(host.log.filter(r => r.path === '/events').map(r => r.limit))],
          catchUps: ui.catchUps, drawnBeforeCaught: ui.order.slice(0, firstCaught).includes('queue'),
          queue: ui.queue.map(r => r.id), stamps: ui.stamps, status: ui.status, bad: ui.bad,
          mode: ui.mode,
        };
        """)
    assert max(out["perTick"]) <= 5, "a tick reads a bounded number of pages"
    assert sum(out["perTick"]) == 31 and len(out["perTick"]) == 7
    assert out["limits"] == ["200"], "catch-up runs at full page size"
    reads = [n for n, _ in out["catchUps"]]
    assert reads == sorted(reads) and reads[-1] == 6000 and len(reads) == 6
    assert all(hide is True for _, hide in out["catchUps"])
    assert out["drawnBeforeCaught"] is False, "no per-report queue while the feed is partial"
    assert out["queue"] == [f"t{i}" for i in range(3009, 2989, -1)]    # the 20 open reports
    assert out["mode"] == "events" and not out["bad"] and out["status"] == "Connected."
    assert any("Caught up after 6000 events" in s for s in out["stamps"])


@needs_node
def test_with_an_admin_token_the_queue_stays_current_while_the_feed_is_read():
    out = _node(
        r"""
        const events = [];
        for (let i = 0; i < 1300; i++) events.push(received(i));
        hooks.fetch = fakeHost(events, { shapes: () => res(200, { shapes: shapesBody }) });
        const ui = makeUi(), env = makeEnv();
        const ctl = c.makeController(ui, env);
        await ctl.connect('http://h.example.test', 'tok', 10);
        const midway = { draws: ui.queueDraws, hides: ui.catchUps.map(x => x[1]) };
        while (ui.caught === 0) await env.runNext();
        return { midway, final: ui.queue.map(r => r.id), mode: ui.mode };
        """)
    assert out["midway"]["draws"] == 1 and out["midway"]["hides"] == [False]
    assert out["final"] == ["s1"] and out["mode"] == "shapes"


@needs_node
def test_a_burst_of_new_events_is_read_to_the_end_before_the_queue_is_drawn_again():
    out = _node(
        r"""
        const events = [received(0)];
        hooks.fetch = fakeHost(events);
        const ui = makeUi(), env = makeEnv();
        const ctl = c.makeController(ui, env);
        await ctl.connect('http://h.example.test', 'tok', 10);
        for (let i = 1; i <= 1500; i++) events.push(received(i));
        await env.runNext();                         // 1000 events read, 500 still to go
        const behind = { hidden: ui.catchUps.slice(-1)[0], caught: ui.caught };
        while (env.pending().length && ui.queue.length < 1501) await env.runNext();
        return { behind, open: ui.queue.length };
        """)
    assert out["behind"]["hidden"][1] is True and out["behind"]["caught"] == 1
    assert out["open"] == 1501


# ---- sessions, errors and polling (I3 and the Minor findings) ----


@needs_node
def test_a_slow_failed_connect_does_not_stop_a_newer_session():
    out = _node(
        r"""
        const feed = fakeHost([received(0)], { shapes: () => res(200, { shapes: shapesBody }) });
        let slow, first = true;
        hooks.fetch = (u, o) => {
          if (pathOf(u) === '/shapes' && first) {
            first = false;
            return new Promise((resolve, reject) => { slow = { resolve, reject }; });
          }
          return feed(u, o);
        };
        const ui = makeUi(), env = makeEnv();
        const ctl = c.makeController(ui, env);
        const a = ctl.connect('http://wrong.example.test', 'old', 10);
        const b = ctl.connect('http://right.example.test', 'new', 10);
        await b;
        const before = { status: ui.status, bad: ui.bad, timers: env.pending().length, active: ctl.active(),
                         draws: ui.queueDraws, events: ui.events };
        slow.reject(new TypeError('Failed to fetch'));
        await a; await settle();
        const afterFail = { status: ui.status, bad: ui.bad, timers: env.pending().length, active: ctl.active(),
                            draws: ui.queueDraws, events: ui.events };
        // And a slow answer from the older session must not draw into the page either.
        let late;
        hooks.fetch = (u, o) => pathOf(u) === '/shapes' && !late
          ? new Promise(resolve => { late = resolve; }) : feed(u, o);
        const c3 = ctl.connect('http://one.example.test', 'x', 10);
        const c4 = ctl.connect('http://two.example.test', 'y', 10);
        await c4;
        const draws = ui.queueDraws;
        late(await res(200, { shapes: shapesBody }));
        await c3; await settle();
        return { before, afterFail, lateDraws: ui.queueDraws - draws, active: ctl.active() };
        """)
    assert out["afterFail"] == out["before"], "the old session's failure changed the page"
    assert out["before"]["active"] is True and out["before"]["timers"] == 1
    assert out["before"]["bad"] is False
    assert out["lateDraws"] == 0 and out["active"] is True


@needs_node
def test_a_refused_token_stops_the_polling_and_says_so():
    out = _node(
        r"""
        let refuse = false;
        hooks.fetch = fakeHost([received(0)], { shapes: () => res(200, { shapes: shapesBody }),
                                                events: () => refuse ? res(401, {}) : null });
        const ui = makeUi(), env = makeEnv();
        const ctl = c.makeController(ui, env);
        await ctl.connect('http://h.example.test', 'tok', 10);
        refuse = true;
        await env.runNext();
        return { status: ui.status, bad: ui.bad, timers: env.pending().length, active: ctl.active() };
        """)
    assert "refused the token (401)" in out["status"] and "stopped" in out["status"]
    assert out["bad"] is True and out["timers"] == 0 and out["active"] is False


@needs_node
def test_network_failures_back_off_and_do_not_blame_cors_once_the_host_was_reached():
    out = _node(
        r"""
        let down = false;
        hooks.fetch = fakeHost([received(0)], { shapes: () => res(200, { shapes: shapesBody }),
          events: () => down ? Promise.reject(new TypeError('Failed to fetch')) : null });
        const ui = makeUi(), env = makeEnv();
        const ctl = c.makeController(ui, env);
        await ctl.connect('http://h.example.test', 'tok', 10);
        down = true;
        const waits = [env.pending()[0].ms];
        await env.runNext(); waits.push(env.pending()[0].ms);
        const failing = { status: ui.status, bad: ui.bad };
        await env.runNext(); waits.push(env.pending()[0].ms);
        down = false;
        await env.runNext();
        return { waits, failing, after: { status: ui.status, bad: ui.bad }, next: env.pending()[0].ms };
        """)
    assert out["waits"] == [10000, 20000, 40000]
    assert out["failing"]["bad"] is True
    assert "Lost contact" in out["failing"]["status"] and "CORS" not in out["failing"]["status"]
    assert out["after"] == {"status": "Connected.", "bad": False}, "a recovered host reads as fine"
    assert out["next"] == 10000


@needs_node
def test_errors_are_explained_by_what_went_wrong_and_cors_is_only_a_hint():
    out = _node(
        r"""
        async function tryConnect(base, fetchImpl) {
          hooks.fetch = fetchImpl || fakeHost([]);
          const ui = makeUi(), env = makeEnv();
          await c.makeController(ui, env).connect(base, 'tok', 10);
          return { status: ui.status, bad: ui.bad, pending: env.pending().length };
        }
        return {
          ftp: await tryConnect('ftp://files.example.test'),
          html: await tryConnect('http://h.example.test', () => res(200, undefined)),
          net: await tryConnect('http://h.example.test', () => Promise.reject(new TypeError('x'))),
          s500: await tryConnect('http://h.example.test', () => res(500, {})),
          s401: await tryConnect('http://h.example.test', () => res(401, {})),
        };
        """)
    assert "http:// or https://" in out["ftp"]["status"] and "CORS" not in out["ftp"]["status"]
    assert "not with JSON" in out["html"]["status"] and "CORS" not in out["html"]["status"]
    assert "CORS" in out["net"]["status"] and "Check the address" in out["net"]["status"]
    assert "500" in out["s500"]["status"] and "CORS" not in out["s500"]["status"]
    assert "401" in out["s401"]["status"]
    for key, value in out.items():
        assert value["bad"] is True and value["pending"] == 0, key


@needs_node
def test_the_queue_is_read_again_when_a_refresh_failed_after_the_cursor_moved():
    out = _node(
        r"""
        const events = [received(0)];
        let shapes = () => res(200, { shapes: shapesBody });
        hooks.fetch = fakeHost(events, { shapes: () => shapes() });
        const ui = makeUi(), env = makeEnv();
        const ctl = c.makeController(ui, env);
        await ctl.connect('http://h.example.test', 'tok', 10);
        const draws = ui.queueDraws;
        shapes = () => res(500, {});
        events.push(received(1));
        await env.runNext();                       // the cursor moves, the queue read fails
        const failed = { bad: ui.bad, draws: ui.queueDraws - draws };
        shapes = () => res(200, { shapes: [] });
        await env.runNext();                       // no new events, but the queue is stale
        return { failed, redrawn: ui.queueDraws - draws, queue: ui.queue, bad: ui.bad };
        """)
    assert out["failed"] == {"bad": True, "draws": 0}
    assert out["redrawn"] == 1 and out["queue"] == [] and out["bad"] is False


@needs_node
def test_refresh_does_nothing_until_connect_has_chosen_its_mode():
    out = _node(
        r"""
        const host = fakeHost([], { shapes: () => new Promise(() => {}) });   // never answers
        hooks.fetch = host;
        const ui = makeUi(), env = makeEnv();
        const ctl = c.makeController(ui, env);
        ctl.connect('http://h.example.test', 'tok', 10);
        await settle();
        await ctl.refresh();
        return { requests: host.log.length, status: ui.status, bad: ui.bad };
        """)
    assert out["requests"] == 1 and out["bad"] is False


@needs_node
def test_plain_http_to_another_machine_shows_a_warning_and_loopback_does_not():
    out = _node(
        r"""
        hooks.fetch = fakeHost([], { shapes: () => res(200, { shapes: [] }) });
        const warn = {};
        for (const base of ['http://10.0.0.5:8321', 'http://127.0.0.1:8321', 'https://h.example.test']) {
          const ui = makeUi();
          await c.makeController(ui, makeEnv()).connect(base, 'tok', 10);
          warn[base] = ui.warning;
        }
        return warn;
        """)
    assert "unencrypted" in out["http://10.0.0.5:8321"]
    assert out["http://127.0.0.1:8321"] == "" and out["https://h.example.test"] == ""


@needs_node
def test_the_requests_a_session_makes_are_all_gets_to_routes_the_api_has():
    paths = json.loads(_text(OPENAPI))["paths"]
    out = _node(
        r"""
        const events = [received(0), received(1)];
        const links = p => res(200, { links: [{ kind: 'pull_request', label: 'x', url: 'https://g.example.test/1', status: 'claimed_fixed' }] });
        const logs = {};
        for (const [name, opts] of [['admin', { shapes: () => res(200, { shapes: shapesBody }) }],
                                    ['agent', { links }]]) {
          const host = fakeHost(events, opts);
          hooks.fetch = host;
          const env = makeEnv(), ui = makeUi();
          const ctl = c.makeController(ui, env);
          await ctl.connect('http://h.example.test', 'tok', 10);
          events.push(received(9 + name.length));
          await env.runNext();
          await ctl.refresh();
          logs[name] = host.log;
          events.length = 2;
        }
        return logs;
        """)
    seen = set()
    for name, log in out.items():
        assert log, name
        for request in log:
            template = re.sub(r"^/session/[^/]+/links$", "/session/{trace_id}/links",
                              request["path"])
            seen.add(template)
            assert request["method"] == "GET"
            assert request["auth"] == "Bearer tok"
            assert _PFX + template in paths and "get" in paths[_PFX + template], template
    assert seen == {"/shapes", "/events", "/session/{trace_id}/links"}


# ---- the two host fixes this example relies on ----


def test_a_repros_agent_can_resume_the_feed_from_the_cursor_it_was_given(tmp_path):
    """The host's outbound guard redacted ``next`` for an agent token before the fix, so the example
    cannot poll with the credential its README recommends. This passes once the host leaves
    the cursor alone."""
    client, conn = _stack(tmp_path)
    _seed(client)
    token = _agent(client, "console", "repros")
    first = client.get(f"{_PFX}/events", params={"limit": 200}, headers=_bearer(token))
    assert first.status_code == 200 and first.json()["next"]
    again = client.get(f"{_PFX}/events", params={"after": first.json()["next"], "limit": 50},
                       headers=_bearer(token))
    assert again.status_code == 200 and again.json()["events"] == []
    conn.close()


def test_the_feed_has_no_fix_claimed_event_after_the_fix_was_verified(tmp_path):
    """Touching a claimed link after the proof must not make the feed say 'claimed' again.
    The example already keeps such a report fixed. This checks the host feed itself."""
    client, conn = _stack(tmp_path)
    tid = _seed(client)
    link_id = client.get(f"{_PFX}/session/{tid}/links",
                         headers=_bearer(ADMIN)).json()["links"][0]["id"]
    conn.execute(
        "INSERT INTO stepstitch_verifications (id, trace_id, pre_passed, post_passed, verdict, "
        "fix_ref, run_url, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("ver-1", tid, False, True, "confirmed_fixed", "PR#12", None,
         datetime.now(timezone.utc).isoformat()))
    touched = client.put(f"{_PFX}/links/{link_id}", json={"label": "Renamed"},
                         headers=_bearer(ADMIN))
    assert touched.status_code == 200, touched.text
    events = client.get(f"{_PFX}/events", params={"limit": 200},
                        headers=_bearer(ADMIN)).json()["events"]
    types = [e["type"] for e in sorted(events, key=lambda e: (e["at"], e["id"]))]
    assert "fix.verified" in types
    assert "fix.claimed" not in types[types.index("fix.verified"):]
    conn.close()
