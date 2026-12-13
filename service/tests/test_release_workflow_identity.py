"""Guard the release workflow's identity invariant: what publishes is what was tagged.

Found during the 0.12.0 readiness audit. `release.yml`'s publish jobs checked out the
workflow's own ref — which on a `workflow_dispatch` from main is main's CURRENT HEAD, not
the tag. `inputs.version` only named the asset upload and the registry poll. Concretely:
cut v0.12.0 at commit X, land anything on main, dispatch with version=0.12.0 — and npm,
PyPI and GHCR all receive commit Y's code labeled 0.12.0 while the tag points at X.
Environment approval cannot catch this: the run LOOKS like the release being approved.

The invariant these tests pin: an `identity` job resolves the requested version to the
tag's peeled commit and asserts every version manifest at that commit agrees; every
publish job then checks out exactly that commit and re-asserts it. The workflow
DEFINITION still runs from main on dispatch — that is deliberate and documented in the
workflow — but the SOURCE being built is structurally the tag's.

Same coverage approach as test_verify_deploy_workflow.py: PyYAML parse + content pins,
because no actionlint/shellcheck exists in this repository.
"""
from __future__ import annotations

from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
RELEASE = REPO / ".github" / "workflows" / "release.yml"

PUBLISH_JOBS = ("npm", "pypi", "docker")


def _doc() -> dict:
    return yaml.safe_load(RELEASE.read_text(encoding="utf-8"))


def _job(name: str) -> dict:
    return _doc()["jobs"][name]


def _checkout_steps(job: dict) -> list[dict]:
    return [s for s in job.get("steps", [])
            if "actions/checkout" in str(s.get("uses", ""))]


def test_an_identity_job_resolves_the_requested_version_to_the_tags_commit():
    identity = _doc()["jobs"].get("identity")
    assert identity is not None, (
        "release.yml has no identity job: nothing resolves the requested version to the "
        "tag's commit, so a dispatch from main publishes main's HEAD as that version"
    )
    scripts = " ".join(s.get("run", "") for s in identity.get("steps", []))
    # The peel (^{commit}) is the point: the tag's target, not whatever HEAD is.
    assert "^{commit}" in scripts, "identity must peel the tag to its commit"
    outputs = identity.get("outputs", {})
    assert "sha" in outputs and "version" in outputs, (
        "identity must output the resolved sha and version for the publish jobs to pin to"
    )


def test_identity_asserts_every_version_manifest_at_the_tagged_commit():
    scripts = " ".join(s.get("run", "")
                       for s in _job("identity").get("steps", []))
    for manifest in ("package.json",
                     "packages/cli-shim/package.json",
                     "service/pyproject.toml"):
        assert manifest in scripts, (
            f"identity does not check {manifest}: that manifest could disagree with the "
            "requested version and still publish under it"
        )


def test_every_publish_job_checks_out_the_identity_sha_not_the_workflow_ref():
    for name in PUBLISH_JOBS:
        job = _job(name)
        needs = job.get("needs", [])
        needs = [needs] if isinstance(needs, str) else list(needs)
        assert "identity" in needs, f"{name} does not depend on the identity job"
        checkouts = _checkout_steps(job)
        assert checkouts, f"{name} has no checkout step"
        for step in checkouts:
            ref = str(step.get("with", {}).get("ref", ""))
            assert "needs.identity.outputs.sha" in ref, (
                f"{name}'s checkout has ref {ref!r}: without the identity sha it builds "
                "the workflow's own ref — main's HEAD on a dispatch — as the release"
            )


def test_every_publish_job_reasserts_the_checkout_after_the_fact():
    """Belt to the checkout's suspenders: `git rev-parse HEAD` must equal the pinned sha.

    checkout@ref is an input, and inputs can be refactored away silently; an in-job
    assertion fails loudly at run time if the pin is ever lost.
    """
    for name in PUBLISH_JOBS:
        scripts = " ".join(s.get("run", "") for s in _job(name).get("steps", []))
        assert "rev-parse HEAD" in scripts and "needs.identity.outputs.sha" in scripts, (
            f"{name} never re-asserts that HEAD is the identity sha"
        )


def test_no_publish_job_derives_its_version_from_the_workflow_ref():
    """`inputs.version || github.ref_name` inside a publish job is the pre-hardening
    pattern: a free-floating version string with no tie to the source being built. All
    version identity must flow from the identity job's outputs."""
    for name in PUBLISH_JOBS:
        scripts = " ".join(s.get("run", "") for s in _job(name).get("steps", []))
        assert "github.ref_name" not in scripts, (
            f"{name} still derives a version from the workflow ref instead of identity"
        )


