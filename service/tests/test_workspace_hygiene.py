"""The workspace hygiene script: leftovers are named, private paths never reach origin."""
import importlib.util
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "workspace_hygiene.py"
_spec = importlib.util.spec_from_file_location("workspace_hygiene", _SCRIPT)
wh = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(wh)

DAY = 86400


def test_a_rebase_merged_branch_counts_as_merged():
    # git cherry marks commits whose patch is already upstream with "-": a rebase merge
    # gives them new SHAs, so only patch ids can tell they landed.
    assert wh.unmerged_commits("- 1a2b\n- 3c4d\n") == 0
    assert wh.unmerged_commits("- 1a2b\n+ 3c4d\n") == 1
    assert wh.unmerged_commits("") == 0


def test_local_branches_are_named_by_what_to_do():
    assert "remove it" in wh.classify_local_branch(0, "origin/x", False)
    assert "only on this disk" in wh.classify_local_branch(2, None, False)
    assert "remote branch is gone" in wh.classify_local_branch(1, "origin/x", True)
    assert wh.classify_local_branch(3, "origin/x", False) is None  # pushed, in flight
    # A branch created a moment ago has nothing on it yet: not "merged".
    fresh = wh.classify_local_branch(0, None, False, has_own_commits=False)
    assert "no commits of its own" in fresh


def test_a_pushed_branch_without_a_pull_request_is_flagged_after_a_day():
    stale = wh.classify_remote_branch("fix/x", False, False, 2 * DAY)
    assert stale.startswith("pushed with no open")
    assert wh.classify_remote_branch("fix/x", False, False, 3600) is None  # pushed today
    assert wh.classify_remote_branch("fix/x", True, False, 30 * DAY) is None  # has a PR
    assert "delete the remote branch" in wh.classify_remote_branch("fix/x", False, True, 0)


def test_tool_owned_branches_and_main_are_left_alone():
    for name in ("main", "dependabot/npm_and_yarn/x", "release-please--branches--main"):
        assert wh.classify_remote_branch(name, False, True, 99 * DAY) is None


def test_private_paths_are_files_and_whole_private_directories():
    public = ["service/app.py", "service/tests/test_app.py", "docs/README.md"]
    private = public + ["apps/phone/build.gradle", "apps/phone/src/Main.kt",
                        "service/phone_schema.py", "docs/PHONE.md"]
    only = wh.private_only_paths(private, public)
    assert only == {"apps/phone/build.gradle", "apps/phone/src/Main.kt",
                    "service/phone_schema.py", "docs/PHONE.md"}
    dirs = wh.private_dirs(only, public)
    # The shallowest directory that does not exist publicly; shared dirs are never private.
    assert dirs == {"apps/"}
    hits = wh.private_hits(
        ["apps/phone/NewFile.kt", "service/phone_schema.py", "service/new_public.py"],
        only, dirs)
    assert hits == ["apps/phone/NewFile.kt", "service/phone_schema.py"]


def test_pushes_to_other_remotes_are_never_checked():
    assert wh.pre_push("private", ["refs/heads/a 1 refs/heads/a 0"]) == []
