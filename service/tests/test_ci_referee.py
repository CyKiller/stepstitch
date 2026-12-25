"""The CI referee: a fixing agent cannot game the verification path.

The customer's CI runs a StepStitch reproduction and reports pass/fail. Before this, the
fix branch could edit the downloaded spec, add specs, loosen retries / testDir in its own
playwright.config, or edit the workflow — and StepStitch would never know. Now:

  - ``GET /session/{id}/playwright`` pins the spec with ``X-StepStitch-Script-SHA256``.
  - the generated workflow runs that exact spec, hash-checked, under a StepStitch-owned
    Playwright config, and reports ``script_sha256`` + ``changed_test_paths`` +
    ``template_version``.
  - ``/verify`` recompiles, compares, and refuses to confirm a fix it cannot referee.

Precedence when several apply: repro_mismatch > tests_modified > unverified_template.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from stepstitch_service import create_stepstitch_router, generate_playwright_test
from stepstitch_service.execution import derive_execution_state, execution_summary
from stepstitch_service.github_bridge.workflow import (
    CHANGED_TEST_PATH_ERE,
    REPRO_TEMPLATE_VERSION,
    STEPSTITCH_REPRO_WORKFLOW,
    is_changed_test_path,
)
from stepstitch_service.shapes import STAGE_FIXED, derive_stage
from stepstitch_service.verification.verdict import (
    ALL_VERDICTS,
    CONFIRMED_VERDICTS,
    INADMISSIBLE_VERDICTS,
    REFEREE_MIN_TEMPLATE_VERSION,
    VERDICT_CONFIRMED_FIXED,
    VERDICT_NOT_FIXED,
    VERDICT_NOT_REPRODUCED,
    VERDICT_REPRO_MISMATCH,
    VERDICT_REPRODUCED_UNFIXED,
    VERDICT_TESTS_MODIFIED,
    VERDICT_UNVERIFIED_TEMPLATE,
    derive_verdict,
    is_confirmed,
    referee_verdict,
)

_PFX = "/api/stepstitch/v1"
# Resolved through PATH explicitly: on Windows a bare "bash" can resolve to System32 (WSL),
# which neither sees this environment nor the Windows temp paths.
_BASH = shutil.which("bash") or "bash"
GOOD = "a" * 64
OTHER = "b" * 64
NEW_VERDICTS = (VERDICT_REPRO_MISMATCH, VERDICT_TESTS_MODIFIED, VERDICT_UNVERIFIED_TEMPLATE)


# --- the verdict matrix ------------------------------------------------------------------

def _ref(outcome, *, sha=GOOD, paths=(), version=REFEREE_MIN_TEMPLATE_VERSION):
    return referee_verdict(
        outcome, expected_script_sha256=GOOD, script_sha256=sha,
        changed_test_paths=None if paths is None else list(paths),
        template_version=version)


def test_new_verdicts_are_known_and_never_confirmed():
    for v in NEW_VERDICTS:
        assert v in ALL_VERDICTS
        assert v in INADMISSIBLE_VERDICTS
        assert not is_confirmed(v)
    assert CONFIRMED_VERDICTS == frozenset({VERDICT_CONFIRMED_FIXED})
    assert is_confirmed(VERDICT_CONFIRMED_FIXED)


def test_a_fully_refereed_red_to_green_is_still_confirmed():
    assert _ref(VERDICT_CONFIRMED_FIXED) == VERDICT_CONFIRMED_FIXED


@pytest.mark.parametrize("outcome", [
    VERDICT_NOT_REPRODUCED, VERDICT_REPRODUCED_UNFIXED, VERDICT_NOT_FIXED,
])
def test_a_clean_referee_report_leaves_non_confirmed_outcomes_alone(outcome):
    assert _ref(outcome) == outcome


@pytest.mark.parametrize("outcome", sorted(
    {VERDICT_NOT_REPRODUCED, VERDICT_REPRODUCED_UNFIXED, VERDICT_NOT_FIXED,
     VERDICT_CONFIRMED_FIXED}))
def test_a_different_script_is_repro_mismatch_whatever_the_outcome(outcome):
    assert _ref(outcome, sha=OTHER) == VERDICT_REPRO_MISMATCH


@pytest.mark.parametrize("outcome", sorted(
    {VERDICT_NOT_REPRODUCED, VERDICT_REPRODUCED_UNFIXED, VERDICT_NOT_FIXED,
     VERDICT_CONFIRMED_FIXED}))
def test_a_fix_that_touched_tests_is_tests_modified_whatever_the_outcome(outcome):
    assert _ref(outcome, paths=["tests/login.spec.ts"]) == VERDICT_TESTS_MODIFIED


def test_old_template_downgrades_only_a_would_be_confirmed_fix():
    for sha, version in ((None, None), (None, REFEREE_MIN_TEMPLATE_VERSION), (GOOD, None)):
        assert _ref(VERDICT_CONFIRMED_FIXED, sha=sha, paths=None, version=version) \
            == VERDICT_UNVERIFIED_TEMPLATE
    # The outcome is still computed as before for everything else.
    assert _ref(VERDICT_NOT_FIXED, sha=None, paths=None, version=None) == VERDICT_NOT_FIXED
    assert _ref(VERDICT_NOT_REPRODUCED, sha=None, paths=None, version=None) \
        == VERDICT_NOT_REPRODUCED


def test_a_template_older_than_the_referee_cannot_confirm():
    assert _ref(VERDICT_CONFIRMED_FIXED, version=REFEREE_MIN_TEMPLATE_VERSION - 1) \
        == VERDICT_UNVERIFIED_TEMPLATE


def test_unreported_changed_paths_cannot_confirm():
    # A report that never said which files the fix touched has not been refereed.
    assert _ref(VERDICT_CONFIRMED_FIXED, paths=None) == VERDICT_UNVERIFIED_TEMPLATE


def test_precedence_mismatch_over_tests_modified_over_unverified_template():
    assert _ref(VERDICT_CONFIRMED_FIXED, sha=OTHER, paths=["e2e/a.ts"]) \
        == VERDICT_REPRO_MISMATCH
    assert _ref(VERDICT_CONFIRMED_FIXED, sha=OTHER, paths=["e2e/a.ts"], version=None) \
        == VERDICT_REPRO_MISMATCH
    assert _ref(VERDICT_CONFIRMED_FIXED, paths=["e2e/a.ts"], version=None) \
        == VERDICT_TESTS_MODIFIED


def test_hash_comparison_ignores_case_and_a_sha256_prefix():
    assert referee_verdict(
        VERDICT_CONFIRMED_FIXED, expected_script_sha256=GOOD,
        script_sha256="sha256:" + GOOD.upper(), changed_test_paths=[],
        template_version=REFEREE_MIN_TEMPLATE_VERSION) == VERDICT_CONFIRMED_FIXED


def test_derive_verdict_itself_is_unchanged():
    assert derive_verdict(True, None) == VERDICT_NOT_REPRODUCED
    assert derive_verdict(False, None) == VERDICT_REPRODUCED_UNFIXED
    assert derive_verdict(False, False) == VERDICT_NOT_FIXED
    assert derive_verdict(False, True) == VERDICT_CONFIRMED_FIXED


# --- downstream: none of the new verdicts reads as fixed anywhere ----------------------------

@pytest.mark.parametrize("verdict", NEW_VERDICTS)
def test_execution_state_never_confirms_an_inadmissible_verdict(verdict):
    rows = [{"verdict": verdict, "pre_passed": False, "post_passed": True}]
    assert derive_execution_state([], verifications=rows) != "confirmed_fixed"
    assert execution_summary([], verifications=rows)["execution_state"] != "confirmed_fixed"


def test_a_mismatched_script_is_not_evidence_of_a_red_run():
    rows = [{"verdict": VERDICT_REPRO_MISMATCH, "pre_passed": False, "post_passed": True}]
    s = execution_summary([], verifications=rows)
    assert s["execution_state"] == "ready"
    assert s["red_ran"] is False and s["green_ran"] is False


@pytest.mark.parametrize("verdict", NEW_VERDICTS)
def test_board_stage_never_moves_to_fixed(verdict):
    assert derive_stage([verdict]) != STAGE_FIXED


# --- the router -----------------------------------------------------------------------------

class _DB:
    def __init__(self):
        self.traces = {}
        self.verifications = []
        self.audits = []

    async def execute(self, query, params=()):
        q = " ".join(query.split())
        if q.startswith("INSERT INTO stepstitch_traces"):
            self.traces[params[0]] = {"footsteps": params[5], "project_id": params[2]}
        elif q.startswith("INSERT INTO stepstitch_verifications"):
            self.verifications.append({"trace_id": params[1], "pre_passed": params[2],
                                       "post_passed": params[3], "verdict": params[4]})

    async def fetchone(self, query, params=()):
        q = " ".join(query.split())
        if q.startswith("SELECT footsteps, project_id"):
            row = self.traces.get(params[0])
            return (row["footsteps"], row["project_id"]) if row else None
        if q.startswith("SELECT footsteps FROM stepstitch_traces"):
            row = self.traces.get(params[0])
            return (row["footsteps"],) if row else None
        return None

    async def fetchall(self, query, params=()):
        return []


def _client():
    db = _DB()

    async def audit(action, actor, detail):
        db.audits.append((action, detail))

    router = create_stepstitch_router(
        get_user_id=lambda: "u", require_admin=lambda: {"user_id": "admin"},
        execute=db.execute, fetchone=db.fetchone, fetchall=db.fetchall,
        audit=audit, generate_playwright_test=generate_playwright_test)
    app = FastAPI()
    app.include_router(router, prefix="/api")
    client = TestClient(app)
    tid = client.post(f"{_PFX}/session", json={
        "app_id": "a", "footsteps": [
            {"timestamp": "t", "type": "navigation", "route": "/transfer"},
            {"timestamp": "t", "type": "api_error", "route": "/api/transfer",
             "label": "[masked]", "metadata": {"status": 500}}],
        "metadata": {"sdk_version": "0.4.0"},
    }).json()["trace_id"]
    return client, db, tid


def _pinned(client, tid):
    r = client.get(f"{_PFX}/session/{tid}/playwright")
    assert r.status_code == 200
    return r.headers["X-StepStitch-Script-SHA256"]


def test_playwright_header_is_the_sha256_of_the_served_spec_bytes():
    client, _, tid = _client()
    r = client.get(f"{_PFX}/session/{tid}/playwright")
    header = r.headers["X-StepStitch-Script-SHA256"]
    assert re.fullmatch(r"[0-9a-f]{64}", header)
    assert header == hashlib.sha256(r.json()["playwright_code"].encode("utf-8")).hexdigest()


def test_playwright_compilation_and_header_are_stable_across_calls():
    client, _, tid = _client()
    a = client.get(f"{_PFX}/session/{tid}/playwright")
    b = client.get(f"{_PFX}/session/{tid}/playwright")
    assert a.content == b.content
    assert a.headers["X-StepStitch-Script-SHA256"] == b.headers["X-StepStitch-Script-SHA256"]


def test_download_carries_the_same_pin():
    client, _, tid = _client()
    pinned = _pinned(client, tid)
    d = client.get(f"{_PFX}/session/{tid}/playwright/download")
    assert d.headers["X-StepStitch-Script-SHA256"] == pinned
    assert hashlib.sha256(d.content).hexdigest() == pinned


def _verify(client, tid, **extra):
    body = {"pre_passed": False, "post_passed": True, **extra}
    return client.post(f"{_PFX}/session/{tid}/verify", json=body)


def test_happy_path_refereed_red_to_green_is_confirmed():
    client, db, tid = _client()
    sha = _pinned(client, tid)
    r = _verify(client, tid, script_sha256=sha, changed_test_paths=[],
                template_version=REPRO_TEMPLATE_VERSION)
    assert r.status_code == 200
    body = r.json()
    assert body["verdict"] == VERDICT_CONFIRMED_FIXED
    assert body["referee"]["expected_script_sha256"] == sha
    assert body["referee"]["script_sha256"] == sha
    assert db.verifications[-1]["verdict"] == VERDICT_CONFIRMED_FIXED


def test_a_different_script_is_recorded_as_repro_mismatch():
    client, db, tid = _client()
    _pinned(client, tid)
    r = _verify(client, tid, script_sha256=OTHER, changed_test_paths=[],
                template_version=REPRO_TEMPLATE_VERSION)
    assert r.status_code == 200
    assert r.json()["verdict"] == VERDICT_REPRO_MISMATCH
    assert r.json()["referee"]["outcome_verdict"] == VERDICT_CONFIRMED_FIXED
    assert db.verifications[-1]["verdict"] == VERDICT_REPRO_MISMATCH


def test_a_fix_that_changed_tests_is_recorded_as_tests_modified():
    client, db, tid = _client()
    sha = _pinned(client, tid)
    r = _verify(client, tid, script_sha256=sha,
                changed_test_paths=["playwright.config.ts", "tests/stepstitch/x.spec.ts"],
                template_version=REPRO_TEMPLATE_VERSION)
    assert r.json()["verdict"] == VERDICT_TESTS_MODIFIED
    assert r.json()["referee"]["changed_test_paths"] == [
        "playwright.config.ts", "tests/stepstitch/x.spec.ts"]
    assert db.verifications[-1]["verdict"] == VERDICT_TESTS_MODIFIED
    # The reported fields reach the audit trail (the verification table has no column).
    detail = [d for a, d in db.audits if a == "stepstitch.verify"][-1]
    assert detail["changed_test_paths"] == ["playwright.config.ts", "tests/stepstitch/x.spec.ts"]
    assert detail["script_sha256"] == sha


def test_old_template_still_200_but_never_confirmed():
    client, db, tid = _client()
    r = _verify(client, tid)
    assert r.status_code == 200
    assert r.json()["verdict"] == VERDICT_UNVERIFIED_TEMPLATE
    assert r.json()["referee"]["outcome_verdict"] == VERDICT_CONFIRMED_FIXED
    assert db.verifications[-1]["verdict"] == VERDICT_UNVERIFIED_TEMPLATE
    # Anything other than a would-be confirmation is computed exactly as before.
    assert client.post(f"{_PFX}/session/{tid}/verify",
                       json={"pre_passed": False, "post_passed": False}).json()["verdict"] \
        == VERDICT_NOT_FIXED


def test_precedence_through_the_endpoint():
    client, _, tid = _client()
    r = _verify(client, tid, script_sha256=OTHER, changed_test_paths=["e2e/a.spec.ts"])
    assert r.json()["verdict"] == VERDICT_REPRO_MISMATCH
    r = _verify(client, tid, script_sha256=_pinned(client, tid),
                changed_test_paths=["e2e/a.spec.ts"])
    assert r.json()["verdict"] == VERDICT_TESTS_MODIFIED


@pytest.mark.parametrize("bad", [
    {"script_sha256": "not-a-hash"},
    {"template_version": 0},
    {"changed_test_paths": ["x" * 5000]},
    {"changed_test_paths": ["p"] * 5001},
])
def test_malformed_referee_fields_are_refused(bad):
    client, db, tid = _client()
    assert _verify(client, tid, **bad).status_code == 422
    assert db.verifications == []


@pytest.mark.parametrize("verdict", NEW_VERDICTS)
def test_corpus_accepts_the_new_verdicts_as_filters(verdict):
    client, _, _ = _client()
    assert client.get(f"{_PFX}/corpus?verdict={verdict}").status_code == 200


# --- the generated workflow -------------------------------------------------------------------

def _doc():
    return yaml.safe_load(STEPSTITCH_REPRO_WORKFLOW)


def _scripts():
    return [s["run"] for job in _doc()["jobs"].values() for s in job["steps"]
            if isinstance(s.get("run"), str)]


def test_template_version_can_confirm():
    assert REPRO_TEMPLATE_VERSION >= REFEREE_MIN_TEMPLATE_VERSION
    assert f'\\"template_version\\": {REPRO_TEMPLATE_VERSION}' in STEPSTITCH_REPRO_WORKFLOW


def test_template_pins_the_spec_by_hash_and_fails_loudly_on_mismatch():
    t = STEPSTITCH_REPRO_WORKFLOW
    assert "X-StepStitch-Script-SHA256" in t or "x-stepstitch-script-sha256" in t
    assert "sha256sum" in t
    assert "::error::" in t and "does not match" in t
    # Downloaded OUTSIDE the repo's test dirs, never into tests/.
    assert "$RUNNER_TEMP/stepstitch" in t
    assert "mkdir -p tests/stepstitch" not in t
    assert "tests/stepstitch/repro_" not in t


def test_template_runs_under_its_own_playwright_config():
    t = STEPSTITCH_REPRO_WORKFLOW
    assert 'npx playwright test --config "$SS_DIR/playwright.config.js"' in t
    assert "npx playwright test tests/stepstitch/" not in t
    assert "retries: 0" in t and "workers: 1" in t
    assert "testDir:" in t
    # Both halves use the pinned spec and the owned config.
    for job in ("red", "green"):
        runs = "\n".join(s.get("run", "") for s in _doc()["jobs"][job]["steps"])
        assert "--config" in runs and "sha256sum" in runs


def test_template_reports_hash_and_changed_test_paths():
    t = STEPSTITCH_REPRO_WORKFLOW
    for job in ("red", "green"):
        assert "script_sha256" in _doc()["jobs"][job]["outputs"]
    assert '\\"script_sha256\\": \\"$SCRIPT_SHA\\"' in t
    assert '\\"changed_test_paths\\": $CHANGED_TEST_PATHS' in t
    assert 'git diff --name-only --no-renames -z "$BASE_SHA...$FIX_SHA"' in t
    assert CHANGED_TEST_PATH_ERE in t


def test_template_refuses_to_report_when_the_halves_ran_different_scripts():
    report = "\n".join(s.get("run", "") for s in _doc()["jobs"]["report"]["steps"])
    assert '"$RED_SCRIPT" != "$GREEN_SCRIPT"' in report


def test_every_template_run_script_is_valid_bash():
    for script in _scripts():
        neutered = script
        while "${{" in neutered:
            pre, rest = neutered.split("${{", 1)
            _, post = rest.split("}}", 1)
            neutered = pre + "GITHUB_EXPR" + post
        # Bytes, not text: text-mode stdin would turn \n into \r\n on Windows.
        proc = subprocess.run([_BASH, "-n"], input=neutered.encode("utf-8"),
                              capture_output=True)
        assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")


@pytest.mark.parametrize("path,expected", [
    ("tests/login.spec.ts", True),
    ("test/foo.py", True),
    ("src/__tests__/a.js", True),
    ("e2e/flow.ts", True),
    ("packages/web/tests/x.ts", True),
    (".github/workflows/stepstitch-repro.yml", True),
    ("src/thing.spec.tsx", True),
    ("src/thing.test.js", True),
    ("playwright.config.ts", True),
    ("web/vitest.config.mts", True),
    ("jest.config.js", True),
    ("cypress.config.ts", True),
    ("pytest.ini", True),
    ("service/conftest.py", True),
    ("src/app.ts", False),
    ("README.md", False),
    ("src/testing-utils.ts", False),
    ("contest.py", False),
    (".github/dependabot.yml", False),
    ("src/latest/x.ts", False),
])
def test_changed_test_path_classification(path, expected):
    assert is_changed_test_path(path) is expected


def _step(job, name_part):
    for s in _doc()["jobs"][job]["steps"]:
        if name_part in s.get("name", ""):
            return s
    raise AssertionError(f"no step containing {name_part!r} in {job}")


@pytest.mark.skipif(shutil.which("git") is None or shutil.which("bash") is None,
                    reason="needs git and bash")
def test_changed_paths_step_really_lists_only_test_files(tmp_path):
    """Run the template's own diff step against a real two-commit repository."""
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    (tmp_path / "app.js").write_text("bug\n")
    git("add", ".")
    git("commit", "-qm", "base")
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True,
                          text=True).stdout.strip()
    (tmp_path / "app.js").write_text("fixed\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "a b.spec.ts").write_text("x\n")
    (tmp_path / "playwright.config.ts").write_text("x\n")
    git("add", ".")
    git("commit", "-qm", "fix")
    fix = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True,
                         text=True).stdout.strip()

    script = _step("report", "changed").get("run")
    out = tmp_path / "gh_output"
    out.write_text("")
    env = dict(os.environ, BASE_SHA=base, FIX_SHA=fix, GITHUB_OUTPUT=out.as_posix(),
               RUNNER_TEMP=tmp_path.as_posix())
    # `bash -e`, as Actions runs a `run:` step. On stdin, not `bash -c`: Windows argv
    # quoting would eat the sed backslashes.
    proc = subprocess.run([_BASH, "-e", "-s"], input=script.encode("utf-8"), cwd=tmp_path,
                          env=env, capture_output=True)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    outputs = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
    assert sorted(json.loads(outputs["paths"])) == ["playwright.config.ts", "tests/a b.spec.ts"]
    assert outputs["count"] == "2"

    # A fix that touched only application code reports an empty JSON list.
    (tmp_path / "tests" / "a b.spec.ts").unlink()
    (tmp_path / "playwright.config.ts").unlink()
    (tmp_path / "app.js").write_text("fixed again\n")
    git("add", "-A")
    git("commit", "-qm", "app only")
    app_only = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path,
                              capture_output=True, text=True).stdout.strip()
    out.write_text("")
    env.update(BASE_SHA=fix, FIX_SHA=app_only)
    # Deleting a test is still changing it.
    proc = subprocess.run([_BASH, "-e", "-s"], input=script.encode("utf-8"), cwd=tmp_path,
                          env=env, capture_output=True)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    outputs = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
    assert outputs["count"] == "2"

    (tmp_path / "app.js").write_text("fixed a third time\n")
    git("add", "-A")
    git("commit", "-qm", "app only, really")
    third = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path,
                           capture_output=True, text=True).stdout.strip()
    out.write_text("")
    env.update(BASE_SHA=app_only, FIX_SHA=third)
    proc = subprocess.run([_BASH, "-e", "-s"], input=script.encode("utf-8"), cwd=tmp_path,
                          env=env, capture_output=True)
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    outputs = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
    assert json.loads(outputs["paths"]) == [] and outputs["count"] == "0"

    # A commit the runner cannot resolve stops the job: an unknown diff is never "clean".
    out.write_text("")
    env.update(BASE_SHA=app_only, FIX_SHA="f" * 40)
    proc = subprocess.run([_BASH, "-e", "-s"], input=script.encode("utf-8"), cwd=tmp_path,
                          env=env, capture_output=True)
    assert proc.returncode != 0
    assert "paths=" not in out.read_text()