def test_the_stranger_install_polls_the_identity_version():
    scripts = " ".join(s.get("run", "")
                       for s in _job("installable").get("steps", []))
    assert "needs.identity.outputs.version" in scripts, (
        "installable polls a version derived from the workflow ref; it must verify the "
        "version the identity job resolved"
    )


# --- the CI evidence must describe the commit being published -----------------------------
#
# Second finding, same audit. The identity job pinned every PUBLISH job to the tag's
# commit, but `verify` still ran the reusable ci.yml against the workflow's own ref — on a
# dispatch from main, main's CURRENT HEAD. Cut v0.12.0 at X, land Y on main, dispatch:
# identity and the publish jobs correctly use X while every green CI check describes Y.
# The release ships evidence about code it did not publish. The invariant is end to end:
# requested version -> peeled tag commit -> manifests -> release CI source -> artifacts.

CI = REPO / ".github" / "workflows" / "ci.yml"
PINNED_REF = "${{ inputs.source_sha || github.sha }}"


def _ci() -> dict:
    return yaml.safe_load(CI.read_text(encoding="utf-8"))


def test_verify_depends_on_identity_and_tests_the_identity_sha():
    verify = _doc()["jobs"]["verify"]
    needs = verify.get("needs", [])
    needs = [needs] if isinstance(needs, str) else list(needs)
    assert "identity" in needs, (
        "verify does not depend on identity: the CI gate can run against a different "
        "commit than the one being published"
    )
    source = str(verify.get("with", {}).get("source_sha", ""))
    assert source == "${{ needs.identity.outputs.sha }}", (
        f"verify passes source_sha {source!r}: unless it is exactly the identity sha, the "
        "release's CI evidence describes the workflow's own ref — main's HEAD on a "
        "dispatch — not the tagged commit being published"
    )


def test_ci_declares_the_source_sha_input_for_release_calls():
    on = _ci().get("on") or _ci().get(True)  # PyYAML 1.1 parses bare `on:` as boolean True
    call = (on or {}).get("workflow_call") or {}
    inputs = (call or {}).get("inputs") or {}
    spec = inputs.get("source_sha")
    assert spec is not None, (
        "ci.yml declares no source_sha workflow_call input, so release.yml cannot point "
        "the CI gate at the tagged commit"
    )
    assert spec.get("type") == "string" and not spec.get("required", False), (
        "source_sha must be an optional string: push/PR runs supply nothing and must "
        "fall back to the triggering commit"
    )


def test_every_ci_job_checks_out_the_pinned_source():
    """Enumerated, not sampled — the coverage cannot silently shrink.

    Iterating every job and every checkout means a future job or checkout added without
    the pin fails here by construction; requiring at least one checkout per job means a
    job cannot drift out of coverage by dropping checkout entirely while still claiming
    to gate the release.
    """
    jobs = _ci()["jobs"]
    # ci.yml is the release gate via workflow_call; gutting it to a stub would let the
    # invariant "pass" vacuously. 10 = its job count when this guard landed.
    assert len(jobs) >= 10, f"ci.yml has only {len(jobs)} jobs — the release gate shrank"
    for name, job in jobs.items():
        checkouts = [s for s in job.get("steps", [])
                     if "actions/checkout" in str(s.get("uses", ""))]
        assert checkouts, (
            f"ci.yml job {name!r} has no checkout step: it cannot be testing the "
            "release source at all"
        )
        for step in checkouts:
            ref = str(step.get("with", {}).get("ref", ""))
            assert ref == PINNED_REF, (
                f"ci.yml job {name!r} checkout ref is {ref!r}, not {PINNED_REF!r}: on a "
                "release run it would test the workflow's ref instead of the tagged commit"
            )


def test_no_verification_path_derives_its_source_from_a_free_floating_ref():
    """`github.ref_name`/`github.head_ref` in ci.yml run scripts, or a verify-level
    source that is not the identity output, would reintroduce the X-published-Y-tested
    split under a different name."""
    for name, job in _ci()["jobs"].items():
        scripts = " ".join(s.get("run", "") for s in job.get("steps", []) or [])
        for floating in ("github.ref_name", "github.head_ref"):
            assert floating not in scripts, (
                f"ci.yml job {name!r} reads {floating}: a release-gate job must know its "
                "source only through the pinned checkout"
            )


# --- cutting a tag must reach the registries without a second human errand ----------------
#
# Third finding, same family. The identity invariant above makes a release publish the
# right commit; it says nothing about whether a release publishes AT ALL. Cutting and
# publishing were two separate dispatches, and v0.13.0 and v0.14.0 show what happens to
# the second one: both tagged, both green, neither on npm or PyPI. release-cut.yml now
# DISPATCHES release.yml for the version it just validated and tagged, and the registries
# are reached with trusted publishing (OIDC) rather than a stored token whose absence used
# to make the publish steps skip — silently, successfully, publishing nothing.
#
# Dispatched, never called: npm's trusted publishing checks the CALLING workflow's
# filename and PyPI cannot trust a reusable workflow at all, so release.yml has to be its
# own run for its one publisher entry per package to hold (13 December 2026).
#
# The human decision is unchanged and deliberately so: the publish jobs still park on the
# protected `release` environment. What was removed is the errand, not the approval.

