"""Demo mode: the bank app is served on its own loopback port."""

from __future__ import annotations

import socket
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

import pytest
from stepstitch_service.host.demo_actions import GIT_MISSING
from stepstitch_service.host.demo_bank import DemoGitMissing, ensure_demo_repo
from stepstitch_service.host.demo_bank.server import (
    DEMO_BANK_PORT,
    pick_port,
    start_bank_server,
)

_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def test_readiness_poll_ignores_proxy_settings(tmp_path, monkeypatch):
    for name in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / "demo-bank"
    ensure_demo_repo(root)
    thread, url = start_bank_server(root, pick_port(DEMO_BANK_PORT))
    thread.stop()
    assert url.startswith("http://127.0.0.1:")


def test_bank_server_binds_loopback_on_its_own_port(tmp_path):
    root = tmp_path / "demo-bank"
    ensure_demo_repo(root)
    port = pick_port(DEMO_BANK_PORT)
    thread, url = start_bank_server(root, port)
    try:
        parsed = urlparse(url)
        assert parsed.hostname == "127.0.0.1"
        assert parsed.port == port
        assert parsed.port != 8321
        with _DIRECT.open(url + "/", timeout=3) as resp:
            assert resp.status == 200
    finally:
        thread.stop()
    assert not thread.is_alive()


def test_demo_server_falls_back_when_port_taken():
    holder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        try:
            holder.bind(("127.0.0.1", DEMO_BANK_PORT))
        except OSError:
            pytest.skip("8322 already held by something else; fallback is exercised anyway")
        holder.listen(1)
        assert 8323 <= pick_port(DEMO_BANK_PORT) <= 8331
    finally:
        holder.close()


def test_pick_port_raises_when_none_free():
    held = []
    try:
        base = pick_port(18400)
        for p in range(base, base + 3):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.bind(("127.0.0.1", p))
            held.append(s)
        with pytest.raises(OSError):
            pick_port(base, attempts=3)
    finally:
        for s in held:
            s.close()


def _captured(monkeypatch, tmp_path, capsys, **kwargs):
    from test_local_start import _run_local_captured

    monkeypatch.chdir(tmp_path)
    rc = _run_local_captured(monkeypatch, demo=True, **kwargs)
    return rc, capsys.readouterr().out


def test_run_local_demo_prints_demo_app_line(tmp_path, monkeypatch, capsys):
    from stepstitch_service.host import local

    started = []
    real = local.start_bank_server

    def spy(root, port):
        thread, url = real(root, port)
        started.append((root, port, url, thread))
        return thread, url

    monkeypatch.setattr(local, "start_bank_server", spy)
    try:
        _, out = _captured(monkeypatch, tmp_path, capsys)
        assert len(started) == 1
        root, port, url, _thread = started[0]
        assert f"  Demo app:      {url}" in out
        assert url == f"http://127.0.0.1:{port}"
        assert port != 8321
        assert root.name == "demo-bank"
        assert root.parent.name == "demo" and root.parent.parent.name == ".stepstitch"
        assert (tmp_path / root / "transfer.py").exists()
    finally:
        for *_rest, thread in started:
            thread.stop()


def test_run_local_demo_without_git_fails_cleanly(tmp_path, monkeypatch, capsys):
    from stepstitch_service.host import local

    def boom(root):
        raise DemoGitMissing("git is not installed")

    def never(root, port):  # pragma: no cover - must not be reached
        raise AssertionError("nothing may start without git")

    monkeypatch.setattr(local, "ensure_demo_repo", boom)
    monkeypatch.setattr(local, "start_bank_server", never)
    monkeypatch.chdir(tmp_path)
    import os

    import uvicorn

    env = os.environ.copy()
    env.pop("DATABASE_URL", None)
    monkeypatch.setattr(os, "environ", env)
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: pytest.fail("console started"))
    rc = local.run_local(open_browser=False, demo=True)
    out = capsys.readouterr().out
    assert rc != 0
    assert "git" in out.lower()
    assert "install" in out.lower()


def _run_failing(monkeypatch, tmp_path, capsys, **patches):
    import os

    import uvicorn
    from stepstitch_service.host import local

    for name, fn in patches.items():
        monkeypatch.setattr(local, name, fn)
    monkeypatch.chdir(tmp_path)
    env = os.environ.copy()
    env.pop("DATABASE_URL", None)
    monkeypatch.setattr(os, "environ", env)
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: pytest.fail("console started"))
    rc = local.run_local(open_browser=False, demo=True)
    return rc, capsys.readouterr().out


def test_run_local_demo_no_free_port_fails_cleanly(tmp_path, monkeypatch, capsys):
    def none_free(preferred, attempts=10):
        raise OSError("No free port")

    rc, out = _run_failing(monkeypatch, tmp_path, capsys, pick_port=none_free)
    assert rc != 0
    assert "demo app" in out.lower()


