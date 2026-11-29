"""A refused run tells the caller why, and nothing else.

The host answers a refused run with ``{"status": "refused", "detail": ...}``. That detail is
read by operators and by agents, so it must be the authored refusal, never exception
internals, and never a filesystem path (a home folder names the user who ran it).
"""
from stepstitch_service.diagnostics import EnvelopeMismatch
from stepstitch_service.runner import RunnerError, refusal_detail


def test_the_authored_refusal_is_what_the_caller_reads():
    msg = ("no application address is configured, so there is nowhere safe to run this "
           "reproduction. Set STEPSTITCH_APP_BASE_URL (or a per-project base_url).")
    assert refusal_detail(RunnerError(msg)) == msg
    assert RunnerError(msg).detail == msg
    assert EnvelopeMismatch("envelope differs").detail == "envelope differs"


def test_a_filesystem_path_in_a_refusal_is_redacted():
    for path in ("C:\\Users\\alice\\proj\\repro.spec.ts", "/home/alice/proj/repro.spec.ts"):
        detail = refusal_detail(RunnerError(f"could not read {path} for this run"))
        assert "alice" not in detail, detail
        assert detail.startswith("could not read ") and detail.endswith(" for this run")
    detail = refusal_detail(EnvelopeMismatch("frozen in /Users/bob/stepstitch/runs"))
    assert "bob" not in detail


def test_an_exception_without_an_authored_refusal_says_only_that_it_was_refused():
    assert refusal_detail(ValueError("Traceback ... /home/alice/secret")) == "the run was refused"


def test_urls_and_hashes_in_a_refusal_survive():
    msg = ("reproduction targets https://evil.example, which is not an allowed address "
           "(https://staging.example). script hash 1a2b3c4d5e6f…")
    assert refusal_detail(RunnerError(msg)) == msg