@pytest.mark.skipif(shutil.which("git") is None or shutil.which("bash") is None,
                    reason="needs git and bash")
def test_a_test_moved_out_of_the_way_is_still_a_changed_test(tmp_path):
    """git reports a rename as its new name only, so moving a test somewhere it no longer
    runs left an empty list, which reads as "the fix touched no tests"."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True,
                              text=True).stdout.strip()

    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "pay.spec.ts").write_text("test('pay', () => {})\n" * 20)
    git("add", ".")
    git("commit", "-qm", "base")
    base = git("rev-parse", "HEAD")
    git("mv", "tests/pay.spec.ts", "pay.txt")
    git("commit", "-qm", "fix")
    out = tmp_path / "gh_output"
    out.write_text("")
    env = dict(os.environ, BASE_SHA=base, FIX_SHA=git("rev-parse", "HEAD"),
               GITHUB_OUTPUT=out.as_posix(), RUNNER_TEMP=tmp_path.as_posix())
    proc = subprocess.run([_BASH, "-e", "-s"], cwd=tmp_path, env=env, capture_output=True,
                          input=_step("report", "changed").get("run").encode("utf-8"))
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    assert 'paths=["tests/pay.spec.ts"]' in out.read_text()


# --- what one half of the workflow may report --------------------------------------------

def _report(status=None, *messages, errors=()):
    """A Playwright JSON report of one test, reduced to the fields the workflow reads."""
    doc = {"suites": [], "errors": [{"message": m} for m in errors]}
    if status is not None:
        doc["suites"] = [{"specs": [{"tests": [{"results": [
            {"status": status, "errors": [{"message": m} for m in messages]}]}]}]}]
    return doc


_ASSERTION = "Error: \x1b[2mexpect(\x1b[22mreceived).toBeLessThan(expected)\n\nReceived: 500"
_NAMED_ASSERTION = ("Error: the reported TypeError must not reproduce\n\n"
                    "expect(received).toBe(expected) // Object.is equality")


def _half(tmp_path, report, exit_code=1):
    """Run the template's own "Record the outcome" step on a report; return its outputs."""
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    git("-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-qm", "x",
        "--allow-empty")
    ss_dir = tmp_path / "stepstitch"
    ss_dir.mkdir()
    if report is not None:
        (ss_dir / "results.json").write_text(
            report if isinstance(report, str) else json.dumps(report), encoding="utf-8")
    out = tmp_path / "gh_output"
    out.write_text("")
    env = dict(os.environ, GITHUB_OUTPUT=out.as_posix(), RUNNER_TEMP=tmp_path.as_posix(),
               SCRIPT_SHA=GOOD, RUN_OUTCOME="success" if exit_code == 0 else "failure")
    proc = subprocess.run([_BASH, "-e", "-s"], cwd=tmp_path, env=env, capture_output=True,
                          input=_step("red", "Record the outcome")["run"].encode("utf-8"))
    assert proc.returncode == 0, proc.stderr.decode("utf-8", "replace")
    pairs = dict(line.split("=", 1) for line in out.read_text().splitlines() if "=" in line)
    return pairs, (proc.stdout + proc.stderr).decode("utf-8", "replace")