def test_run_local_demo_bank_never_up_fails_cleanly(tmp_path, monkeypatch, capsys):
    def never_up(root, port):
        raise RuntimeError("The demo app did not start")

    rc, out = _run_failing(monkeypatch, tmp_path, capsys, start_bank_server=never_up)
    assert rc != 0
    assert "did not start" in out


# --- enable_demo: config, one seeded failure, signing key and proof policy ----------------


def _demo_app(tmp_path, monkeypatch, signing=False):
    """A real local console app on a demo store, with a private environment."""
    import os

    from stepstitch_service.host.local import create_local_app_from_env

    env = os.environ.copy()
    for name in ("STEPSTITCH_SIGNING_KEY", "STEPSTITCH_SIGNING_KEY_ID",
                 "STEPSTITCH_INGEST_TOKEN", "STEPSTITCH_ADMIN_TOKEN"):
        env.pop(name, None)
    monkeypatch.setattr(os, "environ", env)
    store = tmp_path / ".stepstitch"
    monkeypatch.setenv("STEPSTITCH_MODE", "local")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(store / 'demo.db').as_posix()}")
    if signing:
        # What `stepstitch start --demo` does before it builds the app: sign with the demo key.
        from stepstitch_service.host.demo_mode import DEMO_KEY_ID, ensure_demo_key

        monkeypatch.setenv("STEPSTITCH_SIGNING_KEY", str(ensure_demo_key(store)))
        monkeypatch.setenv("STEPSTITCH_SIGNING_KEY_ID", DEMO_KEY_ID)
    return create_local_app_from_env(), store


def _admin(app):
    return {"Authorization": f"Bearer {app.state.local_admin_token}"}


def _sessions(app):
    from starlette.testclient import TestClient

    r = TestClient(app).get("/api/stepstitch/v1/sessions", headers=_admin(app))
    assert r.status_code == 200, r.text
    return r.json()["sessions"]


BANK = "http://127.0.0.1:8322"


def test_enable_demo_configures_and_seeds_one_trace(tmp_path, monkeypatch):
    from starlette.testclient import TestClient
    from stepstitch_service.host.demo_mode import DEMO_APP_ID, enable_demo

    app, store = _demo_app(tmp_path, monkeypatch)
    repo = store / "demo-bank"
    out = enable_demo(app, store_dir=store, repo_root=repo, bank_url=BANK)

    assert set(out) == {"trace_id", "bank_url", "repo_root", "policy_path"}
    assert out["bank_url"] == BANK
    assert Path(out["policy_path"]).is_file()

    client = TestClient(app)
    cfg = client.get("/admin/config/repro", headers=_admin(app)).json()["config"]
    assert cfg["base_url"] == BANK
    assert cfg["route_params"] == {"id": "1001"}
    assert cfg["input_values"]["by_type"] == {"number": "25.005"}

    sessions = _sessions(app)
    assert [s["app_id"] for s in sessions] == [DEMO_APP_ID]
    assert sessions[0]["trace_id"] == out["trace_id"]


def test_enable_demo_is_idempotent(tmp_path, monkeypatch):
    from stepstitch_service.host.demo_mode import enable_demo

    app, store = _demo_app(tmp_path, monkeypatch)
    repo = store / "demo-bank"
    first = enable_demo(app, store_dir=store, repo_root=repo, bank_url=BANK)
    key = (store / "demo-signing.key").read_text(encoding="utf-8")
    policy = Path(first["policy_path"]).read_text(encoding="utf-8")
    second = enable_demo(app, store_dir=store, repo_root=repo, bank_url=BANK)

    assert second["trace_id"] == first["trace_id"]
    assert len(_sessions(app)) == 1
    assert (store / "demo-signing.key").read_text(encoding="utf-8") == key
    assert Path(second["policy_path"]).read_text(encoding="utf-8") == policy


def test_enable_demo_follows_a_moved_bank_port(tmp_path, monkeypatch):
    from starlette.testclient import TestClient
    from stepstitch_service.host.demo_mode import enable_demo

    app, store = _demo_app(tmp_path, monkeypatch)
    enable_demo(app, store_dir=store, repo_root=store / "demo-bank", bank_url=BANK)
    enable_demo(app, store_dir=store, repo_root=store / "demo-bank",
                bank_url="http://127.0.0.1:8325")
    cfg = TestClient(app).get("/admin/config/repro", headers=_admin(app)).json()["config"]
    assert cfg["base_url"] == "http://127.0.0.1:8325"
    assert len(_sessions(app)) == 1


