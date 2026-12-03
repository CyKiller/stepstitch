"""The demo's own runner folder: state check, one-click install, and its routing."""
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from stepstitch_service.host import demo_runner
from stepstitch_service.host.demo_runner import (
    PLAYWRIGHT_VERSION,
    install_runner,
    runner_dir,
    runner_state,
)
from stepstitch_service.node_tools import MIN_NODE_MAJOR

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _runner_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("STEPSTITCH_RUNNER_DIR", str(tmp_path / "runner"))
    return tmp_path / "runner"


def _proc(code=0, out="", err=""):
    return SimpleNamespace(returncode=code, stdout=out, stderr=err)


def test_runner_dir_default_and_override(monkeypatch):
    assert runner_dir().name == "runner"
    monkeypatch.delenv("STEPSTITCH_RUNNER_DIR")
    assert runner_dir() == Path.home() / ".stepstitch" / "runner"


def test_runner_state_reports_each_missing_piece(monkeypatch):
    def no_node(argv, **kw):
        raise FileNotFoundError("node")

    monkeypatch.setattr(demo_runner.sys, "platform", "win32")
    state = runner_state(no_node)
    assert state["node"] is False and state["packages"] is False and state["browser"] is False
    assert state["detail"].startswith(f"Install Node {MIN_NODE_MAJOR} or newer from ")
    assert "winget" in state["detail"]
    assert "Check again" in state["detail"]

    monkeypatch.setattr(demo_runner.sys, "platform", "darwin")
    assert "brew install node" in runner_state(no_node)["detail"]

    old = runner_state(lambda argv, **kw: _proc(out="v18.19.0\n"))
    assert old["node"] is False

    state = runner_state(lambda argv, **kw: _proc(out="v22.1.0\n"))
    assert state["node"] is True and state["packages"] is False and state["browser"] is False
    assert "150 MB" in state["detail"] and "runner" in state["detail"]


def test_runner_state_browser_missing_then_ready(_runner_folder):
    pkg = _runner_folder / "node_modules" / "@playwright" / "test"
    pkg.mkdir(parents=True)
    (pkg / "package.json").write_text("{}", encoding="utf-8")
    ok = lambda argv, **kw: _proc(out="v22.1.0\n")  # noqa: E731
    from stepstitch_service.runner import BrowserIdentity

    with patch("stepstitch_service.runner._browser_identity",
               return_value=BrowserIdentity(present=False)):
        state = runner_state(ok)
    assert state["packages"] is True and state["browser"] is False
    assert "browser" in state["detail"] and "150 MB" in state["detail"]
    with patch("stepstitch_service.runner._browser_identity",
               return_value=BrowserIdentity(present=True)) as probe:
        state = runner_state(ok)
    assert state["browser"] is True and state["detail"] == "The test runner is ready."
    assert probe.call_args.kwargs["cwd"] == _runner_folder


def test_install_runs_fixed_argv_in_runner_dir(_runner_folder):
    calls = []

    def fake(argv, **kw):
        calls.append((argv, kw))
        return _proc(out="v22.1.0\n")

    result = install_runner(fake)
    assert "error" not in result
    installs = [(a, k) for a, k in calls if k.get("cwd")]
    assert len(installs) == 2
    (npm_a, npm_k), (npx_a, npx_k) = installs
    assert npm_a[-3:] == ["install", "--no-audit", "--no-fund"]
    assert npx_a[-3:] == ["playwright", "install", "chromium"]
    for _, kw in calls:
        assert kw.get("shell") is False
    for _, kw in installs:
        assert Path(kw["cwd"]) == runner_dir() == _runner_folder
    manifest = json.loads((_runner_folder / "package.json").read_text(encoding="utf-8"))
    assert manifest["dependencies"] == {"@playwright/test": PLAYWRIGHT_VERSION}


def test_install_never_rewrites_a_project_that_already_has_playwright(_runner_folder):
    _runner_folder.mkdir(parents=True)
    original = '{"devDependencies": {"@playwright/test": "9.9.9"}}'
    (_runner_folder / "package.json").write_text(original, encoding="utf-8")
    install_runner(lambda argv, **kw: _proc(out="v22.1.0\n"))
    assert (_runner_folder / "package.json").read_text(encoding="utf-8") == original


def test_install_refuses_a_folder_holding_someone_elses_package_json(_runner_folder):
    _runner_folder.mkdir(parents=True)
    mine = '{"name": "their-app", "dependencies": {"left-pad": "1.0.0"}}'
    (_runner_folder / "package.json").write_text(mine, encoding="utf-8")
    calls = []
    result = install_runner(lambda argv, **kw: calls.append(argv) or _proc(out="v22.1.0\n"))
    assert set(result) == {"error"} and str(_runner_folder) in result["error"]
    assert (_runner_folder / "package.json").read_text(encoding="utf-8") == mine
    assert not any(a[-1] == "chromium" for a in calls)


