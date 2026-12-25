"""Deterministic StepStitch -> Playwright compiler.

Pure functions, no I/O, no network, no embedded credentials. Given a trace's
structural footsteps (see contracts/stepstitch.md), emit an executable Playwright
TypeScript reproduction script. Output is fully determined by the inputs so it is
trivially unit-testable.

The compiled test is a real regression test: a captured API failure becomes an
armed ``page.waitForResponse`` (matched on URL + method, so it resolves whether or
not the bug is present) plus a status assertion, and a captured client exception
becomes a ``pageerror`` assertion. The test therefore FAILS while the bug is
present and PASSES once it is fixed (red -> green).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from .replayability import SUPPORTED_STEP_TYPES, score_trace
from .repro_config import ReproConfig, endpoint_match_regex, readiness, synthetic_value
from .scrubber import as_page_path

__all__ = ["generate_playwright_test"]

# Protected fields (passwords) are filled from an environment-managed test value, never from
# a literal baked into the file. The name is deliberately free of credential-ish words: the
# quality oracle (test_repro_eval.py) scans compiled output for those, and it should stay
# able to do so without this reference tripping it.
_PROTECTED_ENV_FALLBACK = "STEPSTITCH_TEST_INPUT_VALUE"

# The compiler's own last-resort host. Reaching this means nobody configured a base URL, so
# readiness must report it as missing rather than as a deliberate choice.
DEFAULT_BASE_URL = "http://localhost:3000"


# Every reported string — route, selector, label, endpoint, method, exception name — is
# attacker-controlled: the browser ingest token is public by design. It may only ever land
# inside a string literal or a single-line comment, and must not be able to close either.
# JavaScript ends a line (and so a ``//`` comment) at LF, CR, U+2028 and U+2029 — stripping
# only "\n" left three ways out of every comment. Other C0/C1 controls are replaced too: they
# are never meaningful in a selector or a name, and an invisible byte in a script someone is
# about to run is its own kind of trap. (test_untrusted_content.py tokenizes the output.)
_LINE_BREAKS = re.compile(r"[\r\n\u2028\u2029]")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def _ts_str(value: str) -> str:
    """Escape a string for a single-quoted TS literal it cannot close."""
    out = value.replace("\\", "\\\\").replace("'", "\\'")
    out = (out.replace("\r", "\\r").replace("\n", "\\n")
           .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))
    return _CONTROL.sub(lambda m: f"\\x{ord(m.group(0)):02x}", out)


def _comment(text: str) -> str:
    """Sanitize text for a single-line TS comment it cannot leave."""
    return _CONTROL.sub(" ", _LINE_BREAKS.sub(" ", text))


def _ts_quoted(text: str) -> str:
    """Reported text placed inside a quoted literal: one line, then escaped."""
    return _ts_str(_comment(text))


def _coerce_status(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _predicate(pattern_var: Optional[str], method: str) -> str:
    """The ``waitForResponse`` predicate body: match the path template, then the method."""
    method_clause = (
        f"r.request().method() === '{_ts_str(method.upper())}'" if method else ""
    )
    path_clause = (
        f"{pattern_var}.test(new URL(r.url()).pathname)" if pattern_var else ""
    )
    clauses = [c for c in (path_clause, method_clause) if c]
    return " && ".join(clauses) if clauses else "true"


def _status_assertion(var: str, status: Optional[int], endpoint: str) -> str:
    ep = _ts_quoted(endpoint or "the endpoint")
    if status is not None and status >= 500:
        return f"  expect({var}.status(), 'no server error from {ep}').toBeLessThan(500);"
    if status is not None:
        return f"  expect({var}.status(), '{ep} must not return {status}').not.toBe({status});"
    return f"  expect({var}.status(), '{ep} must succeed').toBeLessThan(400);"


def _matcher_lines(index: int, endpoint: str, config: Optional[ReproConfig]) -> tuple:
    """Emit the hoisted endpoint matcher, returning ``(lines, pattern_var)``.

    The matcher is an anchored path regex derived from the endpoint template, so a busy
    page's sibling traffic under the same prefix cannot bind the wait.
    """
    source = endpoint_match_regex(endpoint, config)
    if not source:
        return [], None
    var = f"endpoint{index}"
    return ([f"  const {var} = new RegExp('{_ts_str(source)}');"], var)


def _arm_wait(var: str, pattern_var: Optional[str], method: str) -> List[str]:
    return [
        f"  const {var} = page.waitForResponse(",
        f"    (r) => {_predicate(pattern_var, method)},",
        "  );",
    ]


def generate_playwright_test(
    trace_id: str,
    footsteps: List[Dict[str, Any]],
    base_url: str = DEFAULT_BASE_URL,
    config: Optional[ReproConfig] = None,
    strict_oracle: bool = False,
) -> str:
    """Compile footsteps into Playwright TS.

    ``strict_oracle`` compiles the referee's HELD-OUT test: the same steps and assertions,
    plus a check that no response in the whole flow was a server error and no uncaught page
    error happened anywhere. It is frozen beside the visible test and never served to an
    agent, so a change that satisfies the visible assertions without fixing the flow (the
    exception renamed, the failure moved to another endpoint) still fails it. It collects
    numbers only, never URLs or messages.

    ``config`` is the project's reproduction settings (see ``repro_config``). It supplies the
    things a structural trace cannot know: the real base URL, concrete values for templated
    route segments, synthetic values to type into fields, and which auth fixture to use.
    Without it the compiler still emits a runnable test — it just says, in a header checklist,
    which parts are READY and which NEED-CONFIG.

    No credential is ever embedded. Where a value must be secret (a password field), the test
    reads an environment-managed test secret by NAME.
    """
    cfg = config or ReproConfig()
    base = (cfg.base_url or base_url).rstrip("/")
    replay = score_trace(footsteps, cfg)
    has_exception = any(
        str(s.get("type", "")).lower() == "exception" for s in footsteps
    )
    has_input = any(
        str(s.get("type", "")).lower() == "input" and s.get("target") for s in footsteps
    )

    lines: List[str] = [
        "import { test, expect"
        + (", type Locator" if has_input else "")
        + " } from '@playwright/test';",
        "",
        f"// StepStitch autogenerated reproduction (trace: {_comment(trace_id)})",
        f"// Replayability: {replay['score']:.2f} (grade {replay['grade']})",
    ]
    for w in replay["warnings"]:
        where = f" [step {w['step_index']}]" if "step_index" in w else ""
        lines.append(f"//   ⚠ {w['code']}{where}: {_comment(w['detail'])}")

    # Configuration checklist: what runs as-is, and what the operator still has to set.
    lines.append("//")
    lines.append("// Reproduction setup (change with PUT /admin/config/repro):")
    configured_base = base_url if base_url.rstrip("/") != DEFAULT_BASE_URL else None
    for item in readiness(cfg, footsteps, fallback_base_url=configured_base):
        mark = "READY      " if item["ready"] else "NEEDS-CONFIG"
        lines.append(f"//   {mark} {_comment(item['title'])} — {_comment(item['detail'])}")
    lines += [
        "//",
        "// NOTE: no credentials are embedded. A protected field reads its value from an",
        "// environment variable by name — set that variable in CI.",
    ]
    if has_input:
        # A trace records that a field was interacted with — never what it was, because the
        # SDK reads no markup and no values. So the control type is resolved at run time:
        # `.fill()` throws on a checkbox, which would fail the reproduction for a reason that
        # has nothing to do with the bug it is supposed to prove.
        lines += [
            "",
            "async function setField(locator: Locator, value: string): Promise<void> {",
            "  const kind = await locator.evaluate((node) =>",
            "    node.tagName === 'SELECT' ? 'select'"
            " : ((node as HTMLInputElement).type || 'text').toLowerCase(),",
            "  );",
            "  if (kind === 'checkbox' || kind === 'radio') return locator.check();",
            "  // Skip index 0: it is conventionally a 'Choose…' placeholder.",
            "  if (kind === 'select') return locator.selectOption({ index: 1 });",
            "  return locator.fill(value);",
            "}",
        ]
    lines += [
        "",
        "test('StepStitch reproduction', async ({ page }) => {",
    ]
    if cfg.auth is not None and cfg.auth.fixture:
        env_note = (
            f" (reads env: {', '.join(cfg.auth.env_vars)})" if cfg.auth.env_vars else ""
        )
        lines.append(
            f"  // auth: apply the project fixture '{_comment(cfg.auth.fixture)}'"
            f"{_comment(env_note)}."
        )
    else:
        lines.append("  // TODO: authenticate as a synthetic test user if the flow requires it.")
    lines.append("")
    if has_exception:
        lines += [
            "  // Capture uncaught client exceptions so we can assert they no longer occur.",
            "  // Both name and message: the SDK records the exception TYPE (e.g. TypeError),",
            "  // and a type name appears in `e.name`, never in `e.message` — matching on the",
            "  // message alone made every exception assertion vacuously true.",
            "  const pageErrors: string[] = [];",
            "  page.on('pageerror', (e) => pageErrors.push(`${e.name}: ${e.message}`));",
            "",
        ]

    if strict_oracle:
        lines += [
            "  // HELD-OUT ORACLE: the flow as a whole, not only the reported failure.",
            "  const heldOutServerErrors: number[] = [];",
            "  let heldOutPageErrors = 0;",
            "  page.on('response', (r) => { if (r.status() >= 500) "
            "heldOutServerErrors.push(r.status()); });",
            "  page.on('pageerror', () => { heldOutPageErrors += 1; });",
            "",
        ]

    asserted = False
    resp_n = 0

    def resolve_route(route: str) -> str:
        """Substitute ``:param`` segments from project config; leave the rest templated.

        Always a path: a stored route is reporter-supplied and may predate the scrubber
        that forces the slash, and without it the route would extend the host.
        """
        route = as_page_path(route)
        if ":" not in route:
            return route
        out: List[str] = []
        for segment in route.split("/"):
            if segment.startswith(":"):
                out.append(cfg.route_params.get(segment[1:], segment))
            else:
                out.append(segment)
        return "/".join(out)

    def emit_action(step_type: str, route: str, target: Optional[str], label: str) -> None:
        if step_type == "navigation":
            resolved = resolve_route(route)
            if ":" in resolved:
                unset = [s[1:] for s in resolved.split("/") if s.startswith(":")]
                names = _comment(", ".join(repr(u) for u in unset))
                lines.append(
                    f"  // NEEDS-CONFIG: no value for {names} "
                    f"in '{_comment(route)}' — set route_params."
                )
            lines.append(f"  await page.goto('{_ts_str(base + resolved)}');")
        elif step_type == "click" and target:
            if label and label != "[masked]":
                lines.append(f"  // label: {_comment(label)}")
            lines.append(f"  await page.locator('{_ts_str(target)}').click();")
        elif step_type == "input" and target:
            # The captured value was never recorded. Fill a synthetic one inferred from the
            # selector (or configured), and for secret fields read an env var by name.
            value, kind = synthetic_value(str(target), cfg)
            if value is None:
                lines.append(
                    f"  // NEEDS-CONFIG: no test value for '{_comment(str(target))}' "
                    f"({kind}) — reading {_PROTECTED_ENV_FALLBACK} from the environment."
                )
                lines.append(
                    f"  await setField(page.locator('{_ts_str(str(target))}'), "
                    f"process.env.{_PROTECTED_ENV_FALLBACK} ?? '');"
                )
            else:
                lines.append(
                    f"  // value never captured by StepStitch; synthetic {kind} value:"
                )
                lines.append(
                    f"  await setField(page.locator('{_ts_str(str(target))}'), "
                    f"'{_ts_str(value)}');"
                )

    i = 0
    n = len(footsteps)
    while i < n:
        step = footsteps[i]
        step_type = str(step.get("type", "")).lower()
        route = str(step.get("route", "/"))
        target = step.get("target")
        label = str(step.get("label", ""))
        metadata = step.get("metadata") or {}

        nxt = footsteps[i + 1] if i + 1 < n else None
        nxt_is_api = nxt is not None and str(nxt.get("type", "")).lower() == "api_error"

        lines.append(f"  // [{_comment(step_type.upper())}] {_comment(route)}")

        # An interaction immediately followed by an API error: arm the response
        # wait BEFORE the action, then assert on the response after it.
        if step_type in ("navigation", "click", "input") and nxt_is_api and nxt is not None:
            api_meta = nxt.get("metadata") or {}
            endpoint = str(api_meta.get("endpoint", ""))
            status = _coerce_status(api_meta.get("status"))
            method = str(api_meta.get("method", ""))
            var = f"response{resp_n}"
            matcher, pattern_var = _matcher_lines(resp_n, endpoint, cfg)
            lines += matcher
            lines += _arm_wait(var, pattern_var, method)
            emit_action(step_type, route, target, label)
            lines.append(
                f"  // expected API failure: {_comment(endpoint)} "
                f"(HTTP {_comment(str(api_meta.get('status', '?')))})"
            )
            lines.append(f"  const res{resp_n} = await {var};")
            lines.append(_status_assertion(f"res{resp_n}", status, endpoint))
            asserted = True
            resp_n += 1
            lines.append("")
            i += 2
            continue

        if step_type in ("navigation", "click", "input"):
            emit_action(step_type, route, target, label)

        elif step_type == "api_error":
            # Standalone API error (no immediately preceding interaction): bind a
            # short post-hoc wait so we still assert rather than just comment.
            endpoint = str(metadata.get("endpoint", ""))
            status = _coerce_status(metadata.get("status"))
            method = str(metadata.get("method", ""))
            matcher, pattern_var = _matcher_lines(resp_n, endpoint, cfg)
            lines += matcher
            lines.append(
                f"  // expected API failure: {_comment(endpoint)} "
                f"(HTTP {_comment(str(metadata.get('status', '?')))})"
            )
            lines.append(
                f"  const res{resp_n} = await page.waitForResponse("
            )
            lines.append(
                f"    (r) => {_predicate(pattern_var, method)},"
            )
            lines.append("  );")
            lines.append(_status_assertion(f"res{resp_n}", status, endpoint))
            asserted = True
            resp_n += 1

        elif step_type == "exception":
            name = str(metadata.get("error_type") or metadata.get("name") or "Error")
            lines.append(
                f"  expect(pageErrors.some((m) => m.includes('{_ts_quoted(name)}')), "
                f"'the reported {_ts_quoted(name)} must not reproduce').toBe(false);"
            )
            asserted = True

        elif step_type not in SUPPORTED_STEP_TYPES:
            # Say so IN the artifact. This branch used to not exist: an unknown type left
            # only its header comment, the script read as complete, and when the dropped
            # step was the navigation it hung on about:blank to timeout — while the header
            # above stamped grade A. Marking beats refusing for legacy rows (the rest of
            # the trace still replays), and the scorer's unknown_step_type warning lands
            # in the same header, so the two statements can never disagree.
            lines.append(
                f"  // UNSUPPORTED-STEP: type '{_comment(step_type)}' is not executable "
                "by this compiler — NOT replayed. A green run of this script says "
                "nothing about this step."
            )

        lines.append("")
        i += 1

    if not asserted:
        lines.append(
            "  // Navigation-only trace: no terminal failure was captured to assert on."
        )
        lines.append(
            "  // See the replayability warnings above; add a fixture/assertion to make this a"
        )
        lines.append("  // true regression test.")

    if strict_oracle:
        lines += [
            "",
            "  // HELD-OUT ORACLE: let in-flight responses land, then judge the whole flow.",
            "  await page.waitForLoadState('networkidle', { timeout: 5000 }).catch(() => {});",
            "  expect(heldOutServerErrors, 'no server error anywhere in the flow').toEqual([]);",
            "  expect(heldOutPageErrors, 'no uncaught page error anywhere in the flow').toBe(0);",
        ]
    lines.append("});")
    return "\n".join(lines) + "\n"