def test_seeded_trace_compiles_a_runnable_spec(tmp_path, monkeypatch):
    from starlette.testclient import TestClient
    from stepstitch_service.host.demo_mode import enable_demo
    from stepstitch_service.repro_config import ReproConfig, readiness

    app, store = _demo_app(tmp_path, monkeypatch)
    out = enable_demo(app, store_dir=store, repo_root=store / "demo-bank", bank_url=BANK)
    client = TestClient(app)
    base = "/api/stepstitch/v1"

    trace = client.get(f"{base}/session/{out['trace_id']}", headers=_admin(app)).json()
    steps = trace.get("footsteps") or trace["session"]["footsteps"]
    cfg = ReproConfig.from_dict(
        client.get("/admin/config/repro", headers=_admin(app)).json()["config"])
    items = readiness(cfg, steps)
    assert not [i for i in items if i["blocking"] and not i["ready"]], items

    spec = client.get(f"{base}/session/{out['trace_id']}/playwright",
                      headers=_admin(app))
    assert spec.status_code == 200
    body = spec.json()
    text = next(v for v in body.values() if isinstance(v, str) and "page.goto" in v)
    assert f"{BANK}/accounts/1001/transfer" in text
    assert "[data-testid=amount]" in text and "25.005" in text
    assert "[data-testid=send]" in text
    # The auth fixture is an optional, non-blocking item; no step is left unconfigured.
    assert "NEEDS-CONFIG: no" not in text


def test_demo_policy_is_a_valid_proof_policy(tmp_path, monkeypatch):
    import json

    from stepstitch_service import _ed25519
    from stepstitch_service.fixproof import MANDATORY_BINDINGS, POLICY_KEYS
    from stepstitch_service.host.demo_mode import DEMO_KEY_ID, enable_demo
    from stepstitch_service.host.signing import load_signing_seed

    app, store = _demo_app(tmp_path, monkeypatch)
    out = enable_demo(app, store_dir=store, repo_root=store / "demo-bank", bank_url=BANK)
    policy = json.loads(Path(out["policy_path"]).read_text(encoding="utf-8"))

    assert set(policy) - POLICY_KEYS == set()
    assert policy["expected_head_sha"] is None
    assert policy["require_signature"] is True
    assert policy["require_bindings"] == list(MANDATORY_BINDINGS)
    assert policy["allowed_verifier_identities"] == ["admin"]
    seed = load_signing_seed(str(store / "demo-signing.key"))
    assert seed is not None
    assert policy["trusted_keys"] == {
        DEMO_KEY_ID: "ed25519:" + _ed25519.public_key(seed).hex()}


def _run_demo_with_env(tmp_path, monkeypatch, extra_env, spy=None):
    """run_local(demo=True) on a private environment holding ``extra_env``; returns
    (rc, the environment run_local left behind, printed output)."""
    import os

    import uvicorn
    from stepstitch_service.host import local

    env = os.environ.copy()
    for name in ("DATABASE_URL", "STEPSTITCH_SIGNING_KEY", "STEPSTITCH_SIGNING_KEY_ID",
                 "STEPSTITCH_PROFILE"):
        env.pop(name, None)
    env.update(extra_env)
    monkeypatch.setattr(os, "environ", env)
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: None)
    if spy is not None:
        monkeypatch.setattr(local, "create_local_app_from_env", spy)
    monkeypatch.chdir(tmp_path)
    banks = []
    real_start = local.start_bank_server

    def _start(root, port):
        thread, url = real_start(root, port)
        banks.append(thread)
        return thread, url

    monkeypatch.setattr(local, "start_bank_server", _start)
    try:
        rc = local.run_local(open_browser=False, demo=True)
    finally:
        for bank in banks:
            bank.stop()
    return rc, env


def test_demo_run_signs_with_the_demo_key(tmp_path, monkeypatch):
    import os

    from stepstitch_service.host import local
    from stepstitch_service.host.demo_mode import DEMO_KEY_ID

    seen = []
    real = local.create_local_app_from_env

    def spy():
        seen.append((os.environ.get("STEPSTITCH_SIGNING_KEY"),
                     os.environ.get("STEPSTITCH_SIGNING_KEY_ID")))
        return real()

    rc, _ = _run_demo_with_env(tmp_path, monkeypatch, {}, spy)
    assert rc == 0
    key, key_id = seen[-1]
    assert Path(key).name == "demo-signing.key"
    assert Path(key).parent.name == "demo"
    assert Path(key).parent.parent.name == ".stepstitch"
    assert key_id == DEMO_KEY_ID