@pytest.mark.parametrize("text", ["[]", '"a string"', "3", "null"])
def test_install_refuses_a_package_json_that_is_not_an_object(_runner_folder, text):
    # Valid JSON, but not a manifest StepStitch wrote: somebody's file, never overwritten.
    _runner_folder.mkdir(parents=True)
    (_runner_folder / "package.json").write_text(text, encoding="utf-8")
    calls = []
    result = install_runner(lambda argv, **kw: calls.append(argv) or _proc(out="v22.1.0\n"))
    assert set(result) == {"error"} and str(_runner_folder) in result["error"]
    assert (_runner_folder / "package.json").read_text(encoding="utf-8") == text
    assert not any(a[-1] == "chromium" for a in calls)


def test_install_recognises_and_refreshes_its_own_package_json(_runner_folder):
    _runner_folder.mkdir(parents=True)
    (_runner_folder / "package.json").write_text(
        '{"name": "stepstitch-runner", "private": true, "dependencies": '
        '{"@playwright/test": "0.0.1"}}', encoding="utf-8")
    # declares playwright, so it is left as is
    install_runner(lambda argv, **kw: _proc(out="v22.1.0\n"))
    assert "0.0.1" in (_runner_folder / "package.json").read_text(encoding="utf-8")
    (_runner_folder / "package.json").write_text(
        '{"name": "stepstitch-runner", "private": true}', encoding="utf-8")
    assert "error" not in install_runner(lambda argv, **kw: _proc(out="v22.1.0\n"))
    manifest = json.loads((_runner_folder / "package.json").read_text(encoding="utf-8"))
    assert manifest["dependencies"] == {"@playwright/test": PLAYWRIGHT_VERSION}


def test_install_failure_is_reported():
    def fake(argv, **kw):
        if kw.get("cwd"):
            return _proc(code=1, err="npm ERR! network offline")
        return _proc(out="v22.1.0\n")

    result = install_runner(fake)
    assert set(result) == {"error"}
    assert "test runner failed" in result["error"] and "offline" in result["error"]

    def boom(argv, **kw):
        if kw.get("cwd"):
            raise subprocess.TimeoutExpired(argv, 1)
        return _proc(out="v22.1.0\n")

    assert "too long" in install_runner(boom)["error"]
    assert install_runner(lambda a, **k: _proc(code=1))["error"].startswith("Install Node ")


def test_browser_probe_uses_runner_dir(tmp_path):
    from stepstitch_service.runner import _browser_identity, run_reproduction

    with patch("stepstitch_service.runner.subprocess.run",
               return_value=_proc(code=1)) as run:
        _browser_identity(cwd=tmp_path)
        assert run.call_args.kwargs["cwd"] == str(tmp_path)
        _browser_identity()
        assert run.call_args.kwargs["cwd"] is None

    seen = []

    def spy(headless=True, cwd=None):
        seen.append(cwd)
        raise RuntimeError("stop here")

    with patch("stepstitch_service.runner._browser_identity", spy):
        for kwargs, want in (({"project_dir": tmp_path}, tmp_path.absolute()), ({}, None)):
            with pytest.raises(RuntimeError):
                run_reproduction(session_id="s", script="x", base_url="http://127.0.0.1:1",
                                 **kwargs)
            assert seen.pop() == want


def test_playwright_pin_matches_root_package_json():
    pkg = json.loads((REPO / "package.json").read_text(encoding="utf-8"))
    declared = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    assert declared["@playwright/test"] == PLAYWRIGHT_VERSION


# --- routes ---------------------------------------------------------------------------

def _app(tmp_path, *, demo):
    from server.audit import make_db_audit
    from server.auth import build_auth
    from server.host import build_app
    from server.localdb import build_local_db_callables, connect_local

    conn = connect_local(tmp_path / "local.db")
    get_user_id, require_admin = build_auth("admin-secret", "ingest-secret")
    execute, fetchone, fetchall = build_local_db_callables(conn)
    app = build_app(
        get_user_id=get_user_id, require_admin=require_admin, execute=execute,
        fetchone=fetchone, fetchall=fetchall, audit=make_db_audit(execute),
        admin_token="admin-secret", ingest_token="ingest-secret", local_mode=True,
        base_url="http://127.0.0.1:4321")
    if demo:
        app.state.demo = True
        demo_runner.mount_runner_routes(app)
    return app


_ADMIN = {"Authorization": "Bearer admin-secret"}