RELEASE_CUT = REPO / ".github" / "workflows" / "release-cut.yml"


def _cut_doc() -> dict:
    return yaml.safe_load(RELEASE_CUT.read_text(encoding="utf-8"))


def _on(doc: dict) -> dict:
    # PyYAML 1.1 parses a bare `on:` key as the boolean True.
    return doc.get("on") or doc.get(True) or {}


def test_release_is_never_a_reusable_workflow_and_takes_a_dispatched_version():
    on = _on(_doc())
    assert "workflow_call" not in on, (
        "release.yml can be called as a reusable workflow: reached that way, npm checks the "
        "CALLER's filename and PyPI does not support it, so a publisher entry naming "
        "release.yml would fail the first publish"
    )
    spec = ((on.get("workflow_dispatch") or {}).get("inputs") or {}).get("version")
    assert spec is not None and spec.get("type") == "string", (
        "release.yml takes no `version` dispatch input, so release-cut.yml cannot start a "
        "release for the tag it just cut"
    )


def test_identity_resolves_the_dispatched_version_and_still_peels_it():
    scripts = " ".join(s.get("run", "") for s in _job("identity").get("steps", []))
    assert "inputs.version" in scripts and "inputs.tag" not in scripts, (
        "identity must resolve a dispatch's version input (and a tag push's ref), and "
        "nothing that only a reusable call could pass"
    )
    # Re-stated here on purpose: the version arrives as an untrusted STRING, and the peel
    # is what turns it back into a commit.
    assert "^{commit}" in scripts


def test_cutting_a_tag_dispatches_the_release_for_that_tag():
    jobs = _cut_doc()["jobs"]
    called = [n for n, j in jobs.items() if "release.yml" in str(j.get("uses", ""))]
    assert not called, (
        f"release-cut.yml calls release.yml as a reusable workflow ({called}): it must "
        "dispatch it, so the registries see release.yml as the workflow that runs"
    )
    steps = jobs["cut"]["steps"]
    names = [s.get("name", "") for s in steps]
    at = next((n for n, s in enumerate(steps) if "gh workflow run release.yml" in s.get("run", "")), None)
    assert at is not None, (
        "release-cut.yml never starts release.yml: cutting a tag leaves the "
        "release-published gate open until somebody runs it by hand, which is exactly how "
        "v0.13.0 and v0.14.0 were never published"
    )
    run = steps[at]["run"]
    assert '-f version="${VERSION}"' in run and "--ref main" in run, (
        "the release must be dispatched on main for the VALIDATED version (the env the "
        "verify step sets), not the raw dispatch input main was never checked against"
    )
    tag = next(n for n, name in enumerate(names) if name.startswith("Create tag"))
    assert at == tag + 1, (
        "the release must start right after the tag exists: before it, release.yml cannot "
        "resolve the tag; after later steps, a failure there would keep it from starting"
    )


def test_the_cut_may_dispatch_and_the_release_mints_the_oidc_identity():
    """A dispatch from GITHUB_TOKEN needs `actions: write` on the cut; trusted publishing
    needs `id-token: write` on the release, which as its own run grants it itself."""
    assert _cut_doc()["permissions"].get("actions") == "write", (
        "release-cut.yml cannot dispatch release.yml without actions: write"
    )
    perms = _doc()["permissions"]
    for scope, why in (
        ("id-token", "the OIDC identity that npm and PyPI trusted publishing IS"),
        ("contents", "uploading the SBOM and SRI release assets"),
        ("packages", "pushing the images to GHCR"),
    ):
        assert perms.get(scope) == "write", f"release.yml does not grant {scope}: write, needed for {why}"


def test_publishing_reads_no_stored_registry_token():
    """Trusted publishing, or nothing. A `secrets.*` reference in a publish job means a
    long-lived credential is back — and the token-gated `if:` that came with it is how a
    half-configured release reported success while publishing nothing."""
    doc = _doc()
    assert doc["permissions"].get("id-token") == "write", (
        "release.yml must request id-token: write or no OIDC token can be minted"
    )
    for name in ("npm", "pypi"):
        rendered = yaml.safe_dump(_job(name))
        for token in ("NPM_TOKEN", "PYPI_API_TOKEN"):
            assert token not in rendered, (
                f"{name} still references {token}: publication must use trusted "
                "publishing (OIDC), with no stored token to leak, rotate or forget"
            )