def test_a_user_signing_key_never_signs_demo_proofs(tmp_path, monkeypatch):
    """The user's production key must not sign statements about the toy demo app: the
    demo replaces it in-process, and the policy trusts only the demo key."""
    import json
    import os

    from stepstitch_service import _ed25519
    from stepstitch_service.host import local
    from stepstitch_service.host.demo_mode import DEMO_KEY_ID
    from stepstitch_service.host.signing import load_signing_seed

    seen = []
    real = local.create_local_app_from_env

    def spy():
        seen.append((os.environ.get("STEPSTITCH_SIGNING_KEY"),
                     os.environ.get("STEPSTITCH_SIGNING_KEY_ID")))
        return real()

    mine = "ab" * 32
    rc, _ = _run_demo_with_env(tmp_path, monkeypatch, {
        "STEPSTITCH_SIGNING_KEY": mine, "STEPSTITCH_SIGNING_KEY_ID": "mine"}, spy)
    assert rc == 0
    key, key_id = seen[-1]
    assert key != mine and Path(key).name == "demo-signing.key"
    assert key_id == DEMO_KEY_ID

    store = tmp_path / ".stepstitch" / "demo"
    policy = json.loads((store / "proof-policy.json").read_text(encoding="utf-8"))
    demo_seed = load_signing_seed(str(store / "demo-signing.key"))
    assert policy["trusted_keys"] == {
        DEMO_KEY_ID: "ed25519:" + _ed25519.public_key(demo_seed).hex()}
    users = "ed25519:" + _ed25519.public_key(bytes.fromhex(mine)).hex()
    assert users not in policy["trusted_keys"].values()


def test_a_strict_profile_in_the_environment_does_not_stop_the_demo(tmp_path, monkeypatch):
    """A user who exported a strict profile still gets the demo's bug: the demo ingests
    under its own profile, whatever the environment says."""
    import sqlite3

    from stepstitch_service.host.demo_mode import DEMO_APP_ID, DEMO_PROFILE

    rc, env = _run_demo_with_env(tmp_path, monkeypatch, {
        "STEPSTITCH_PROFILE": "financial-services-strict"})
    assert rc == 0
    assert env["STEPSTITCH_PROFILE"] == DEMO_PROFILE
    conn = sqlite3.connect(str(tmp_path / ".stepstitch" / "demo" / "demo.db"))
    try:
        n = conn.execute("SELECT COUNT(*) FROM stepstitch_traces WHERE app_id = ?",
                         (DEMO_APP_ID,)).fetchone()[0]
    finally:
        conn.close()
    assert n == 1


def test_demo_files_live_in_their_own_folder_and_are_git_ignored(tmp_path, monkeypatch):
    import subprocess

    rc, _ = _run_demo_with_env(tmp_path, monkeypatch, {})
    assert rc == 0
    demo = tmp_path / ".stepstitch" / "demo"
    for name in ("demo.db", "demo-signing.key", "proof-policy.json"):
        assert (demo / name).is_file(), name
    assert (demo / "demo-bank" / ".git").exists()
    for folder in (demo, tmp_path / ".stepstitch"):
        assert (folder / ".gitignore").read_text(encoding="utf-8") == "*\n"
    # Inside a user's own repo, none of it can be added.
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True, shell=False)
    out = subprocess.run(["git", "-C", str(tmp_path), "status", "--porcelain",
                          "--untracked-files=all"],
                         check=True, capture_output=True, text=True, shell=False).stdout
    assert ".stepstitch" not in out


def test_an_existing_gitignore_is_left_alone(tmp_path):
    from stepstitch_service.host.demo_mode import protect_store_dir

    store = tmp_path / ".stepstitch" / "demo"
    store.mkdir(parents=True)
    (tmp_path / ".stepstitch" / ".gitignore").write_text("local.db\n", encoding="utf-8")
    protect_store_dir(store)
    assert (tmp_path / ".stepstitch" / ".gitignore").read_text(encoding="utf-8") == "local.db\n"
    assert (store / ".gitignore").read_text(encoding="utf-8") == "*\n"


def test_demo_help_says_db_is_not_allowed_with_demo():
    from stepstitch_service.cli import build_parser

    sub = next(a for a in build_parser()._actions if getattr(a, "choices", None)
               and "start" in a.choices)
    db_help = next(a.help for a in sub.choices["start"]._actions if "--db" in a.option_strings)
    assert "--demo" in db_help and "local.db" in db_help and "overrides" not in db_help


def test_demo_setup_failure_is_a_plain_message(tmp_path, monkeypatch, capsys):
    """A git that fails while seeding the repo ends the start with a sentence, not a
    traceback, and nothing keeps running."""
    import subprocess

    def git_fails(root):
        raise subprocess.CalledProcessError(
            128, ["git", "commit"], stderr=b"fatal: unable to write new index file\n")

    def never(root, port):  # pragma: no cover - must not be reached
        raise AssertionError("the demo app must not start")

    rc, out = _run_failing(monkeypatch, tmp_path, capsys,
                           ensure_demo_repo=git_fails, start_bank_server=never)
    assert rc != 0
    assert "could not set itself up" in out
    assert "unable to write new index file" in out
    assert "Traceback" not in out and "CalledProcessError" not in out