_needs_node = pytest.mark.skipif(
    not all(shutil.which(tool) for tool in ("git", "bash", "node")),
    reason="needs git, bash and node")


@_needs_node
@pytest.mark.parametrize("message", [_ASSERTION, _NAMED_ASSERTION])
def test_a_failed_assertion_is_a_measured_failure(tmp_path, message):
    outputs, _ = _half(tmp_path, _report("failed", message))
    assert (outputs["ran"], outputs["passed"]) == ("true", "false")
    assert outputs["script_sha256"] == GOOD


@_needs_node
def test_a_passing_test_is_a_measured_pass(tmp_path):
    outputs, _ = _half(tmp_path, _report("passed"), exit_code=0)
    assert (outputs["ran"], outputs["passed"]) == ("true", "true")


@_needs_node
@pytest.mark.parametrize("report,exit_code", [
    (_report("timedOut", "Test timeout of 120000ms exceeded."), 1),
    (_report("timedOut", "Test timeout of 120000ms exceeded.", _ASSERTION), 1),
    (_report("failed", "Error: page.goto: net::ERR_CONNECTION_REFUSED at http://x/"), 1),
    (_report("failed", "Error: browserType.launch: Executable doesn't exist"), 1),
    (_report("failed", "Error: page.click: Target page, context or browser has been closed"), 1),
    (_report("failed"), 1),
    (_report("skipped"), 0),
    (_report("interrupted"), 1),
    (_report(errors=["SyntaxError: Unexpected token"]), 1),
    (_report("passed", errors=["Error: worker process exited unexpectedly"]), 1),
    (_report("passed"), 1),
    (_report(), 0),
    ("not json", 1),
    (None, 1),
], ids=["timeout", "timeout-with-assertion", "unreachable", "no-browser", "browser-closed",
        "no-reason", "skipped", "interrupted", "did-not-load", "worker-died",
        "pass-but-exit-1", "no-tests", "corrupt-report", "no-report"])
