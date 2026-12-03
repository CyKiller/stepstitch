#!/usr/bin/env python3
"""Workspace hygiene: what is left lying around, and what must never be pushed here.

    python scripts/workspace_hygiene.py              # local + remote
    python scripts/workspace_hygiene.py local        # worktrees, local-only work, leftovers
    python scripts/workspace_hygiene.py remote       # pushed branches with no open PR

Exit 0 when clean, 1 when there is something to act on. Nothing is ever deleted: each
finding says what to do, and removing a branch or worktree stays the owner's call.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Sequence

MAX_WORKTREES = 3  # extra worktrees, not counting the main checkout
MAIN = "main"
PUBLIC_REMOTE = "origin"
# Branches that tools own and clean up themselves.
TOOL_BRANCH_PREFIXES = ("dependabot/", "release-please--")
STALE_AFTER_SECONDS = 24 * 3600  # "push a branch the day it gets its first commit" + PR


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


# --- checks ------------------------------------------------------------------------------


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


def main(argv: Sequence[str]) -> int:
    cmd = argv[0] if argv else "all"
    checks: Dict[str, object] = {"local": check_local, "remote": check_remote}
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