def test_a_failed_seed_stops_the_demo_app(tmp_path, monkeypatch, capsys):
    from stepstitch_service.host import local

    started = []
    real = local.start_bank_server

    def spy(root, port):
        thread, url = real(root, port)
        started.append(thread)
        return thread, url

    def seed_fails(app, **kwargs):
        raise RuntimeError("demo setup: POST /api/stepstitch/v1/session answered 422")

    try:
        rc, out = _run_failing(monkeypatch, tmp_path, capsys,
                               start_bank_server=spy, enable_demo=seed_fails)
    finally:
        for thread in started:
            thread.stop()
    assert rc != 0
    assert "could not set itself up" in out and "answered 422" in out
    assert started and not started[0].is_alive()


def test_demo_never_touches_the_real_store(tmp_path, monkeypatch):
    import hashlib
    import sqlite3

    from stepstitch_service.host.demo_mode import enable_demo

    store = tmp_path / ".stepstitch"
    store.mkdir()
    real_db = store / "local.db"
    conn = sqlite3.connect(real_db)
    conn.execute("CREATE TABLE t (x TEXT)")
    conn.execute("INSERT INTO t VALUES ('mine')")
    conn.commit()
    conn.close()
    before = hashlib.sha256(real_db.read_bytes()).hexdigest()

    app, store = _demo_app(tmp_path, monkeypatch)
    enable_demo(app, store_dir=store, repo_root=store / "demo-bank", bank_url=BANK)

    assert hashlib.sha256(real_db.read_bytes()).hexdigest() == before
    assert (store / "demo.db").exists()


def test_enable_demo_does_not_need_httpx(tmp_path, monkeypatch):
    """httpx is not in the `local` extra: demo setup must work with it unimportable."""
    import sys

    from stepstitch_service.host import demo_mode

    app, store = _demo_app(tmp_path, monkeypatch)
    monkeypatch.setitem(sys.modules, "httpx", None)
    monkeypatch.setitem(sys.modules, "starlette.testclient", None)
    out = demo_mode.enable_demo(app, store_dir=store, repo_root=store / "demo-bank",
                                bank_url=BANK)
    assert out["trace_id"]
    source = Path(demo_mode.__file__).read_text(encoding="utf-8")
    assert "testclient" not in source and "import httpx" not in source


def test_policy_always_trusts_the_demo_key(tmp_path, monkeypatch):
    import json
    import os

    from stepstitch_service import _ed25519
    from stepstitch_service.host.demo_mode import DEMO_KEY_ID, enable_demo
    from stepstitch_service.host.signing import load_signing_seed

    app, store = _demo_app(tmp_path, monkeypatch)
    repo = store / "demo-bank"

    def trusted():
        doc = json.loads((store / "proof-policy.json").read_text(encoding="utf-8"))
        return doc["trusted_keys"], doc

    # A user key in the environment changes nothing: the demo key is the one trusted.
    os.environ["STEPSTITCH_SIGNING_KEY"] = "ab" * 32
    os.environ["STEPSTITCH_SIGNING_KEY_ID"] = "mine"
    enable_demo(app, store_dir=store, repo_root=repo, bank_url=BANK)
    seed = load_signing_seed(str(store / "demo-signing.key"))
    demo_keys = {DEMO_KEY_ID: "ed25519:" + _ed25519.public_key(seed).hex()}
    assert trusted()[0] == demo_keys

    # The fix was applied since, then the key file was damaged and healed: the policy
    # follows the new demo key and keeps the pinned head.
    path = store / "proof-policy.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["expected_head_sha"] = "f" * 40
    path.write_text(json.dumps(doc), encoding="utf-8")
    (store / "demo-signing.key").write_text("", encoding="utf-8")
    enable_demo(app, store_dir=store, repo_root=repo, bank_url=BANK)
    healed = load_signing_seed(str(store / "demo-signing.key"))
    keys, doc = trusted()
    assert keys == {DEMO_KEY_ID: "ed25519:" + _ed25519.public_key(healed).hex()}
    assert keys != demo_keys
    assert doc["expected_head_sha"] == "f" * 40


def test_demo_key_is_atomic_and_heals_a_bad_file(tmp_path):
    from stepstitch_service.host.demo_mode import ensure_demo_key
    from stepstitch_service.host.signing import load_signing_seed

    (tmp_path / "demo-signing.key").write_text("", encoding="utf-8")
    path = ensure_demo_key(tmp_path)
    assert load_signing_seed(str(path)) is not None
    good = path.read_text(encoding="utf-8")
    assert ensure_demo_key(tmp_path).read_text(encoding="utf-8") == good
    assert not list(tmp_path.glob("*.tmp"))


