#!/usr/bin/env python3
"""Workspace hygiene: what is left lying around, and what must never be pushed here.

    python scripts/workspace_hygiene.py              # local + remote (+ private, if set up)
    python scripts/workspace_hygiene.py local        # worktrees, local-only work, leftovers
    python scripts/workspace_hygiene.py remote       # pushed branches with no open PR
    python scripts/workspace_hygiene.py private      # local branches carrying private paths
    python scripts/workspace_hygiene.py install-hook # refuse pushes of private paths to origin

Exit 0 when clean, 1 when there is something to act on. Nothing is ever deleted: each
finding says what to do, and removing a branch or worktree stays the owner's call.

Private paths. Mobile and desktop work lives in a separate private repository, fetched
here as the remote ``private``. A path is private when it exists on ``private/main`` and
not on ``origin/main``. That list is computed on this machine and never written into this
public repository, because the list itself would describe the private product. The
``pre-push`` hook refuses a push to ``origin`` that would add such a path.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

MAX_WORKTREES = 3  # extra worktrees, not counting the main checkout
MAIN = "main"
PUBLIC_REMOTE = "origin"
PRIVATE_REMOTE = "private"
# Branches that tools own and clean up themselves.
TOOL_BRANCH_PREFIXES = ("dependabot/", "release-please--")
STALE_AFTER_SECONDS = 24 * 3600  # "push a branch the day it gets its first commit" + PR
ZERO_SHA = "0" * 40


def git(*args: str, check: bool = True) -> str:
    proc = subprocess.run(["git", *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def has_ref(ref: str) -> bool:
    return subprocess.run(["git", "rev-parse", "-q", "--verify", ref],
                          capture_output=True).returncode == 0


# --- pure decisions (unit-tested) ------------------------------------------------------


def unmerged_commits(cherry_output: str) -> int:
    """Count commits ``git cherry <base> <branch>`` reports as not yet in ``base``.

    ``git cherry`` compares patch ids, so a branch merged by rebase (new SHAs, same
    changes) correctly counts as merged; ``rev-list base..branch`` would not.
    """
    return sum(1 for line in cherry_output.splitlines() if line.startswith("+"))


def classify_local_branch(unmerged: int, upstream: Optional[str], upstream_gone: bool,
                          has_own_commits: bool = True) -> Optional[str]:
    """What, if anything, to do about one local branch (never ``main``).

    ``has_own_commits`` is False for a branch whose tip is already on origin/main: either
    it was merged, or it was just created and nothing is committed on it yet.
    """
    if not has_own_commits:
        return "no commits of its own: remove it if its work was merged, else commit to it"
    if unmerged == 0:
        return "merged into origin/main: remove it (and its worktree)"
    if upstream is None:
        return f"{unmerged} commit(s) exist only on this disk: push it today"
    if upstream_gone:
        return (f"its remote branch is gone but {unmerged} commit(s) are not on "
                "origin/main: push it again or confirm it was abandoned")
    return None


def classify_remote_branch(name: str, has_open_pr: bool, merged: bool,
                           age_seconds: float) -> Optional[str]:
    if name == MAIN or name.startswith(TOOL_BRANCH_PREFIXES):
        return None
    if merged:
        return "merged into main: delete the remote branch"
    if not has_open_pr and age_seconds > STALE_AFTER_SECONDS:
        days = int(age_seconds // 86400)
        return f"pushed with no open pull request ({days} day(s) since its last commit)"
    return None


def private_only_paths(private_tree: Iterable[str], public_tree: Iterable[str]) -> Set[str]:
    """Files on the private repo's main that the public main does not have."""
    return set(private_tree) - set(public_tree)


def private_dirs(private_only: Set[str], public_tree: Iterable[str]) -> Set[str]:
    """Directories that hold private files and do not exist publicly at all.

    A new file under one of these is private even though it is not on private/main yet.
    """
    public_dirs: Set[str] = set()
    for path in public_tree:
        parts = path.split("/")[:-1]
        for i in range(1, len(parts) + 1):
            public_dirs.add("/".join(parts[:i]) + "/")
    dirs: Set[str] = set()
    for path in private_only:
        parts = path.split("/")[:-1]
        for i in range(1, len(parts) + 1):
            d = "/".join(parts[:i]) + "/"
            if d not in public_dirs:
                dirs.add(d)
                break  # the shallowest private directory covers everything below it
    return dirs


def private_hits(paths: Iterable[str], private_files: Set[str], dirs: Set[str]) -> List[str]:
    hits = []
    for path in paths:
        if path in private_files or any(path.startswith(d) for d in dirs):
            hits.append(path)
    return sorted(hits)


# --- checks ------------------------------------------------------------------------------


def _private_sets() -> Optional[Tuple[Set[str], Set[str]]]:
    priv, pub = f"{PRIVATE_REMOTE}/{MAIN}", f"{PUBLIC_REMOTE}/{MAIN}"
    if not (has_ref(priv) and has_ref(pub)):
        return None
    private_tree = git("ls-tree", "-r", "--name-only", priv).splitlines()
    public_tree = git("ls-tree", "-r", "--name-only", pub).splitlines()
    only = private_only_paths(private_tree, public_tree)
    return only, private_dirs(only, public_tree)