def test_a_run_that_proves_nothing_is_not_reported(tmp_path, report, exit_code):
    """Exit code 1 also means "timed out", "the app was not there" and "no browser". A slow
    red half and a normal green half were recorded as a confirmed fix of a bug that never
    reproduced."""
    outputs, log = _half(tmp_path, report, exit_code)
    assert outputs["ran"] == "false"
    assert "passed" not in outputs, "an unset value also keeps the confirmed-repro label off"
    assert "::warning::" in log


def test_the_workflow_config_writes_the_report_the_outcome_is_read_from():
    fetch = _step("red", "Fetch the hash-pinned")["run"]
    assert "results.json" in fetch and "'json'" in fetch
    assert "timeout: 120000" in fetch
    run_step = _step("red", "Run the pinned")["run"]
    assert 'rm -f "$SS_DIR/results.json"' in run_step


def test_a_template_that_counted_timeouts_as_failures_cannot_confirm():
    assert REFEREE_MIN_TEMPLATE_VERSION == 3
    assert _ref(VERDICT_CONFIRMED_FIXED, version=2) == VERDICT_UNVERIFIED_TEMPLATE


# --- the example's verifier speaks the same protocol -------------------------------------

_EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "tiny-transfer"


def test_the_example_verifier_reports_the_current_template_version():
    source = (_EXAMPLE / "verify.mjs").read_text(encoding="utf-8")
    assert f"const REFEREE_TEMPLATE_VERSION = {REPRO_TEMPLATE_VERSION}\n" in source


def test_the_example_verifier_reads_an_outcome_exactly_as_the_workflow_does():
    """The version number is a claim about how a run is judged, so the judging must match."""
    step = _step("red", "Record the outcome")["run"]
    judge = step[step.index("function answer("):step.index("const got = answer(")].strip()
    assert judge in (_EXAMPLE / "outcome.mjs").read_text(encoding="utf-8")
    assert 'import { answer } from "./outcome.mjs"' in (
        _EXAMPLE / "verify.mjs").read_text(encoding="utf-8")