def test_demo_policy_verifies_a_proof_built_like_the_local_host(tmp_path, monkeypatch):
    """A FixProof assembled the way host verify-fix + router fixproof export do it,
    signed with the demo key, passes the demo policy; a wrong head is refused."""
    import json

    from stepstitch_service import _ed25519
    from stepstitch_service.attestation import canonical_bytes
    from stepstitch_service.evidence import derive_grade
    from stepstitch_service.fixproof import (
        build_fixproof_statement,
        verify_fixproof,
        wrap,
    )
    from stepstitch_service.host.auth import build_auth
    from stepstitch_service.host.demo_mode import DEMO_KEY_ID, enable_demo
    from stepstitch_service.host.host import _actor_name
    from stepstitch_service.host.signing import load_signing_seed, make_ed25519_signer

    app, store = _demo_app(tmp_path, monkeypatch)
    out = enable_demo(app, store_dir=store, repo_root=store / "demo-bank", bank_url=BANK)
    policy = json.loads(Path(out["policy_path"]).read_text(encoding="utf-8"))

    fixed, base = "b" * 40, "a" * 40
    # verified_by as local verify-fix records it: _actor_name(require_admin(...)).
    _, require_admin = build_auth("adm", "ing")
    verifier = _actor_name(require_admin("Bearer adm"))
    statement = build_fixproof_statement(
        trace_id="t1", subject_name="demo-bank", fixed_commit=fixed, base_commit=base,
        fingerprint={"route": "/accounts/:id/transfer"},
        red_signature="HTTP 500", red_verdict="reproduced",
        frozen_test_sha256="c" * 64, frozen_at="2026-11-29T00:00:00+00:00",
        frozen_by=verifier, envelope_sha256="d" * 64, envelope_schema_version=1,
        pre_passed=False, post_passed=True, verdict="confirmed_fixed",
        policy="open-source-default", policy_sha256="sha256:" + "e" * 64,
        scrub_status="clean", schema_status="strict_schema_passed",
        verifier_identity=verifier,
        evidence_grade=derive_grade(measured_by_stepstitch=True),
        issued_at="2026-11-29T00:00:01+00:00",
    )
    seed = load_signing_seed(str(store / "demo-signing.key"))
    sign = make_ed25519_signer(seed, DEMO_KEY_ID)
    document = wrap(statement, sign(canonical_bytes(statement)))
    assert policy["trusted_keys"][DEMO_KEY_ID] == \
        "ed25519:" + _ed25519.public_key(seed).hex()

    ok = verify_fixproof(document, policy, head_sha=fixed)
    assert ok.ok, ok.checks
    bad = verify_fixproof(document, policy, head_sha="0" * 40)
    assert not bad.ok


# --- demo-only apply-fix and reset endpoints ----------------------------------------------


def _fix_demo(tmp_path, monkeypatch):
    from starlette.testclient import TestClient
    from stepstitch_service.host.demo_mode import enable_demo

    app, store = _demo_app(tmp_path, monkeypatch, signing=True)
    repo = store / "demo-bank"
    ensure_demo_repo(repo)
    out = enable_demo(app, store_dir=store, repo_root=repo, bank_url=BANK)
    return app, TestClient(app), store, repo, out["trace_id"]


def test_apply_fix_is_admin_only(tmp_path, monkeypatch):
    app, client, _, repo, _ = _fix_demo(tmp_path, monkeypatch)
    from stepstitch_service.host.demo_bank.repo import head_sha

    before = head_sha(repo)
    for scope in ("repros", "verify"):
        made = client.post("/admin/agents", json={"name": f"a-{scope}", "scope": scope},
                           headers=_admin(app))
        assert made.status_code == 200, made.text
        token = made.json()["token"]
        for path in ("/admin/demo/apply-fix", "/admin/demo/reset"):
            r = client.post(path, headers={"Authorization": f"Bearer {token}"})
            # The host answers every non-admin bearer 401 on /admin/*; either way, refused.
            assert r.status_code in (401, 403), (scope, path, r.status_code)
    assert client.post("/admin/demo/apply-fix").status_code in (401, 403)
    assert head_sha(repo) == before


def test_demo_routes_absent_on_postgres_host_and_plain_local(tmp_path, monkeypatch):
    from starlette.testclient import TestClient

    app, _ = _demo_app(tmp_path, monkeypatch)
    plain = TestClient(app)
    for path in ("/admin/demo/apply-fix", "/admin/demo/reset"):
        assert plain.post(path, headers=_admin(app)).status_code == 404

    from fastapi import FastAPI

    from server.auth import build_auth
    from server.host import build_app

    # A host built with the Postgres-style wiring (not local mode) never mounts them.
    get_user_id, require_admin = build_auth("adm", "ing")

    async def _noop(*a, **k):
        return None

    pg = build_app(get_user_id=get_user_id, require_admin=require_admin,
                   execute=_noop, fetchone=_noop, fetchall=_noop,
                   admin_token="adm", ingest_token="ing")
    assert isinstance(pg, FastAPI)
    pgc = TestClient(pg)
    for path in ("/admin/demo/apply-fix", "/admin/demo/reset"):
        assert pgc.post(path, headers={"Authorization": "Bearer adm"}).status_code == 404


