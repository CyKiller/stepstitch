"""Git operations for the demo bank repo.

Every call is a fixed argv with shell=False. The git identity is passed per command, so the
user's own git config is never read for identity and never written. The user's hooks and
templates never run here either: ``core.hooksPath`` points at the null device, commits pass
``--no-verify``, and ``init`` copies no template. A hook that fails (or a template that
installs one) would otherwise stop the demo for a reason that has nothing to do with it.

Every command but ``init`` names the repo with ``--git-dir`` and ``--work-tree``. Plain
``git -C <folder>`` walks up when the folder is not a repo yet (or its ``.git`` is broken),
and the demo folder usually sits inside the user's own project: their HEAD must never be
read as the demo's.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATE_DIR = HERE / "template"
FIX_PATCH = HERE / "fix.patch"
TEMPLATE_FILES = ("index.html", "app.js", "transfer.py")

# Written inside .git at init. apply_fix and reset_demo_repo (which runs `reset --hard` and
# `clean -fd`) refuse a repo that does not carry it, so they can never touch someone's own
# project.
MARKER_NAME = "stepstitch-demo-repo"
NOT_DEMO_REPO = "This folder is not a repo the demo made, so the demo will not change it."

INIT_MESSAGE = "Demo bank app (with a bug)"
FIX_MESSAGE = "Round the amount before the ledger call"
CRLF, LF = b"\r\n", b"\n"

_IDENTITY = ["-c", "user.name=StepStitch demo", "-c", "user.email=demo@stepstitch.invalid"]
_SAFE = [
    "-c", "core.autocrlf=false",
    "-c", "commit.gpgsign=false",
    "-c", f"core.hooksPath={os.devnull}",
]


class DemoGitMissing(RuntimeError):
    """git is not installed or not on PATH."""


def _run(argv: list, check: bool, data: bytes | None) -> subprocess.CompletedProcess[bytes]:
    try:
        return subprocess.run(argv, shell=False, check=check, capture_output=True, input=data)
    except FileNotFoundError as exc:
        raise DemoGitMissing("git is not installed or not on PATH") from exc


def _git(root: Path, *args: str, check: bool = True,
         data: bytes | None = None) -> subprocess.CompletedProcess[bytes]:
    root = Path(root).resolve()
    argv = [
        "git",
        "-C",
        str(root),
        f"--git-dir={root / '.git'}",
        f"--work-tree={root}",
        *_IDENTITY,
        *_SAFE,
        *args,
    ]
    return _run(argv, check, data)


def _out(root: Path, *args: str) -> str:
    return _git(root, *args).stdout.decode("utf-8").strip()


def head_sha(root: Path) -> str:
    return _out(root, "rev-parse", "HEAD")


def parent_sha(root: Path, sha: str) -> str:
    """The commit ``sha`` was made on: the buggy code a fix is measured against."""
    return _out(root, "rev-parse", f"{sha}^")


def _init_sha(root: Path) -> str:
    return _out(root, "rev-list", "--max-parents=0", "HEAD").splitlines()[0]


def _has_head(root: Path) -> bool:
    if not (Path(root) / ".git").exists():
        return False
    return _git(root, "rev-parse", "--verify", "-q", "HEAD", check=False).returncode == 0


def ensure_demo_repo(root: Path) -> str:
    """Create the demo repo with one commit, or return HEAD of the existing one.

    A half-created repo (``.git`` there, but no commit: a run stopped mid-way, or git
    failed) is repaired by initialising it again and committing the template.
    """
    root = Path(root)
    if _has_head(root):
        return head_sha(root)
    root.mkdir(parents=True, exist_ok=True)
    for name in TEMPLATE_FILES:
        data = (TEMPLATE_DIR / name).read_bytes().replace(CRLF, LF)
        (root / name).write_bytes(data)
    # `init` creates (or re-initialises) root/.git itself, so it is the one command run
    # with -C alone. An empty --template copies none of the user's template hooks.
    _run(["git", "-C", str(root.resolve()), *_SAFE, "init", "--template="], True, None)
    _git(root, "add", "-A")
    _git(root, "commit", "--no-verify", "-m", INIT_MESSAGE)
    (root / ".git" / MARKER_NAME).write_text("made by stepstitch start --demo\n", encoding="utf-8")
    return head_sha(root)


def _require_demo_repo(root: Path) -> None:
    if not (Path(root) / ".git" / MARKER_NAME).is_file():
        raise RuntimeError(NOT_DEMO_REPO)


def _fix_commit(root: Path) -> str | None:
    out = _out(root, "log", "--format=%H", "--fixed-strings", f"--grep={FIX_MESSAGE}", "-n", "1")
    return out or None


def _show(root: Path, sha: str) -> str:
    return _git(root, "show", "--format=", "--no-color", sha).stdout.decode("utf-8")


def apply_fix(root: Path) -> tuple[str, str]:
    """Apply fix.patch and commit it. A no-op returning the existing fix if already applied."""
    root = Path(root)
    ensure_demo_repo(root)
    _require_demo_repo(root)
    existing = _fix_commit(root)
    if existing:
        return existing, _show(root, existing)
    patch = FIX_PATCH.read_bytes().replace(CRLF, LF)
    proc = _git(root, "apply", "-", check=False, data=patch)
    if proc.returncode != 0:
        raise RuntimeError("fix.patch did not apply: " + proc.stderr.decode("utf-8", "replace"))
    _git(root, "add", "-A")
    _git(root, "commit", "--no-verify", "-m", FIX_MESSAGE)
    sha = head_sha(root)
    return sha, _show(root, sha)


def reset_demo_repo(root: Path) -> str:
    """Return the repo to the first (buggy) commit and drop untracked files."""
    root = Path(root)
    _require_demo_repo(root)
    sha = _init_sha(root)
    _git(root, "reset", "--hard", sha)
    _git(root, "clean", "-fd")
    return sha
