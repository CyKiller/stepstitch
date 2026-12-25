"""A reported route can choose a page of the application, never another host.

Anyone can post a report, and the compiled test runs on a developer's machine or in CI. The
route is appended to the configured address, so one that did not start with ``/`` could
extend the host: ``:@evil.example/x`` after ``http://localhost:3000`` is a page on
evil.example. Three layers, each sufficient: ingest stores a path, the compiler emits a path
whatever is stored, and the runner refuses a script that leaves the application.
"""
import re
from urllib.parse import urlsplit

import pytest

from stepstitch_service import generate_playwright_test
from stepstitch_service.repro_config import ReproConfig
from stepstitch_service.runner import (
    BrowserIdentity,
    RunnerError,
    check_script_stays_on_app,
    run_reproduction,
)
from stepstitch_service.scrubber import scrub_trace_payload

HOSTILE = [
    ":@evil.example/x", "@evil.example/x", ".evil.example/x", "evil.example/x",
    ":80@evil.example/x", "-evil.example", "\\@evil.example/x", "0/x", "?@evil.example",
]


def _gotos(code):
    return [m.replace("\\\\", "\\") for m in re.findall(r"page\.goto\('((?:[^'\\]|\\.)*)'\)", code)]


@pytest.mark.parametrize("base", ["http://localhost:3000", "https://staging.example.com"])
@pytest.mark.parametrize("route", HOSTILE)
def test_a_compiled_reproduction_opens_only_the_configured_app(base, route):
    code = generate_playwright_test("t-1", [{"type": "navigation", "route": route}], base)
    [target] = _gotos(code)
    assert target.startswith(base + "/")
    assert urlsplit(target).netloc == urlsplit(base).netloc


def test_an_ordinary_route_is_compiled_exactly_as_before():
    code = generate_playwright_test(
        "t-1", [{"type": "navigation", "route": "/accounts/:id/pay"}], "https://a.example",
        config=ReproConfig.from_dict({"route_params": {"id": "42"}}))
    assert _gotos(code) == ["https://a.example/accounts/42/pay"]


@pytest.mark.parametrize("route", HOSTILE)
def test_ingest_stores_every_page_route_as_a_path(route):
    clean, _ = scrub_trace_payload({"footsteps": [
        {"timestamp": "2026-07-30T12:00:00Z", "type": "navigation", "route": route,
         "label": "[masked]"}]})
    assert clean["footsteps"][0]["route"].startswith("/")


APP = "http://127.0.0.1:3000"


@pytest.mark.parametrize("target", [
    "http://localhost:3000:@evil.example/x", "http://127.0.0.1:3000.evil.example/",
    "http://127.0.0.1:9999/", "https://127.0.0.1:3000/", "//evil.example/x",
    "http://evil.example\\\\@127.0.0.1:3000/", "http://127.0.0.1:3000@evil.example/",
    "file:///etc/passwd", "javascript:alert(1)",
])
def test_the_runner_refuses_a_script_that_opens_another_address(target):
    script = f"test('x', async ({{ page }}) => {{\n  await page.goto('{target}');\n}});\n"
    with pytest.raises(RunnerError, match="opens"):
        check_script_stays_on_app(script, APP)


@pytest.mark.parametrize("target", [
    "http://127.0.0.1:3000", "http://127.0.0.1:3000/a/b?c=d", "http://localhost:3000/a", "/a",
])
def test_the_runner_accepts_a_script_that_stays_on_the_app(target):
    check_script_stays_on_app(f"  await page.goto('{target}');", APP)


def test_a_default_port_is_the_same_address_written_out():
    check_script_stays_on_app("  await page.goto('https://a.example:443/x');", "https://a.example")


def test_a_run_is_refused_before_anything_executes(tmp_path):
    def execute(*args, **kwargs):
        raise AssertionError("the script ran")

    with pytest.raises(RunnerError, match="evil.example"):
        run_reproduction(
            session_id="t-1", script="  await page.goto('http://127.0.0.1:3000:@evil.example/x');",
            base_url=APP, project_dir=tmp_path, runner=execute,
            browser_probe=lambda headless=True: BrowserIdentity(build="t", present=True))
    assert not (tmp_path / ".stepstitch").exists()