def test_apply_fix_sha_is_accepted_by_verify_fix(tmp_path, monkeypatch):
    import json
    from unittest.mock import patch

    from stepstitch_service.fixproof import verify_fixproof
    from stepstitch_service.runner import ReproductionResult, RunAttempt

    app, client, store, repo, trace = _fix_demo(tmp_path, monkeypatch)
    admin = _admin(app)

    def repro(verdict, sha="a" * 64, transcript=""):
        passed = verdict == "not_reproduced"
        return ReproductionResult(
            verdict=verdict, session_id="s", script_sha256=sha,
            runs=[RunAttempt(index=0, exit_code=0 if passed else 1, passed=passed,
                             timed_out=False, duration_seconds=1.0, transcript=transcript)],
            detail=f"runner said {verdict}", execution_envelope_sha256="e" * 64)

    from stepstitch_service.host.demo_bank.repo import head_sha

    base = head_sha(repo)
    with patch("stepstitch_service.runner.run_reproduction",
               return_value=repro("reproduced",
                                  transcript="  1) repro.spec.ts:12:3\n    Error: HTTP 500\n")):
        frozen = client.post(f"/admin/session/{trace}/freeze", json={}, headers=admin)
    assert frozen.status_code == 200, frozen.text
    sha_script = frozen.json()["script_sha256"]

    r = client.post("/admin/demo/apply-fix", headers=admin)
    assert r.status_code == 200, r.text
    body = r.json()
    fixed = body["fixed_commit"]
    assert len(fixed) == 40 and fixed != base and fixed == head_sha(repo)
    assert body["diff"] and body["repo"] == str(repo)
    # The console passes this to verify-fix; the demo policy requires the binding.
    assert body["base_commit"] == base
    policy = json.loads((store / "proof-policy.json").read_text(encoding="utf-8"))
    assert policy["expected_head_sha"] == fixed
    assert list(policy["trusted_keys"])  # the key logic is the one enable_demo uses

    with patch("stepstitch_service.runner.run_reproduction",
               return_value=repro("not_reproduced", sha=sha_script)):
        v = client.post(f"/admin/session/{trace}/verify-fix", headers=admin,
                        json={"base_commit": base, "fixed_commit": fixed})
    assert v.json()["verdict"] == "fixed", v.text
    proof = client.get(f"/api/stepstitch/v1/session/{trace}/fixproof", headers=admin)
    assert proof.status_code == 200, proof.text
    doc = proof.json()["fixproof"]
    assert doc["statement"]["subject"][0]["digest"]["gitCommit"] == fixed
    assert doc["signature"]
    assert verify_fixproof(doc, policy, head_sha=fixed).ok

    # Apply again: the same commit, nothing new.
    again = client.post("/admin/demo/apply-fix", headers=admin).json()
    assert again["fixed_commit"] == fixed

    # Reset: back to the first commit, this trace's frozen and verification rows gone.
    rs = client.post("/admin/demo/reset", headers=admin)
    assert rs.status_code == 200, rs.text
    assert rs.json()["head"] == base == head_sha(repo)
    import sqlite3

    from server.localdb import connect_local  # noqa: F401
    conn = sqlite3.connect(str(store / "demo.db"))
    try:
        for table in ("stepstitch_frozen_repros", "stepstitch_verifications"):
            n = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE trace_id = ?",
                             (trace,)).fetchone()[0]
            assert n == 0, table
        assert conn.execute("SELECT COUNT(*) FROM stepstitch_traces WHERE id = ?",
                            (trace,)).fetchone()[0] == 1
    finally:
        conn.close()
    after = json.loads((store / "proof-policy.json").read_text(encoding="utf-8"))
    assert after["expected_head_sha"] is None


def test_apply_fix_without_git_is_a_blocker(tmp_path, monkeypatch):
    from stepstitch_service.host import demo_actions

    app, client, _, _, _ = _fix_demo(tmp_path, monkeypatch)

    def boom(root):
        raise DemoGitMissing("git is not installed or not on PATH")

    monkeypatch.setattr(demo_actions, "apply_fix", boom)
    monkeypatch.setattr(demo_actions, "reset_demo_repo", boom)
    for path in ("/admin/demo/apply-fix", "/admin/demo/reset"):
        r = client.post(path, headers=_admin(app))
        assert r.status_code == 409, path
        detail = r.json()["detail"]
        assert detail == GIT_MISSING