def check_local() -> List[str]:
    findings: List[str] = []
    porcelain = git("worktree", "list", "--porcelain").splitlines()
    worktrees = [line[len("worktree "):] for line in porcelain if line.startswith("worktree ")]
    extra = worktrees[1:]
    if len(extra) > MAX_WORKTREES:
        findings.append(f"{len(extra)} worktrees (limit {MAX_WORKTREES}): "
                        + ", ".join(Path(w).name for w in extra))
    base = f"{PUBLIC_REMOTE}/{MAIN}"
    fmt = "%(refname:short)\t%(upstream:short)\t%(upstream:track)"
    for line in git("for-each-ref", "refs/heads", f"--format={fmt}").splitlines():
        name, upstream, track = (line.split("\t") + ["", ""])[:3]
        if name == MAIN:
            continue
        unmerged = unmerged_commits(git("cherry", base, name))
        own = git("rev-list", "--count", f"{base}..{name}").strip() != "0"
        verdict = classify_local_branch(unmerged, upstream or None, "[gone]" in track, own)
        if verdict:
            findings.append(f"local branch {name}: {verdict}")
    return findings


def check_remote() -> List[str]:
    findings: List[str] = []
    try:
        prs = json.loads(subprocess.run(
            ["gh", "pr", "list", "--state", "open", "--limit", "200", "--json", "headRefName"],
            capture_output=True, text=True, check=True).stdout)
    except (OSError, subprocess.CalledProcessError) as exc:
        return [f"could not list pull requests with gh: {exc}"]
    open_heads = {p["headRefName"] for p in prs}
    base = f"{PUBLIC_REMOTE}/{MAIN}"
    now = time.time()
    fmt = "%(refname:short)\t%(committerdate:unix)"
    refs = git("for-each-ref", f"refs/remotes/{PUBLIC_REMOTE}", f"--format={fmt}")
    for line in refs.splitlines():
        ref, stamp = line.split("\t")
        if "/" not in ref:
            continue  # origin/HEAD, which for-each-ref shortens to plain "origin"
        name = ref.split("/", 1)[1]
        if name in (MAIN, "HEAD") or not stamp:
            continue
        merged = unmerged_commits(git("cherry", base, ref)) == 0
        verdict = classify_remote_branch(name, name in open_heads, merged, now - int(stamp))
        if verdict:
            findings.append(f"remote branch {name}: {verdict}")
    return findings


def check_private() -> List[str]:
    sets = _private_sets()
    if sets is None:
        return []  # no private remote here (CI, other clones): nothing to compare against
    files, dirs = sets
    base = f"{PUBLIC_REMOTE}/{MAIN}"
    findings: List[str] = []
    for name in git("for-each-ref", "refs/heads", "--format=%(refname:short)").splitlines():
        added = git("diff", "--name-only", "--diff-filter=A", f"{base}...{name}").splitlines()
        hits = private_hits(added, files, dirs)
        if hits:
            findings.append(f"local branch {name} adds {len(hits)} private path(s) "
                            f"(e.g. {hits[0]}): it belongs in the private repo, never origin")
    return findings


def pre_push(remote_name: str, lines: Sequence[str]) -> List[str]:
    """``pre-push`` hook body: refuse adding private paths to the public remote."""
    if remote_name != PUBLIC_REMOTE:
        return []
    sets = _private_sets()
    if sets is None:
        return []
    files, dirs = sets
    problems: List[str] = []
    for line in lines:
        parts = line.split()
        if len(parts) != 4:
            continue
        local_ref, local_sha, remote_ref, remote_sha = parts
        if local_sha == ZERO_SHA:
            continue  # deleting a remote branch adds nothing
        base = remote_sha if remote_sha != ZERO_SHA else f"{PUBLIC_REMOTE}/{MAIN}"
        added = git("diff", "--name-only", "--diff-filter=A", f"{base}...{local_sha}").splitlines()
        hits = private_hits(added, files, dirs)
        if hits:
            problems.append(f"{local_ref} -> {remote_ref} adds private path(s): "
                            + ", ".join(hits[:5]) + (" ..." if len(hits) > 5 else ""))
    return problems


HOOK = """#!/bin/sh
# Installed by scripts/workspace_hygiene.py install-hook: private paths never reach origin.
exec python "$(git rev-parse --show-toplevel)/scripts/workspace_hygiene.py" pre-push "$1"
"""


def install_hook() -> str:
    hooks = Path(git("rev-parse", "--git-common-dir").strip()) / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    target = hooks / "pre-push"
    if target.exists() and "workspace_hygiene.py" not in target.read_text(encoding="utf-8"):
        raise SystemExit(f"{target} already exists and is not ours; merge it by hand.")
    target.write_text(HOOK, encoding="utf-8", newline="\n")
    target.chmod(0o755)
    return str(target)


def main(argv: Sequence[str]) -> int:
    cmd = argv[0] if argv else "all"
    if cmd == "install-hook":
        print(f"installed {install_hook()}")
        return 0
    if cmd == "pre-push":
        problems = pre_push(argv[1] if len(argv) > 1 else "", sys.stdin.read().splitlines())
        for p in problems:
            print(f"push refused: {p}", file=sys.stderr)
        if problems:
            print("Mobile and desktop work lives in the private repo (remote 'private').",
                  file=sys.stderr)
        return 1 if problems else 0
    checks: Dict[str, object] = {"local": check_local, "remote": check_remote,
                                 "private": check_private}
    selected = list(checks) if cmd == "all" else [cmd]
    if any(c not in checks for c in selected):
        print(__doc__)
        return 2
    findings: List[str] = []
    for name in selected:
        findings += checks[name]()  # type: ignore[operator]
    for f in findings:
        print(f"- {f}")
    print("clean" if not findings else f"{len(findings)} thing(s) to act on")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