def test_runner_endpoints_absent_outside_demo(tmp_path):
    client = TestClient(_app(tmp_path, demo=False))
    assert client.get("/admin/demo/runner", headers=_ADMIN).status_code == 404
    assert client.post("/admin/demo/runner/install", headers=_ADMIN).status_code == 404


def test_runner_endpoints_in_demo_are_admin_gated(tmp_path):
    client = TestClient(_app(tmp_path, demo=True))
    assert client.get("/admin/demo/runner").status_code in (401, 403)
    with patch.object(demo_runner, "runner_state",
                      return_value={"node": True, "packages": False, "browser": False,
                                    "detail": "x"}):
        body = client.get("/admin/demo/runner", headers=_ADMIN).json()
    assert body["node"] is True
    with patch.object(demo_runner, "install_runner", return_value={"error": "no"}):
        assert client.post("/admin/demo/runner/install",
                           headers=_ADMIN).json() == {"error": "no"}


def _seed_trace(client):
    payload = {"app_id": "t", "footsteps": [
        {"timestamp": "2026-07-30T12:00:00Z", "type": "navigation", "route": "/transfer",
         "label": "[masked]"},
        {"timestamp": "2026-07-30T12:00:02Z", "type": "exception", "route": "/transfer",
         "label": "[masked]", "metadata": {"error_type": "TypeError"}}],
        "metadata": {"sdk_version": "0.8.0"}}
    return client.post("/api/stepstitch/v1/session", json=payload,
                       headers={"Authorization": "Bearer ingest-secret"}).json()["trace_id"]


@pytest.mark.parametrize("demo", [True, False])
def test_reproduce_passes_runner_dir_only_in_demo(tmp_path, demo, _runner_folder):
    from stepstitch_service.runner import RunnerError

    client = TestClient(_app(tmp_path, demo=demo))
    trace = _seed_trace(client)
    with patch("stepstitch_service.runner.run_reproduction",
               side_effect=RunnerError("stop")) as run:
        client.post(f"/admin/session/{trace}/reproduce", json={}, headers=_ADMIN)
    assert run.call_args.kwargs["project_dir"] == (_runner_folder if demo else None)


def test_status_browser_probe_is_keyed_by_folder(tmp_path, _runner_folder):
    import stepstitch_service.host.host as host_mod

    host_mod._reset_browser_cache()
    seen = []

    def probe(project_dir=None):
        seen.append(project_dir)
        return project_dir is not None

    with patch.object(host_mod, "_browser_present_blocking", probe):
        plain = TestClient(_app(tmp_path, demo=False))
        (tmp_path / "d").mkdir()
        demo = TestClient(_app(tmp_path / "d", demo=True))
        # The first look never waits for the probe; the second finds its answer.
        assert plain.get("/admin/status", headers=_ADMIN).json()["browser_available"] is None
        assert demo.get("/admin/status", headers=_ADMIN).json()["browser_available"] is None
        host_mod._wait_for_browser_probes()
        assert plain.get("/admin/status", headers=_ADMIN).json()["browser_available"] is False
        assert demo.get("/admin/status", headers=_ADMIN).json()["browser_available"] is True
    host_mod._reset_browser_cache()
    assert seen == [None, _runner_folder]


def test_install_post_is_audited_and_clears_the_probe_cache(tmp_path, _runner_folder):
    import stepstitch_service.host.host as host_mod

    app = _app(tmp_path, demo=True)
    client = TestClient(app)
    host_mod._browser_cache[str(_runner_folder)] = (0.0, False)
    with patch.object(demo_runner, "install_runner", return_value={"error": "no"}):
        client.post("/admin/demo/runner/install", headers=_ADMIN)
    assert str(_runner_folder) in host_mod._browser_cache      # failure keeps the cache
    with patch.object(demo_runner, "install_runner",
                      return_value={"node": True, "packages": True, "browser": True,
                                    "detail": "ok"}):
        client.post("/admin/demo/runner/install", headers=_ADMIN)
    assert str(_runner_folder) not in host_mod._browser_cache
    entries = client.get("/api/stepstitch/v1/audit", headers=_ADMIN).json()["entries"]
    assert any(e["action"] == "stepstitch.demo_runner_install" for e in entries)
    host_mod._reset_browser_cache()


def test_status_does_not_block_on_a_slow_probe(tmp_path, _runner_folder):
    import time

    import stepstitch_service.host.host as host_mod

    host_mod._reset_browser_cache()

    def slow(project_dir=None):
        time.sleep(2)
        return True

    try:
        with patch.object(host_mod, "_browser_present_blocking", slow):
            client = TestClient(_app(tmp_path, demo=True))
            started = time.monotonic()
            first = client.get("/admin/status", headers=_ADMIN).json()
            assert time.monotonic() - started < 0.5
            assert first["browser_available"] is None
            host_mod._wait_for_browser_probes()
            assert client.get("/admin/status", headers=_ADMIN).json()["browser_available"] is True
    finally:
        host_mod._reset_browser_cache()