def test_apply_fix_git_failure_is_a_409_with_a_plain_detail(tmp_path, monkeypatch):
    import subprocess

    from stepstitch_service.host import demo_actions

    app, client, _, _, _ = _fix_demo(tmp_path, monkeypatch)

    def git_fails(root):
        raise subprocess.CalledProcessError(128, ["git", "commit"], stderr=b"fatal: x")

    def patch_fails(root):
        raise RuntimeError("fix.patch did not apply: error: patch failed")

    for broken in (git_fails, patch_fails):
        monkeypatch.setattr(demo_actions, "apply_fix", broken)
        r = client.post("/admin/demo/apply-fix", headers=_admin(app))
        assert r.status_code == 409, r.text
        assert r.json()["detail"] == demo_actions.APPLY_FAILED
    monkeypatch.setattr(demo_actions, "reset_demo_repo", git_fails)
    r = client.post("/admin/demo/reset", headers=_admin(app))
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == demo_actions.RESET_FAILED
    for detail in (demo_actions.APPLY_FAILED, demo_actions.RESET_FAILED):
        assert "fatal" not in detail and "Traceback" not in detail


def test_reset_reseed_failure_is_a_plain_409(tmp_path, monkeypatch):
    from stepstitch_service.host import demo_actions

    app, client, _, _, _ = _fix_demo(tmp_path, monkeypatch)

    async def seed_fails(app_):
        raise RuntimeError("demo setup: POST /api/stepstitch/v1/session answered 422")

    monkeypatch.setattr(demo_actions, "seed_demo_trace", seed_fails)
    r = client.post("/admin/demo/reset", headers=_admin(app))
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == demo_actions.RESEED_FAILED
    assert "422" not in r.json()["detail"]


def test_start_over_brings_back_a_deleted_demo_report(tmp_path, monkeypatch):
    """The guide's "press Start the demo over to load it again" is true: reset re-seeds."""
    import sqlite3

    from stepstitch_service.host.demo_mode import DEMO_APP_ID

    app, client, store, _, trace = _fix_demo(tmp_path, monkeypatch)
    conn = sqlite3.connect(str(store / "demo.db"))
    try:
        conn.execute("DELETE FROM stepstitch_traces WHERE app_id = ?", (DEMO_APP_ID,))
        conn.commit()
    finally:
        conn.close()
    assert not [s for s in _sessions(app) if s["app_id"] == DEMO_APP_ID]

    r = client.post("/admin/demo/reset", headers=_admin(app))
    assert r.status_code == 200, r.text
    seeded = [s for s in _sessions(app) if s["app_id"] == DEMO_APP_ID]
    assert len(seeded) == 1
    assert r.json()["trace_id"] == seeded[0]["trace_id"] != trace

    # With the report still there, Start over keeps it: no second copy.
    again = client.post("/admin/demo/reset", headers=_admin(app)).json()
    assert again["trace_id"] == seeded[0]["trace_id"]
    assert len([s for s in _sessions(app) if s["app_id"] == DEMO_APP_ID]) == 1


def _health_server():
    """A loopback HTTP server answering 200 on any path. Returns (server, port)."""
    import http.server
    import threading

    class Ok(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 - the stdlib's name
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ok)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


def _unreachable_proxy(monkeypatch):
    for name in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)


def test_the_browser_opens_even_with_a_proxy_set(monkeypatch):
    import threading

    from stepstitch_service.host import local

    _unreachable_proxy(monkeypatch)
    server, port = _health_server()
    opened = threading.Event()
    monkeypatch.setattr(local.webbrowser, "open", lambda url: opened.set())
    try:
        local._open_when_ready("http://127.0.0.1/dashboard",
                               f"http://127.0.0.1:{port}/healthz", timeout_s=5)
        assert opened.wait(6), "the readiness poll went through the proxy"
    finally:
        server.shutdown()
        server.server_close()


def test_connect_runs_even_with_a_proxy_set(monkeypatch):
    import threading

    from stepstitch_service import cli
    from stepstitch_service.host import local

    _unreachable_proxy(monkeypatch)
    server, port = _health_server()
    called = threading.Event()

    def fake_connect(url, admin, agent):
        called.set()
        return 0

    monkeypatch.setattr(cli, "connect_agent", fake_connect)
    try:
        local._connect_when_ready("claude", port, "adm", timeout_s=5)
        assert called.wait(6), "the readiness poll went through the proxy"
    finally:
        server.shutdown()
        server.server_close()


def test_an_empty_signing_key_id_reads_as_unset(tmp_path, monkeypatch):
    import os

    from stepstitch_service.host import local

    env = os.environ.copy()
    env.update({"STEPSTITCH_SIGNING_KEY": "ab" * 32, "STEPSTITCH_SIGNING_KEY_ID": "",
                "STEPSTITCH_MODE": "local",
                "DATABASE_URL": f"sqlite:///{(tmp_path / 'x.db').as_posix()}"})
    monkeypatch.setattr(os, "environ", env)
    ids = []
    real = local.make_ed25519_signer

    def spy(seed, key_id):
        ids.append(key_id)
        return real(seed, key_id)

    monkeypatch.setattr(local, "make_ed25519_signer", spy)
    local.create_local_app_from_env()
    assert ids == ["stepstitch-host"]
