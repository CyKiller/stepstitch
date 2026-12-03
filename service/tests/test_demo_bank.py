"""The bundled demo bank: a real git repo whose bug lives in code and whose fix is a commit."""

import re
import shutil
import subprocess

import pytest

pytest.importorskip("starlette")
pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")

from starlette.testclient import TestClient  # noqa: E402

from stepstitch_service.host.demo_bank import (  # noqa: E402
    apply_fix,
    create_bank_app,
    ensure_demo_repo,
    head_sha,
    reset_demo_repo,
)

TRANSFER = "/api/accounts/1001/transfer"


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], shell=False, check=True, capture_output=True, text=True
    ).stdout.strip()


def _post(root, amount=25.005):
    return TestClient(create_bank_app(root)).post(TRANSFER, json={"amount": amount})


def test_ensure_demo_repo_makes_one_commit(tmp_path):
    root = tmp_path / "bank"
    sha = ensure_demo_repo(root)
    assert _git(root, "rev-list", "--count", "HEAD") == "1"
    assert _git(root, "log", "-1", "--format=%s") == "Demo bank app (with a bug)"
    assert ensure_demo_repo(root) == sha
    assert head_sha(root) == sha


def test_bank_app_returns_500_before_fix(tmp_path):
    ensure_demo_repo(tmp_path)
    assert _post(tmp_path).status_code == 500


def test_bank_app_serves_pages(tmp_path):
    ensure_demo_repo(tmp_path)
    client = TestClient(create_bank_app(tmp_path))
    for path in ("/", "/accounts/1001/transfer"):
        page = client.get(path)
        assert page.status_code == 200
        assert 'data-testid="amount"' in page.text and ">Send<" in page.text
    assert client.get("/app.js").status_code == 200


def test_apply_fix_commits_and_turns_route_green(tmp_path):
    before = ensure_demo_repo(tmp_path)
    sha, diff = apply_fix(tmp_path)
    assert re.fullmatch(r"[0-9a-f]{40}", sha)
    assert sha != before and head_sha(tmp_path) == sha
    assert _git(tmp_path, "log", "-1", "--format=%s") == "Round the amount before the ledger call"
    assert _post(tmp_path).status_code == 200
    assert "-    ledger.post(account_id, amount)" in diff
    assert "+    ledger.post(account_id, round(amount, 2))" in diff
    assert apply_fix(tmp_path)[0] == sha
    assert _git(tmp_path, "rev-list", "--count", "HEAD") == "2"


def test_reset_returns_to_buggy_commit(tmp_path):
    first = ensure_demo_repo(tmp_path)
    apply_fix(tmp_path)
    (tmp_path / "stray.txt").write_text("x")
    assert reset_demo_repo(tmp_path) == first
    assert head_sha(tmp_path) == first
    assert not (tmp_path / "stray.txt").exists()
    assert _post(tmp_path).status_code == 500


def test_fix_patch_and_template_are_lf():
    from stepstitch_service.host.demo_bank import repo

    for path in [repo.FIX_PATCH, *(repo.TEMPLATE_DIR / n for n in repo.TEMPLATE_FILES)]:
        assert b"\r" not in path.read_bytes()


def test_git_identity_never_touches_user_config(tmp_path):
    def global_name():
        return subprocess.run(
            ["git", "config", "--global", "--get", "user.name"],
            shell=False, capture_output=True, text=True,
        ).stdout

    before = global_name()
    ensure_demo_repo(tmp_path)
    apply_fix(tmp_path)
    reset_demo_repo(tmp_path)
    assert global_name() == before
    assert "StepStitch demo" not in _git(tmp_path, "config", "--local", "--list")


def test_a_half_created_repo_is_repaired(tmp_path):
    """A run that stopped after `git init` (a .git and no commit) is finished, not fatal."""
    root = tmp_path / "bank"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], shell=False, check=True)
    sha = ensure_demo_repo(root)
    assert _git(root, "rev-list", "--count", "HEAD") == "1"
    assert sha == _git(root, "rev-parse", "HEAD")
    assert (root / "transfer.py").is_file()


def test_an_empty_git_folder_never_reads_the_parent_repo(tmp_path):
    """The demo folder usually sits inside the user's own repo. A broken .git in it must be
    repaired, never answered with the user's HEAD."""
    subprocess.run(["git", "init", "-q", str(tmp_path)], shell=False, check=True)
    subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=u", "-c", "user.email=u@x",
                    "commit", "-q", "--allow-empty", "-m", "theirs"], shell=False, check=True)
    theirs = _git(tmp_path, "rev-parse", "HEAD")
    root = tmp_path / ".stepstitch" / "demo" / "demo-bank"
    (root / ".git").mkdir(parents=True)
    sha = ensure_demo_repo(root)
    assert sha != theirs
    assert head_sha(root) == sha
    assert _git(root, "log", "-1", "--format=%s") == "Demo bank app (with a bug)"
    assert _git(tmp_path, "rev-parse", "HEAD") == theirs


def test_failing_user_hooks_never_stop_the_demo(tmp_path, monkeypatch):
    """A user's global hooks (or a template that installs them) do not run in the demo repo."""
    hooks = tmp_path / "hooks"
    hooks.mkdir()
    for name in ("pre-commit", "commit-msg", "prepare-commit-msg"):
        hook = hooks / name
        hook.write_text("#!/bin/sh\necho blocked by a hook >&2\nexit 1\n", encoding="utf-8",
                        newline="\n")
        hook.chmod(0o755)
    template = tmp_path / "template"
    shutil.copytree(hooks, template / "hooks")
    config = tmp_path / "gitconfig"
    config.write_text(
        f"[core]\n\thooksPath = {hooks.as_posix()}\n"
        f"[init]\n\ttemplateDir = {template.as_posix()}\n", encoding="utf-8", newline="\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))

    # The hooks really do block a plain commit here.
    probe = tmp_path / "probe"
    subprocess.run(["git", "init", "-q", str(probe)], shell=False, check=True)
    blocked = subprocess.run(
        ["git", "-C", str(probe), "-c", "user.name=u", "-c", "user.email=u@x", "commit",
         "--allow-empty", "-m", "x"], shell=False, capture_output=True)
    assert blocked.returncode != 0

    root = tmp_path / "bank"
    ensure_demo_repo(root)
    sha, _ = apply_fix(root)
    assert head_sha(root) == sha
    assert _git(root, "rev-list", "--count", "HEAD") == "2"
    assert not (root / ".git" / "hooks" / "pre-commit").exists()


def test_a_repo_the_demo_did_not_make_is_refused(tmp_path):
    """Start over runs `reset --hard` and `clean -fd`: never on someone's own project."""
    _git(tmp_path, "init", "-q")
    (tmp_path / "mine.txt").write_text("keep me\n", encoding="utf-8")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "-c", "user.name=me", "-c", "user.email=me@example.com", "commit",
         "-q", "-m", "mine")
    (tmp_path / "wip.txt").write_text("unsaved\n", encoding="utf-8")
    with pytest.raises(RuntimeError, match="not a repo the demo made"):
        reset_demo_repo(tmp_path)
    with pytest.raises(RuntimeError, match="not a repo the demo made"):
        apply_fix(tmp_path)
    assert (tmp_path / "wip.txt").read_text(encoding="utf-8") == "unsaved\n"
    assert (tmp_path / "mine.txt").exists()
