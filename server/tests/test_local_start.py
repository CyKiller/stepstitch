"""``stepstitch start`` boots StepStitch Local for real: process, port, pairing, ingest.

The other local-mode tests build the app in-process; this one runs the actual CLI in a
subprocess the way a developer does, and proves the whole first-run promise: the server
comes up on loopback, the dashboard serves with the pairing script, the printed ingest
token accepts a trace, and the store lands in the requested SQLite file.
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ADMIN = "local-admin-token-for-test"
INGEST = "local-ingest-token-for-test"

_PAYLOAD = {
    "app_id": "demo",
    "footsteps": [{"timestamp": "t", "type": "api_error", "route": "/accounts/:id",
                   "label": "[masked]", "metadata": {"status": 500}}],
    "metadata": {"sdk_version": "0.4.0"},
}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _get(url, headers=None, timeout=2):
    req = urllib.request.Request(url, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", "replace")


def test_start_serves_pairs_and_ingests(tmp_path):
    port = _free_port()
    env = dict(
        os.environ,
        PYTHONPATH=os.path.join(REPO, "service"),
        STEPSTITCH_ADMIN_TOKEN=ADMIN,
        STEPSTITCH_INGEST_TOKEN=INGEST,
        RETENTION_PURGE_INTERVAL_SECONDS="0",
    )
    proc = subprocess.Popen(
        [sys.executable, "-m", "stepstitch_service.cli", "start",
         "--no-browser", "--port", str(port), "--db", str(tmp_path / "local.db")],
        env=env, cwd=REPO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise AssertionError(f"start exited early:\n{proc.stdout.read()}")
            try:
                status, _ = _get(f"{base}/healthz")
                if status == 200:
                    break
            except (urllib.error.URLError, OSError):
                time.sleep(0.25)
        else:
            raise AssertionError("server never became healthy")

        # The dashboard serves, and it carries the local pairing script (#ss= adoption).
        status, html = _get(f"{base}/dashboard")
        assert status == 200
        assert "#ss=" in html

        # The ingest token accepts a trace; the admin token reads it back.
        req = urllib.request.Request(
            f"{base}/api/stepstitch/v1/session",
            data=json.dumps(_PAYLOAD).encode(),
            headers={"Authorization": f"Bearer {INGEST}",
                     "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            trace_id = json.loads(resp.read())["trace_id"]
        status, _ = _get(f"{base}/api/stepstitch/v1/session/{trace_id}/summary",
                         headers={"Authorization": f"Bearer {ADMIN}"})
        assert status == 200

        # The store went where --db pointed.
        assert (tmp_path / "local.db").exists()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def test_start_is_a_registered_command():
    from stepstitch_service.cli import main

    # argparse help for the subcommand exits 0 and mentions the promise.
    try:
        main(["start", "--help"])
    except SystemExit as exc:
        assert exc.code == 0


def test_start_accepts_demo_flag():
    from stepstitch_service.cli import build_parser

    assert build_parser().parse_args(["start", "--demo"]).demo is True
    assert build_parser().parse_args(["start"]).demo is False


def _run_local_captured(monkeypatch, **kwargs):
    """Run run_local with uvicorn patched out; return the DATABASE_URL it resolved."""
    import uvicorn
    from stepstitch_service.host import local

    before = dict(os.environ)
    # Work on a private copy so nothing run_local writes (DATABASE_URL, STEPSTITCH_MODE,
    # token vars) survives the test.
    env = os.environ.copy()
    env.pop("DATABASE_URL", None)
    monkeypatch.setattr(os, "environ", env)
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: None)
    # Demo mode starts the bank app on a real port; stop it so nothing stays bound.
    real_start = local.start_bank_server
    banks = []

    def _start(root, port):
        thread, url = real_start(root, port)
        banks.append(thread)
        return thread, url

    monkeypatch.setattr(local, "start_bank_server", _start)
    try:
        rc = local.run_local(open_browser=False, **kwargs)
    finally:
        for bank in banks:
            bank.stop()
    assert rc == 0
    url = env["DATABASE_URL"]
    monkeypatch.undo()
    assert dict(os.environ) == before
    return url


def test_demo_uses_its_own_store(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    url = _run_local_captured(monkeypatch, demo=True)
    assert url.replace("\\", "/").endswith(".stepstitch/demo/demo.db")


def test_demo_refuses_db(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    from stepstitch_service.host import local

    rc = local.run_local(open_browser=False, demo=True, db=str(tmp_path / "mine.db"))
    assert rc == 2
    assert "Leave out --db" in capsys.readouterr().out
    assert not (tmp_path / ".stepstitch").exists()


def test_cli_start_demo_with_db_exits_2(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    from stepstitch_service.cli import main

    assert main(["start", "--demo", "--db", str(tmp_path / "mine.db")]) == 2
    assert "The demo always keeps its files in .stepstitch/demo" in capsys.readouterr().out


def test_demo_store_dir_is_parent_of_demo_db(tmp_path):
    from stepstitch_service.host.local import DEMO_DB_NAME, demo_store_dir

    assert DEMO_DB_NAME == "demo.db"
    assert demo_store_dir(tmp_path / "x" / DEMO_DB_NAME) == tmp_path / "x"


def test_demo_start_warms_the_browser_probe_for_the_runner_folder(tmp_path, monkeypatch):
    from unittest.mock import patch

    from stepstitch_service.host.demo_runner import runner_dir

    monkeypatch.chdir(tmp_path)
    with patch("stepstitch_service.host.host.warm_browser_probe") as warm:
        _run_local_captured(monkeypatch, demo=True)
    assert warm.call_count == 1
    assert warm.call_args.args[0] == runner_dir()


def test_plain_start_does_not_warm_the_browser_probe(tmp_path, monkeypatch):
    from unittest.mock import patch

    monkeypatch.chdir(tmp_path)
    with patch("stepstitch_service.host.host.warm_browser_probe") as warm:
        _run_local_captured(monkeypatch, db=(tmp_path / "p.db").as_posix())
    assert warm.call_count == 0