def test_only_one_probe_in_flight_per_folder(tmp_path):
    import threading

    import stepstitch_service.host.host as host_mod

    host_mod._reset_browser_cache()
    release = threading.Event()
    calls = []

    def blocked(project_dir=None):
        calls.append(project_dir)
        release.wait(5)
        return False

    try:
        with patch.object(host_mod, "_browser_present_blocking", blocked):
            for _ in range(5):
                assert host_mod._browser_present_nowait(tmp_path) is None
            host_mod.warm_browser_probe(tmp_path)
            other = tmp_path / "other"
            assert host_mod._browser_present_nowait(other) is None   # its own folder, its own probe
            release.set()
            host_mod._wait_for_browser_probes()
        assert sorted(map(str, calls)) == sorted([str(tmp_path), str(other)])
        assert host_mod._browser_present_nowait(tmp_path) is False
    finally:
        release.set()
        host_mod._reset_browser_cache()


def test_runner_state_endpoint_reports_checking_instead_of_waiting(tmp_path, _runner_folder):
    import time

    import stepstitch_service.host.host as host_mod

    host_mod._reset_browser_cache()
    pkg = _runner_folder / "node_modules" / "@playwright" / "test"
    pkg.mkdir(parents=True)
    (pkg / "package.json").write_text("{}", encoding="utf-8")

    def slow(project_dir=None):
        time.sleep(1)
        return False

    try:
        with patch.object(host_mod, "_browser_present_blocking", slow), patch.object(
                demo_runner, "_node_ok", return_value=True):
            client = TestClient(_app(tmp_path, demo=True))
            started = time.monotonic()
            first = client.get("/admin/demo/runner", headers=_ADMIN).json()
            assert time.monotonic() - started < 0.5
            assert first["checking"] is True and first["browser"] is False
            assert first["detail"] == "Checking for the test browser…"
            host_mod._wait_for_browser_probes()
            second = client.get("/admin/demo/runner", headers=_ADMIN).json()
            assert not second.get("checking") and second["browser"] is False
            assert "not installed" in second["detail"]
    finally:
        host_mod._reset_browser_cache()


def test_a_failed_probe_is_not_checking_forever(tmp_path, _runner_folder):
    import stepstitch_service.host.host as host_mod

    host_mod._reset_browser_cache()
    pkg = _runner_folder / "node_modules" / "@playwright" / "test"
    pkg.mkdir(parents=True)
    (pkg / "package.json").write_text("{}", encoding="utf-8")

    def boom(project_dir=None):
        raise RuntimeError("npx exploded")

    with patch.object(host_mod, "_browser_present_blocking", boom), patch.object(
            demo_runner, "_node_ok", return_value=True):
        client = TestClient(_app(tmp_path, demo=True))
        first = client.get("/admin/demo/runner", headers=_ADMIN).json()
        assert first["checking"] is True
        host_mod._wait_for_browser_probes()
        state = client.get("/admin/demo/runner", headers=_ADMIN).json()
        assert not state.get("checking") and state["browser"] is False
        assert "not installed" in state["detail"]
        # The failure is cached briefly, not re-run on every poll.
        status = client.get("/admin/status", headers=_ADMIN).json()
        assert status["browser_available"] is None
        key = str(_runner_folder)
        age = host_mod.time.monotonic() - host_mod._browser_cache[key][0]
        assert age >= host_mod._BROWSER_TTL_SECONDS - host_mod._BROWSER_UNKNOWN_TTL_SECONDS - 1


def test_a_probe_started_before_an_install_cannot_write_after_it(tmp_path):
    import threading

    import stepstitch_service.host.host as host_mod

    host_mod._reset_browser_cache()
    release = threading.Event()

    def stale(project_dir=None):
        release.wait(5)
        return False

    try:
        with patch.object(host_mod, "_browser_present_blocking", stale):
            host_mod.warm_browser_probe(tmp_path)
            host_mod.invalidate_browser_probe(tmp_path)     # the install finished
            release.set()
            host_mod._wait_for_browser_probes()
            import time
            time.sleep(0.2)                                  # the orphaned probe winds down
        assert str(tmp_path) not in host_mod._browser_cache
        with patch.object(host_mod, "_browser_present_blocking", lambda project_dir=None: True):
            assert host_mod._browser_present_nowait(tmp_path) is None
            host_mod._wait_for_browser_probes()
            assert host_mod._browser_present_nowait(tmp_path) is True
    finally:
        release.set()
        host_mod._reset_browser_cache()
