"""The console's JS must speak the host's actual wire contract.

The scrub editor shipped broken for two releases: the page POSTed (via jsonPost) to a
route registered as PUT, sent ``{patterns, forbidden_keys}`` where ``ScrubConfig``
expects ``{extra_redactions, extra_forbidden_keys}``, and previewed with
``{text, overrides}`` where ``ScrubPreview`` expects ``{text, extra_redactions}``.
Every unit test passed because none of them read the embedded JS, and the browser
suite ran against the demo console's read-only stub. These tests are the cheap layer
that would have caught it: they assert the JS source uses the right method and field
tokens for each admin endpoint. The real proof is the governance-editor browser spec
(tests/e2e/governance-editor.spec.ts) driving a live host.
"""
from __future__ import annotations

import re

from stepstitch_service.host.dashboard import DASHBOARD_HTML
from stepstitch_service.host.demo import render_dashboard
from stepstitch_service.host.host import ScrubConfig, ScrubPreview


def _js_call_sites(endpoint: str) -> list[str]:
    """Every adminApi/api call touching the endpoint, with its wrapped body text."""
    pattern = re.compile(
        r"(?:adminApi|api)\(\s*\"" + re.escape(endpoint) + r"\"[^;]*;", re.S
    )
    sites = pattern.findall(DASHBOARD_HTML)
    assert sites, f"the console never calls {endpoint} — did the page lose the feature?"
    return sites


def test_scrub_save_is_a_put_of_the_scrubconfig_fields():
    sites = _js_call_sites("/config/scrub")
    writes = [s for s in sites if "jsonPut(" in s or "jsonPost(" in s]
    assert writes, "the console never saves the scrub config"
    for site in writes:
        assert "jsonPut(" in site, (
            "the scrub-config save must be a PUT (the route is @app.put); "
            f"found: {site!r}"
        )
    # The pending document the page builds must carry exactly the model's fields.
    model_fields = set(ScrubConfig.model_fields)
    for field_name in model_fields:
        assert f"{field_name}:" in DASHBOARD_HTML or f'"{field_name}"' in DASHBOARD_HTML, (
            f"the console never mentions ScrubConfig field {field_name!r}"
        )
    # And the old invented shape must be gone.
    assert "overrides.patterns" not in DASHBOARD_HTML
    assert "pending.patterns" not in DASHBOARD_HTML
    assert "forbidden_keys: keys.slice()" not in DASHBOARD_HTML


def test_scrub_preview_sends_the_scrubpreview_fields():
    sites = _js_call_sites("/scrub/preview")
    assert any("jsonPost(" in s for s in sites)
    for site in sites:
        for field_name in ScrubPreview.model_fields:
            assert field_name in site, (
                f"preview call is missing ScrubPreview field {field_name!r}: {site!r}"
            )
        assert "overrides:" not in site, "preview must not send the old invented shape"


def test_redaction_pairs_are_pairs_not_objects():
    # ScrubConfig.extra_redactions is a list of [label, regex] PAIRS; the old page
    # pushed {label, regex} objects, which the host's pair validation rejected.
    assert "push([label.value.trim(), regex.value.trim()])" in DASHBOARD_HTML
    assert "{ label: label.value.trim(), regex: regex.value.trim() }" not in DASHBOARD_HTML


def test_strict_allowlist_editors_exist_and_are_flag_gated():
    # The strict editors render only when the host says the profile enforces the
    # strict schema — from the response flag, never inferred from the profile name.
    assert "cfg.strict_schema" in DASHBOARD_HTML
    assert "approved_testids" in DASHBOARD_HTML
    assert "route_templates" in DASHBOARD_HTML


# --- 0.15.0: the guide, the referee baseline, the simpler failure page, the first screen ---

def _guide_section() -> str:
    """The console code added for the guide, between its two delimiter comments."""
    start = DASHBOARD_HTML.index("// ---- guide, next action and lifecycle (0.15.0)")
    end = DASHBOARD_HTML.index("// ---- end of the guide section")
    return DASHBOARD_HTML[start:end]


def test_failure_page_offers_run_five_times():
    # The referee baseline is a button on the failure page, calling the existing /freeze.
    assert '"/freeze"' in DASHBOARD_HTML
    assert "Run the test 5 times" in DASHBOARD_HTML
    # The guard: a unanimous red of at least 5 hides it, and re-baselining is a separate,
    # labelled control behind the Technical switch.
    assert "function unanimousRed(" in DASHBOARD_HTML
    assert "r.red_runs === r.red_failures && r.red_runs >= MIN_RED_RUNS" in DASHBOARD_HTML
    # A row frozen before a dead app stopped counting as red may say 5 of 5; only a frozen
    # "reproduced" verdict is a red baseline.
    guard = DASHBOARD_HTML[DASHBOARD_HTML.index("function unanimousRed("):
                           DASHBOARD_HTML.index("function verifiedFix(")]
    assert 'r.red_verdict === "reproduced"' in guard
    # The re-baseline control sits inside the Technical-only block and only once a unanimous
    # red exists, so a plain-view click after the fix cannot overwrite the red evidence.
    top = DASHBOARD_HTML[DASHBOARD_HTML.index("function failureTop("):
                         DASHBOARD_HTML.index("function whyDisclosure(")]
    tech_block = top[top.index("if (tech) {"):]
    assert "Run the baseline again" in tech_block
    gate = tech_block.index("unanimousRed(frozen)")
    assert gate < tech_block.index("Run the baseline again")
    assert "Run the baseline again" not in top[:top.index("if (tech) {")]
    # And the plain primary is only "Run the test 5 times" while there is no unanimous red.
    nxt = DASHBOARD_HTML[DASHBOARD_HTML.index("function nextAction("):
                         DASHBOARD_HTML.index("function actionButton(")]
    assert nxt.index("if (!unanimousRed(frozen)) {") < nxt.index('label: "Run the test 5 times"')


def test_guide_copy_present():
    section = _guide_section()
    for title in ("A customer hit this bug", "Run the test StepStitch wrote",
                  "Apply the fix and verify it", "Check the signed proof"):
        assert title in section, f"guide step title missing: {title}"
    # The lifecycle strip reads its labels from the one vocabulary map.
    lifecycle = section[section.index("var LIFECYCLE = ["):
                        section.index("function lifecycleStrip(")]
    for label in ('"Reported"', "VOCAB.draft", "VOCAB.reproduced", "VOCAB.confirmed_fixed"):
        assert label in lifecycle, f"lifecycle label missing: {label}"
    for key, words in (("draft", "Test written"), ("reproduced", "Fails as reported"),
                       ("confirmed_fixed", "Fix verified")):
        assert f'{key}: "{words}"' in DASHBOARD_HTML, f"VOCAB.{key} must read {words!r}"
    for fn in ("function renderGuide(", "function nextAction(", "function lifecycleStrip(",
               "function firstScreen("):
        assert fn in DASHBOARD_HTML
    # Steps 2 to 4 drive the real endpoints.
    for path in ('"/demo/runner"', '"/demo/runner/install"', '"/demo/apply-fix"',
                 '"/verify-fix"', '"/fixproof/download"', '"/guide"'):
        assert path in section, f"the guide never calls {path}"
    assert "fixed_commit: fix.sha" in section
    assert "npx stepstitch proof verify fixproof.json --policy" in section
    assert 'setPref("guide_proof_" + ' in section


def test_recorded_example_label_in_demo_mode():
    demo = render_dashboard("n0nce", demo=True)
    real = render_dashboard("n0nce", demo=False)
    # The two renders differ only in the DEMO flag...
    assert demo.replace("var DEMO = true", "var DEMO = false") == real
    assert "var DEMO = true" in demo and "var DEMO = false" in real
    # ...and that flag is what switches the guide to the recorded example: the recorded
    # guide is loaded only on the DEMO branch, and only it shows the label.
    assert "if (DEMO) { guide = await recordedGuide(); return guide; }" in demo
    assert demo.count("await recordedGuide()") == 1
    label = "Recorded example. Run it yourself with npx stepstitch start --demo"
    assert label in demo
    guide = demo[demo.index("function renderGuide("):demo.index("function attachGuide(")]
    assert "if (state.recorded) {" in guide and "RECORDED_LABEL" in guide
    # A real host never reaches it: its guide comes from /admin/guide, which has no
    # "recorded" field.
    assert "recorded: true" in demo[demo.index("async function recordedGuide("):]


def test_guide_primary_is_the_first_focus_stop_after_the_title():
    # Every page with a title docks the guide right after it (a .guide-slot), and pages
    # without one dock it first. Only the token gate, which has no guide, is exempt.
    html = DASHBOARD_HTML
    titles = [m.start() for m in re.finditer(r'el\("h1"', html)]
    gate = html.index('el("h1", { text: "Connect to your host" })')
    frame = html.index("function rolePage(")
    frame_end = html.index("// ---- end of role page helpers")
    for at in titles:
        if at == gate:
            continue
        if frame <= at < frame_end:
            # Support, Security and Leadership have no guide slot: the guide's steps are for
            # the engineer's loop, and they would sit over the answer on a phone.
            assert "guide-slot" not in html[at:at + 400]
            continue
        window = html[at:at + 400]
        assert "guide-slot" in window, f"no guide slot after the title at {html[at:at + 80]!r}"
    for fn in ("async function renderBoard(", "async function renderAgents(",
               "async function renderGovernance("):
        body = html[html.index(fn):html.index(fn) + 1100]
        assert 'class: "guide-slot"' in body, f"{fn} has no guide slot"
    # In the finished state, "Set up my app" (the guide's primary) comes before the
    # command's Copy button in DOM order; CSS order draws the command above it.
    finish = html[html.index("function finishBlock("):html.index("function renderGuide(")]
    assert finish.index('text: "Set up my app"') < finish.index("copyBtn(")
    assert ".gd-finish .fo-5 { order:5; }" in html
    # The step card puts its button before any note, and the header (Hide) comes after
    # the step list in DOM order.
    guide = html[html.index("function renderGuide("):html.index("function attachGuide(")]
    assert guide.index('class: "gd-steps"') < guide.index('class: "gd-head"')


def test_plain_view_keeps_the_explanations_behind_why():
    # Spec 4: long paragraphs collapse behind "Why?" disclosures in the plain view; the
    # Technical view still shows them expanded.
    html = DASHBOARD_HTML
    assert "function whyDisclosure(" in html
    assert 'el("details", { class: "why" }' in html
    for summary in ("Why this status?", "How do we know what an AI sees?",
                    "What should a developer check first?"):
        assert summary in html


def test_no_console_sample_report():
    assert "console-sample" not in DASHBOARD_HTML
    assert "sendSampleReport" not in DASHBOARD_HTML
    assert "Send a sample report" not in DASHBOARD_HTML


def test_first_screen_two_choices():
    assert "npx stepstitch start --demo" in DASHBOARD_HTML
    assert "See it work in five minutes" in DASHBOARD_HTML
    assert "Connect your own app" in DASHBOARD_HTML
    assert "Set up my app" in DASHBOARD_HTML
    # An empty host opens on the two choices, not the settings checklist.
    assert "return mount(firstScreen(status), ticket)" in DASHBOARD_HTML
    assert "return mount(setupView(status)" not in DASHBOARD_HTML


def test_new_console_copy_uses_the_vocabulary():
    # Written in the 0.15.0 vocabulary from the start: no em-dash asides, no "shape".
    section = _guide_section()
    strings = re.findall(r'"((?:[^"\\]|\\.)*)"', section)
    for s in strings:
        if " " not in s:
            continue        # a route, an id or a class name: those keep their names
        assert "\u2014" not in s, f"em dash in new copy: {s!r}"
        assert not re.search(r"\bshapes?\b", s, re.I), f"'shape' in new copy: {s!r}"


def test_console_treats_an_unknown_browser_as_checking_not_missing():
    # null means "the host has not looked yet". Only an explicit false is a missing browser,
    # and the console asks again (bounded) until it is known.
    html = DASHBOARD_HTML
    assert "s.browser_available === false" in html
    assert "browser_available === null" in html
    start = html.index("function repollWhileChecking(")
    poll = html[start:html.index("async function loadStatus(")]
    assert "statusRepolls < 15" in poll and "2000" in poll
    # The demo runner check does the same for its own "checking" answer.
    assert "runner.checking" in html and "runnerRepolls < 15" in html
    # The install prompt is only offered after the checking branch has been ruled out.
    assert html.index("runner.checking))") < html.index('id: "install"')


def test_console_stops_saying_checking_once_the_repoll_budget_is_spent():
    html = DASHBOARD_HTML
    spent = html[html.index("runnerRepolls += 1;"):html.index("if (busy) return;",
                                                             html.index("runnerRepolls += 1;"))]
    assert "checking: false" in spent        # falls through to the normal not-ready step


# --- 0.15.0: the Setup page (screen E) and blockers in plain words ---

def _setup_section() -> str:
    """The Setup page's console code, between its two delimiter comments."""
    start = DASHBOARD_HTML.index("// ---- setup (screen E)")
    end = DASHBOARD_HTML.index("// ---- end of the setup section")
    return DASHBOARD_HTML[start:end]


def test_setup_route_and_four_steps():
    html = DASHBOARD_HTML
    section = _setup_section()
    # A sidebar item of its own, with a live count.
    assert '{ id: "setup", label: "Setup", render: renderSetup }' in html
    nav = html[html.index("function renderNav("):html.index("function renderStageNav(")]
    assert '" of 4"' in nav
    # The steps come from the host's live check, never from clicks.
    assert "function renderSetup(" in section
    assert 'adminApi("/setup")' in section
    assert "Each step is checked live against this host." in section
    assert '"Set up StepStitch with "' in section
    for title in ("Capture bugs from your app", "Run tests against your app",
                  "Verify fixes in your CI", "Connect your coding agent"):
        assert f'"{title}"' in section, f"setup step title missing: {title}"
    for step_id in ("capture", "tests", "ci", "agent"):
        assert f'{step_id}:' in section, f"no copy for the {step_id!r} step"
    # 1: the init command, with the framework kits as tabs.
    assert "npx stepstitch init" in section and "CONNECT_KITS.forEach" in section
    # Done, it says the host's own line ("2 reports received, last 5 minutes ago", pinned in
    # test_setup_state.py), never a count the page made up.
    capture = section[section.index("function captureStep("):section.index("function testsStep(")]
    assert "step.done ? step.detail : null" in capture
    # 2: where the app runs, the id field, optional sign-in, one save-and-test.
    assert "Tests need to know where " in section
    assert '"Save and test it"' in section
    assert '"Sign-in for tests (optional)"' in section
    assert '"/config/repro", jsonPut(' in section
    assert '"/freeze"' in section
    assert '"Needs 1 thing"' in section
    # 3: CI, with its own narrow token.
    for label in ("Download stepstitch-repro.yml", "Create a CI token", "Check for a CI report"):
        assert f'"{label}"' in section
    assert '"/setup/ci-workflow"' in section
    assert ("Then add two repository secrets: STEPSTITCH_BASE_URL and "
            "STEPSTITCH_VERIFY_TOKEN.") in section
    assert '"Not set up"' in section
    # 4: the agent, read-only.
    assert "npx stepstitch start --connect claude" in section
    assert "is connected with read-only access. It can't record a verdict on its own fix." \
        in section
    # Everything done: one line per step.
    assert "allDone" in section
    # The old views are folded in, and every way in reaches the new page.
    for dead in ("function connectView(", "function setupView(", "function setupMini(",
                 "function setupSteps(", "function checklist(", "Let's get this working"):
        assert dead not in html, f"dead setup code left behind: {dead}"
    first = html[html.index("function firstScreen("):html.index("// ---- end of the guide")]
    assert 'go("setup")' in first
    finish = html[html.index("function finishBlock("):html.index("function renderGuide(")]
    assert 'go("setup")' in finish
    # The guide docks right after the title, so its primary is the first focus stop.
    title = section.index('el("h1"')
    assert "guide-slot" in section[title:title + 400]
    # Written in the 0.15.0 vocabulary.
    for s in re.findall(r'"((?:[^"\\]|\\.)*)"', section):
        if " " not in s:
            continue
        assert "\u2014" not in s, f"em dash in setup copy: {s!r}"
        assert not re.search(r"\bshapes?\b", s, re.I), f"'shape' in setup copy: {s!r}"


def test_ci_token_uses_verify_scope():
    html = DASHBOARD_HTML
    section = _setup_section()
    # The Agents form offers the CI scope, labelled for what it can do.
    scopes = html[html.index("var SCOPES = ["):html.index("async function renderAgents(")]
    assert '["verify", "CI token (can only report results)"]' in scopes
    # The Setup page issues it through the existing Agents endpoint, scoped to verify only.
    assert '"/agents", jsonPost({' in section
    assert 'scope: "verify"' in section
    # Shown once, with a copy button, next to the secret it goes in. Never stored.
    assert "STEPSTITCH_VERIFY_TOKEN" in section
    assert "copyBtn(function () { return ciToken; }" in section
    # Once one is shown, the button cannot mint another.
    create = section[section.index('text: "Create a CI token"'):]
    assert create.index("disabled: !!ciToken") < create.index(");")
    # Local mode hands over the ingest credential the app server needs, beside the command.
    capture = section[section.index("function captureStep("):section.index("function testsStep(")]
    assert '"STEPSTITCH_INGEST_TOKEN=" + t' in capture
    # One /admin/setup read per visit, and none on the browser re-polls.
    count = section[section.index("function loadSetupCount("):]
    assert 'current === "setup") return;' in count[:300]
    assert "loadStatus(true)" in html and "if (!repoll) loadSetupCount();" in html
    assert "localStorage" not in section
    assert "sessionStorage" not in section
    assert "setPref(" not in section


def test_failure_page_blockers_use_plain_sentences():
    html = DASHBOARD_HTML
    # The sentences come from the host's one table, never from a copy in the page.
    assert 'adminApi("/blockers")' in html
    assert "function explainBlocker(" in html
    assert "function blockerField(" in html
    assert "This page has an id in its address" not in html
    # One explainer: the host's. The console reads `explained` off /execution and never
    # re-parses a readiness item's detail text.
    explainer = html[html.index("function explainBlocker("):html.index("function mergeRepro(")]
    assert "b.explained" in explainer
    assert ".detail" not in explainer and ".exec(" not in explainer
    assert "needs a test value for" not in html
    # The fix writes through the existing configuration API.
    field = html[html.index("function blockerField("):html.index("// ---- end of the setup")]
    assert "await saveRepro(p);" in field
    save = html[html.index("async function saveRepro("):html.index("function blockerField(")]
    assert 'callHost(ADMIN, "/config/repro", jsonPut({ config: ' in save
    # The failure page's next action says the sentence, and the raw item text is gone.
    nxt = html[html.index("function nextAction("):html.index("function actionButton(")]
    assert "explainBlocker(" in nxt
    assert "b0.title" not in nxt and "b0.detail" not in nxt
    top = html[html.index("function failureTop("):html.index("function whyDisclosure(")]
    assert "blockerField(" in top
    # Raw codes and the readiness item text stay, but only behind the Technical switch.
    for fn, nxt_fn in (("function executionBox(", "function shapeDetail("),
                       ("function reproVerdict(", "async function panelRepro(")):
        body = html[html.index(fn):html.index(nxt_fn)]
        raw = body.index("b.title")
        assert "tech" in body[:raw], f"{fn} shows raw blocker text outside Technical"
        assert "explainBlocker(" in body, f"{fn} has no plain sentence"


def test_setup_and_blockers_degrade_in_the_hosted_sample_console():
    # The hosted sample console has no /admin/setup and no /admin/blockers. The page must
    # never ask for them there: it says setup is for your own install, with the command.
    from fastapi.testclient import TestClient

    from server.demo_app import app

    client = TestClient(app)
    assert client.get("/admin/setup").status_code == 404
    assert client.get("/admin/blockers").status_code == 404
    assert client.get("/dashboard").status_code == 200

    demo = render_dashboard("n0nce", demo=True)
    section = demo[demo.index("// ---- setup (screen E)"):
                   demo.index("// ---- end of the setup section")]
    render = section[section.index("async function renderSetup("):]
    guard = render.index("if (DEMO) return mount(setupSample(), ticket);")
    assert guard < render.index("await loadSetupData()")
    # The only other reader of /admin/setup is a check button on the page itself, which the
    # sample page never draws.
    sample = section[section.index("function setupSample("):section.index("function setupStep(")]
    assert "recheck(" not in sample and "adminApi(" not in sample
    loader = section[section.index("function loadBlockers("):]
    assert loader.index("if (DEMO)") < loader.index('adminApi("/blockers")')
    count = demo[demo.index("function loadSetupCount("):]
    assert count.index("if (DEMO") < count.index('adminApi("/setup")')
    assert "Setup is for your own install." in section
    assert "npx stepstitch start" in section


# --- 0.15.0: "Needs you" (screen F), Trends, and one vocabulary -----------------------------

def _routes() -> str:
    start = DASHBOARD_HTML.index("var ROUTES = [")
    return DASHBOARD_HTML[start:DASHBOARD_HTML.index("];", start)]


def _needs_section() -> str:
    """The "Needs you" console code, between its two delimiter comments."""
    start = DASHBOARD_HTML.index("// ---- needs you (screen F)")
    end = DASHBOARD_HTML.index("// ---- end of the needs-you section")
    return DASHBOARD_HTML[start:end]


def test_default_route_is_needs_you():
    html = DASHBOARD_HTML
    routes = _routes()
    # The sidebar, in the approved order: Needs you lands, Trends keeps the charts.
    assert re.findall(r'\{ id: "(\w+)"', routes) == [
        "needs", "board", "trends", "setup", "agents", "governance"]
    assert '{ id: "needs", label: "Needs you", render: renderFrontPage }' in routes
    # It is where the console opens, and where an empty or unknown fragment falls back to.
    assert 'var current = "needs"' in html
    assert 'go(known ? known.id : "needs"' in html
    # The sidebar carries its live count, like Setup's "n of 4".
    nav = html[html.index("function renderNav("):html.index("function renderStageNav(")]
    assert 'id: "needsct"' in nav

    section = _needs_section()
    assert "async function renderFrontPage(" in section
    # The groups and the header line come from the server (metrics.py, where they are
    # tested), never re-derived here.
    assert "overview.needs_you" in section
    for number in ("need_you", "proven_7d", "people_open"):
        assert f"h.{number}" in section, f"header line never shows {number}"
    # Counts are reports, never people: one identity reports for many users.
    assert "people affected" not in section and "affected by open failures" not in section
    for words in ('" failures need you"', '" failure needs you"', '"proven fixed this week"',
                  '"reports in open failures"'):
        assert words in section, f"header line copy missing: {words}"
    # Four groups in the fixed order, with the approved headings and lines.
    groups = [
        ("proof_failed", "Fix failed its proof", "A fix was tried, and it did not pass its proof."),
        ("ready_for_fix", "Ready for a fix", "Hand to a developer or an agent."),
        ("needs_setting", "Needs one setting", "The test can't run yet."),
        ("waiting_first_run", "Waiting for the first run", None),
    ]
    table = section[section.index("var NEEDS_GROUPS = ["):]
    at = [table.index(f'id: "{key}"') for key, _, _ in groups]
    assert at == sorted(at), "the groups must render in metrics.GROUP_ORDER"
    for key, heading, line in groups:
        assert f'"{heading}"' in table, f"group heading missing: {heading}"
        if line:
            assert line in table, f"group line missing: {line}"
    # One button per row, mapped from the server's action key onto the failure page's own
    # next action. StepStitch dispatches nothing: the view never writes.
    for key, label in (("review_fix", '"Review the fix"'), ("copy_for_agent", '"Copy for agent"'),
                       ("add_setting", '"Add the value"'), ("run_test", '"Run the test 5 times"')):
        assert f"{key}:" in section and label in section, f"no button for {key}"
    runner = section[section.index("async function runNeedsAction("):]
    assert "nextAction(" in runner, "a row's button must run the failure page's next action"
    assert "act.run(" in runner
    assert "jsonPost(" not in section and 'method: "POST"' not in section
    # Rendering the view reads no row's execution (each read is an audited admin read): the
    # one-line reasons come from the facts on each item. Only a click reads one, and the
    # failure page it opens reuses it rather than reading it again.
    render = section[:section.index("async function runNeedsAction(")]
    assert "/execution" not in render and "adminApi(" not in render.replace(
        'adminApi("/status")', "")
    assert runner.count('"/execution"') == 1 and "execution: ex" in runner
    loader = html[html.index("async function loadTrace("):html.index("var EXECUTION_LABELS")]
    assert "if (p === null && execution) return Promise.resolve(execution);" in loader
    why = section[section.index("function needsWhy("):
                  section.index("async function runNeedsAction(")]
    for fact in ("i.proof", "i.held_out_check", "i.blocker", "i.red_runs", "i.stage"):
        assert fact in why, f"the reason never reads {fact}"
    # The hosted sample leads with its proven fix, which is in no group.
    assert "if (provenShape) root.appendChild(provenLead(provenShape));" in section
    assert '"See a fix proven end to end"' in section and '"Recorded example"' in section
    # The failure page shows the same action: "Review the fix" is its primary when a fix
    # failed its proof, and "Copy for agent" when the test is ready for one.
    nxt = html[html.index("function reviewFixAction("):html.index("function actionButton(")]
    assert 'id: "review-fix", label: "Review the fix"' in nxt
    # Hosted sample included: a failed fix is reviewed there too, not downloaded.
    assert nxt.count("return reviewFixAction(") == 2
    assert "not_fixed: 1" in html[html.index("var PROOF_FAILED = {"):]
    assert 'id: "agent", label: "Copy for agent"' in nxt
    # The guide docks right after the title, so its primary is the first focus stop.
    title = section.index('el("h1"')
    assert "guide-slot" in section[title:title + 600]


def test_trends_route_keeps_charts():
    routes = _routes()
    # Trends is the old overview, unchanged: same renderer, same charts.
    assert '{ id: "trends", label: "Trends", render: renderOverview }' in routes
    assert '"overview"' not in routes, "the overview is now Trends"
    body = DASHBOARD_HTML[DASHBOARD_HTML.index("async function renderOverview("):
                          DASHBOARD_HTML.index("function pageName(")]
    for chart in ("areaChart(m.series", "donut(m.stages", "overviewMetrics(overview)"):
        assert chart in body, f"Trends lost {chart}"
    for tile in ("Open failures", "People affected", "Proven fixed", "Repeat rate"):
        assert tile in body
    # An old #/overview link still lands on the charts.
    router = DASHBOARD_HTML[DASHBOARD_HTML.index("function routeFromHash("):]
    assert 'parts[0] === "overview"' in router[:900] and '"trends"' in router[:900]


# Every visible string in the console speaks the vocabulary (spec section 9, the glossary):
# the internal names stay in the code, the API and the enum values, never on screen.
_COPY_KEYS = re.compile(
    r'(?<![\w.$])(?:text|label|plain|title|why|teach|blank|card|todo|done|placeholder|'
    r'"aria-label")\s*:\s*')
_COPY_CALLS = re.compile(r"(?:createTextNode|box|whyDisclosure|spinner|emptyState)\(|"
                         r"\.textContent\s*=\s*")
_INTERNAL_WORDS = [
    (re.compile(r"\bshapes?\b", re.I), "shape"),
    (re.compile(r"\bDraft\b"), "Draft"),
    (re.compile(r"needs_setup"), "needs_setup"),
    (re.compile(r"held_out_failed"), "held_out_failed"),
]


def _literals_in_expression(src: str, at: int) -> list[str]:
    """The string literals of the JS expression starting at ``at``: up to the comma, semicolon
    or closing bracket that ends it at its own depth. Literals inside nested calls count:
    ``text: tech ? "a" : plain("b")`` yields both."""
    out, depth, i = [], 0, at
    while i < len(src):
        c = src[i]
        if c in "\"'`":
            j, buf = i + 1, []
            while src[j] != c:
                if src[j] == "\\":
                    buf.append(src[j:j + 2])
                    j += 2
                    continue
                buf.append(src[j])
                j += 1
            out.append("".join(buf))
            i = j + 1
            continue
        if c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                break
            depth -= 1
        elif c in ",;" and depth == 0:
            break
        i += 1
    return out


def _is_copy(literal: str) -> bool:
    """Words a person reads, not an identifier, a class name, a route or an API path."""
    if not re.search(r"[A-Za-z]", literal):
        return False
    if not re.search(r"\s", literal):
        if re.search(r"[/_#.:=$]", literal) or re.fullmatch(r"[a-z][a-z0-9-]*", literal):
            return False        # "#/shape/", "/shapes/", "known_shape", "gd-card"
    return True


def _visible_copy() -> list[str]:
    script = DASHBOARD_HTML[DASHBOARD_HTML.index("<script"):]
    found: list[str] = []
    for pattern in (_COPY_KEYS, _COPY_CALLS):
        for m in pattern.finditer(script):
            found.extend(_literals_in_expression(script, m.end()))
    # The plain-word tables the page renders from.
    vocab = dict(re.findall(r'(\w+): "([^"]*)"', script[script.index("var VOCAB = {"):
                                                          script.index("};", script.index(
                                                              "var VOCAB = {"))]))
    found.extend(vocab.values())
    for table in ("var STAGES = [", "var WARNINGS = {", "var CONFIDENCE = [",
                  "var FIX_WORDS = {", "var SCOPES = [", "var LIFECYCLE = ["):
        start = script.index(table)
        found.extend(_literals_in_expression(script, start + len(table)))
    return [s for s in found if _is_copy(s)]


def test_no_internal_words_in_visible_copy():
    copy = _visible_copy()
    assert len(copy) > 300, "the scan found too little copy: did a pattern stop matching?"
    for s in copy:
        for pattern, word in _INTERNAL_WORDS:
            assert not pattern.search(s), f"internal word {word!r} in visible copy: {s!r}"
        # No em-dash asides. A lone dash is the empty-cell placeholder, not an aside.
        if s.strip() != "—":
            assert "—" not in s, f"em dash in visible copy: {s!r}"
    # The scan is not fooled by identifiers and routes, which keep their names.
    assert not _is_copy("#/shape/") and not _is_copy("/shapes/") and not _is_copy("known_shape")
    assert _is_copy("Draft") and _is_copy("Known shape")
    # The vocabulary is one map, and the stage labels and the lifecycle strip read from it.
    script = DASHBOARD_HTML
    vocab = script[script.index("var VOCAB = {"):script.index("};", script.index("var VOCAB = {"))]
    for key, words in (("draft", "Test written"), ("reproduced", "Fails as reported"),
                       ("confirmed_fixed", "Fix verified"), ("needs_setup", "Needs one setting"),
                       ("held_out_failed", "Failed the hidden check"),
                       ("replayability", "How reliably it reproduces")):
        assert f'{key}: "{words}"' in vocab, f"VOCAB.{key} must read {words!r}"
    stages = script[script.index("var STAGES = ["):script.index("var ALWAYS_SHOWN")]
    assert "plain: VOCAB.reproduced" in stages and "plain: VOCAB.confirmed_fixed" in stages
    labels = script[script.index("var EXECUTION_LABELS = {"):
                    script.index("function workflowStripe(")]
    for key in ("draft", "reproduced", "confirmed_fixed"):
        assert f"label: VOCAB.{key}" in labels


def _fn(name: str, until: str) -> str:
    return DASHBOARD_HTML[DASHBOARD_HTML.index(f"function {name}("):
                          DASHBOARD_HTML.index(until)]


def test_an_unread_failure_state_offers_no_primary_action():
    """A failed /execution read must never look like "not run yet": that would offer
    "Run the test 5 times" on a frozen test, and a second run replaces its red baseline."""
    nxt = _fn("nextAction", "function actionButton(")
    unread = nxt.index("trace.execution === null")
    # The unread branch is the first decision, before any branch that can offer a run.
    assert unread < nxt.index("if (DEMO)") < nxt.index('label: "Run the test 5 times"')
    branch = nxt[unread:nxt.index("var ex = (trace || {}).execution || {};")]
    assert 'id: "retry"' in branch and 'label: "Retry"' in branch
    assert "Couldn't read this failure's state" in branch
    assert "actFreeze" not in branch and "actVerify" not in branch
    # Every read hands null on failure, never {} (which reads as "nothing frozen yet").
    load = _fn("loadTrace", "var EXECUTION_LABELS")
    assert '"/execution").catch(function () { return null; })' in load
    assert "execution: results[5] || null" in load
    row = _fn("runNeedsAction", "// ---- end of the needs-you section")
    assert ".catch(function () { return null; })" in row
    assert "return {}" not in row
    # Unread from the list: open the failure page (which reads it again), pick no action.
    assert row.index("if (!ex) return openShape(") < row.index("nextAction(")


def test_copy_never_claims_success_without_the_clipboard():
    packet = _fn("copyPacket", "function specDownload(")
    assert "copyText(" in packet and "navigator.clipboard" not in packet
    copy = _fn("copyText", "function selectContents(")
    # Without the Clipboard API (or when it refuses): the select-and-copy fallback, and a
    # rejection when that fails too, so the button shows the failure, not "Copied".
    assert "copyByHand(text)" in copy
    by_hand = _fn("copyByHand", "function copyText(")
    assert ".select()" in by_hand and 'execCommand("copy")' in by_hand
    assert "throw new Error(COPY_FAILED)" in by_hand
    btn = _fn("copyBtn", "// Evidence has to be able to LEAVE")
    assert btn.index('"Copied"') > btn.index("copyText(getText())")
    assert "Couldn't copy" in btn and "selectContents(" in btn
    # "It's selected" only when something was; otherwise say what to do.
    assert "picked ?" in btn and "Select the text and copy it yourself" in btn


def test_the_proof_check_names_the_demo_policy_by_its_full_path():
    """Step 4 runs from wherever the browser saved fixproof.json, with npx (a person who
    started the demo with npx has no `stepstitch` on their PATH)."""
    cmd = _fn("proofCommand", "function finishBlock(")
    assert "'npx stepstitch proof verify fixproof.json --policy \"'" in cmd
    assert '"proof-policy.json"' in cmd
    finish = _fn("finishBlock", "// The guide panel.")
    assert "proofCommand(state.folder)" in finish
    assert "where fixproof.json was saved" in finish.replace("\" +\n        \"", "")


def test_needs_page_declares_proven_once():
    page = _fn("renderEngineering", "function provenLead(")
    assert page.count("var proven ") == 0, "the page reads its tiles from engineeringTiles"
    assert page.count("engineeringTiles(") == 1
    assert "var provenShape" in page


def test_start_over_copy_matches_its_button():
    # The guide tells the person which control loads the demo report again; it must be the
    # control's real label, and reset really does load it again (test_demo_mode).
    assert 'text: "Start the demo over"' in DASHBOARD_HTML
    assert "press Start the demo over to load it again" in DASHBOARD_HTML
    assert "press Start over" not in DASHBOARD_HTML


_NEXT_ACTION_HARNESS = """
var DEMO = false, lastStatus = { local_mode: true }, guide = null, demoFix = null;
var runner = { node: true, packages: true, browser: true }, runnerChecking = false;
var currentShapeId = "s1", opened = [];
function guideOn() { return false; }
function unanimousRed() { return false; }
function proofFailedVerdict() { return null; }
function runnerReady() { return true; }
function explainBlocker(b) { return b; }
function pref() { return false; }
function openShape(id, o) { opened.push([id, o]); }
var unread = nextAction({ id: "t", execution: null }, null, null);
unread.run();
var empty = nextAction({ id: "t", execution: {} }, null, null);
console.log(JSON.stringify({ unread: [unread.id, unread.label], opened: opened,
                             empty: empty.id }));
"""


def test_an_unread_failure_state_runs_as_retry_only(tmp_path):
    """The same rule, executed: nextAction on an unread state offers Retry (which reads the
    page again), while a read that found nothing still offers the first run."""
    import json
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not on PATH")
    script = render_dashboard("n0nce", demo=False)
    body = script[script.index("  function nextAction("):script.index("  function actionButton(")]
    harness = tmp_path / "next_action.js"
    harness.write_text(body + _NEXT_ACTION_HARNESS, encoding="utf-8")
    out = subprocess.run([node, str(harness)], capture_output=True, text=True, timeout=60,
                         shell=False, check=True).stdout
    got = json.loads(out)
    assert got["unread"] == ["retry", "Retry"]
    assert got["opened"] == [["s1", {"fromHash": True, "refresh": True}]]
    assert got["empty"] == "freeze"


# --- 0.15.0: role front pages, starting with Engineering -----------------------------------

_ROLE_NODE_PRELUDE = """
var store = {};
var localStorage = {
  getItem: function (k) {
    return Object.prototype.hasOwnProperty.call(store, k) ? store[k] : null;
  },
  setItem: function (k, v) { store[k] = String(v); }
};
function Node(tag) {
  this.tag = tag; this.attrs = {}; this.kids = []; this.className = ""; this._t = "";
}
Node.prototype.setAttribute = function (k, v) { this.attrs[k] = v; };
Node.prototype.appendChild = function (c) { this.kids.push(c); return c; };
Object.defineProperty(Node.prototype, "firstChild", {
  get: function () { return this.kids.length ? this.kids[0] : null; }
});
Node.prototype.removeChild = function (c) {
  var i = this.kids.indexOf(c);
  if (i >= 0) this.kids.splice(i, 1);
  return c;
};
var focused = [];
Node.prototype.focus = function () { focused.push(this); };
Object.defineProperty(Node.prototype, "textContent", {
  set: function (v) { this._t = v; },
  get: function () {
    return this._t + this.kids.map(function (k) { return k.textContent; }).join("");
  }
});
var document = {
  createElement: function (t) { return new Node(t); },
  createTextNode: function (t) { var n = new Node("#text"); n._t = t; return n; }
};
function findAll(n, pred, out) {
  out = out || [];
  if (pred(n)) out.push(n);
  n.kids.forEach(function (k) { findAll(k, pred, out); });
  return out;
}
function buttonNamed(n, text) {
  return findAll(n, function (x) { return x.tag === "button" && x.textContent === text; })[0];
}
function anchors(n, out) {
  out = out || [];
  if (n.tag === "a") out.push(n);
  n.kids.forEach(function (k) { anchors(k, out); });
  return out;
}
"""


def _run_node(tmp_path, body: str) -> dict:
    import json
    import shutil
    import subprocess

    import pytest

    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not on PATH")
    harness = tmp_path / "role_views.js"
    harness.write_text(_ROLE_NODE_PRELUDE + body, encoding="utf-8")
    run = subprocess.run([node, str(harness)], capture_output=True, text=True, timeout=60,
                         shell=False, check=False)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


_ROLE_PAGE_STUBS = ("function renderEngineering() {} function renderSupport() {} "
                    "function renderSecurity() {} function renderLeadership() {}; ")


def _between(start: str, end: str) -> str:
    at = DASHBOARD_HTML.index(start)
    return DASHBOARD_HTML[at:DASHBOARD_HTML.index(end, at)]


def _role_section() -> str:
    return _between("// ---- role views", "// ---- end of role views")


def test_four_roles_and_engineering_is_the_default(tmp_path):
    section = _role_section()
    assert 'var ROLES = ["engineering", "support", "security", "leadership"];' in section
    # The sidebar group is named for what it does, and each role is a toggle button.
    assert '"View as"' in DASHBOARD_HTML
    assert 'id="rolenav"' in DASHBOARD_HTML
    assert '"aria-pressed"' in _fn("roleSwitch", "// ---- end of role views")
    # Roles are front pages, not access levels: the switch goes to the "needs" route, which
    # every role shares, and no route is added, removed or hidden by role.
    assert re.findall(r'\{ id: "(\w+)"', _routes()) == [
        "needs", "board", "trends", "setup", "agents", "governance"]
    assert 'go("needs")' in _fn("chooseRole", "// ---- end of role views")
    assert "ROLE_PAGES" in section and "engineering: renderEngineering" in section
    # Executed: nothing stored means Engineering.
    got = _run_node(tmp_path, _between("  function pref(", "  var tech = pref")
                    + _ROLE_PAGE_STUBS + section + """
console.log(JSON.stringify({ role: currentRole(), roles: ROLES }));""")
    assert got["role"] == "engineering"
    assert got["roles"] == ["engineering", "support", "security", "leadership"]


def test_role_and_app_choice_are_remembered(tmp_path):
    section = _role_section()
    assert 'setPref("role", role)' in section and 'setPref("app", ' in section
    got = _run_node(tmp_path, _between("  function pref(", "  var tech = pref")
                    + _ROLE_PAGE_STUBS + section + """
var out = {};
setRole("security");
out.role = currentRole();
store.ss_role = "root";                  // a value nobody set through the console
out.bad_role = currentRole();
setAppFilter("accounts");
out.app = appFilter();
setAppFilter(null);
out.cleared = appFilter();
setPref("tech", true);
out.tech = pref("tech", false);
console.log(JSON.stringify(out));""")
    assert got == {"role": "security", "bad_role": "engineering", "app": "accounts",
                   "cleared": None, "tech": True}
    # The switch is a button group: pressed state is announced, nothing relies on colour.
    switch = _fn("roleSwitch", "// ---- end of role views")
    assert "aria-pressed" in switch and "onclick" in switch


def test_engineering_rows_show_the_newest_link_and_waiting_time(tmp_path):
    page = _between("function renderEngineering(", "function provenLead(")
    row = _between("function needsRow(", "// The row's one-line reason")
    assert "item.newest_link" in row and "item.waiting_since" in row and "item.apps" in row
    assert "No link yet" in row and "No attempt yet" not in DASHBOARD_HTML
    assert "linkLine(" in row and "waitingText(" in row
    assert "claimed_fixed" in DASHBOARD_HTML[DASHBOARD_HTML.index("var LINK_STATUS"):]
    # The failure still counts reports from every app: the row says so when a filter is on.
    assert '" reports in this failure"' in row
    # One filter reads and one stores; the page reads the failures for that app only.
    assert '"/shapes?app=" + encodeURIComponent(app)' in DASHBOARD_HTML
    assert "ROLE_PAGES[role]" in _between("async function renderFrontPage(", "function linkLine(")
    assert "headline" in page
    got = _run_node(tmp_path, _between("  function waitingText(", "  function appName(")
                    + """
var now = Date.parse("2026-12-03T12:00:00Z");
console.log(JSON.stringify([
  waitingText("2026-12-03T11:20:00Z", now), waitingText("2026-12-03T10:00:00+00:00", now),
  waitingText("2026-12-02T09:00:00Z", now), waitingText("2026-11-29 12:00:00", now),
  waitingText(null, now), waitingText("not a time", now),
  waitingText("2026-12-03T12:00:00Z", now), waitingText("2026-12-05T12:00:00Z", now)]));""")
    # A time that has not come yet (a skewed clock) is not a wait, and is never made up.
    assert got == ["40 min", "2 h", "1 day", "4 days", "", "", "1 min", ""]


def test_link_urls_render_only_through_safe_url(tmp_path):
    line = _fn("linkLine", "function waitingText(")
    assert "extLink(" in line
    assert "safeUrl(rawUrl)" in _fn("extLink", "// ---- fingerprint glyph")
    assert "innerHTML" not in line and "fetch(" not in line
    prelude = (_between("  function el(", "  function svg(")
               + _between("  function clear(", "  // ---- fingerprint glyph")
               + _between("  var LINK_KIND = ", "  function waitingText("))
    got = _run_node(tmp_path, prelude + """
function view(link) {
  var node = linkLine(link), a = anchors(node);
  return { text: node.textContent,
           links: a.map(function (x) { return [x.attrs.href, x.attrs.rel, x.attrs.target]; }) };
}
console.log(JSON.stringify([
  view({ kind: "pull_request", label: "PR 412", url: "https://git.example.com/pr/412" }),
  view({ kind: "ticket", label: "TKT-9", url: "javascript:alert(1)" }),
  view({ kind: "ticket", label: "TKT-9", url: "data:text/html,x" }),
  view({ kind: "other", label: "<img src=x onerror=alert(1)>", url: null }),
  view({ kind: "ci_run", label: "Run 7", url: "HTTP://ci.example.com/7" })]));""")
    ok, js, data, markup, upper = got
    assert ok["links"] == [["https://git.example.com/pr/412", "noopener noreferrer", "_blank"]]
    assert ok["text"] == "Pull request: PR 412"
    for refused in (js, data, markup):
        assert refused["links"] == [], "an unsafe or missing URL must stay plain text"
    assert js["text"] == "Ticket: TKT-9" and "javascript" not in js["text"]
    assert markup["text"] == "Link: <img src=x onerror=alert(1)>"   # text, never markup
    assert upper["links"][0][0] == "HTTP://ci.example.com/7"


def test_headline_omits_the_median_when_null(tmp_path):
    section = _between("  function hoursText(", "  function appName(")
    tiles = _between("  function engineeringTiles(", "  function renderEngineering(") \
        if "  function renderEngineering(" in DASHBOARD_HTML else ""
    assert tiles, "engineeringTiles must sit before renderEngineering"
    got = _run_node(tmp_path, section + tiles + """
function keys(h, f) {
  return engineeringTiles(h, f).map(function (t) { return t.key + ":" + t.value; });
}
var base = { need_you: 4, proven_7d: 6, people_open: 31 };
console.log(JSON.stringify({
  none: keys(base, false),
  null_median: keys(Object.assign({}, base, { median_report_to_proven_hours: null,
                    claimed_unproven: null, proven_first_7d: null }), false),
  median: keys(Object.assign({}, base, { median_report_to_proven_hours: 33.6,
                    proven_first_7d: 5 }), false),
  zero_median: keys(Object.assign({}, base, { median_report_to_proven_hours: 0 }), false),
  notes: engineeringTiles(Object.assign({}, base, { claimed_unproven: 2 }), false)
           .map(function (t) { return t.note; }),
  gone: engineeringTiles({}, false).length,
  filtered: engineeringTiles(base, true).map(function (t) { return t.label + "|" + t.note; }),
  hours: [hoursText(0.5), hoursText(1), hoursText(5.25), hoursText(33.6), hoursText(24),
          hoursText(100)],
  one: engineeringTiles({ need_you: 1, people_open: 1 }, false)
         .map(function (t) { return t.value + " " + t.label; }),
  many: engineeringTiles({ need_you: 2, people_open: 2 }, false)
         .map(function (t) { return t.value + " " + t.label; })
}));""")
    assert got["one"] == ["1 needs you", "1 report in open failures"]
    assert got["many"] == ["2 need you", "2 reports in open failures"]
    assert got["none"] == ["need:4", "proven:6", "reports:31"]
    assert got["null_median"] == ["need:4", "proven:6", "reports:31"]
    assert got["median"] == ["need:4", "proven:6", "median:1.4 days", "reports:31"]
    # A measured 0 is a value (reports closed at once): it shows, as a time.
    assert "median:30 min" not in got["zero_median"] and any(
        k.startswith("median:") for k in got["zero_median"])
    # The claimed count has no time window, and the note says so: it is not read as more of
    # the week's figure.
    assert got["notes"] == [None, "2 claimed fixed, not proven yet, from any week", None]
    assert got["gone"] == 0, "no headline, no tiles: never a 0"
    # With an app filter the report count still spans every app of a kept failure.
    reports = [x for x in got["filtered"] if x.startswith("reports")][0]
    assert "other apps" in reports
    assert got["hours"] == ["30 min", "1 hour", "5.3 hours", "1.4 days", "1 day", "4.2 days"]


def test_app_filter_shows_raw_ids_when_no_names_are_set(tmp_path):
    names = _between("  function appName(", "  function engineeringTiles(")
    got = _run_node(tmp_path, names + """
console.log(JSON.stringify([
  appName({ id: "checkout", name: "checkout", count: 3 }),
  appName({ id: "acc-7", name: "Accounts", count: 1 }),
  appName({ id: "orphan" }), appName({ id: "blank", name: "" })]));""")
    assert got == ["checkout", "Accounts", "orphan", "blank"]
    section = _between("function engineeringFilter(", "function renderEngineering(") \
        if "function engineeringFilter(" in DASHBOARD_HTML else ""
    assert section, "the app filter row must be built by engineeringFilter"
    assert '"aria-pressed"' in section and '"All apps"' in section
    assert "setAppFilter(" in section and "textContent" not in section.replace("text:", "")
    # The chips are the apps the host has seen, so they come from the unfiltered read too.
    assert "knownApps" in DASHBOARD_HTML
    assert 'api("/shapes")' in _between("async function renderFrontPage(", "function linkLine(")


# --- 0.15.0: the Support, Security and Leadership pages ---------------------------------------

def _shared_helpers() -> str:
    """What the three pages share, as source: the element builder, the time words, the tiles."""
    return ("var DEMO = false;\n" + _between("  function pref(", "  var tech = pref")
            + _between("  function el(", "  function svg(")
            + _between("  function clear(", "  function esc(")
            + _between("  function waitingText(", "  function appName(")
            + _between("// ---- role pages: shared ----", "// ---- end of role page helpers ----"))


def _support_section() -> str:
    return _between("// ---- Support ----", "// ---- end of Support ----")


def test_support_page_shows_no_test_code_or_reporter_text(tmp_path):
    section = _support_section()
    # The lookup reads the status, the failure's plain title and a count, and nothing else.
    for banned in ("explanation", "footsteps", "playwright", "/execution", "agent-packet",
                   "user_id", "/sessions", "innerHTML", "/reproduce", "/verifications"):
        assert banned not in section, f"the Support page must not touch {banned!r}"
    assert '"/status"' in section
    # The summary's headline can hold a status code and a route: it is never read here.
    assert "/summary" not in section and "headline" not in section
    assert set(re.findall(r"\bst\.(\w+)", section)) == {"status", "updated_at"}
    got = _run_node(tmp_path, _shared_helpers()
                    + _between("// ---- Support ----", "// ---- Support page ----")
                    + _between("// ---- Support page ----", "async function renderSupport(")
                    + """
var reply = { status: "in_progress", updated_at: "2026-12-03T10:00:00Z",
              explanation: "MY SECRET WORDS", user_id: "alice@example.com",
              playwright: "await page.goto('/x')", footsteps: [{ route: "/pay" }] };
var card = supportCard("trc_1", reply, { title: "Checkout total is wrong", more: 13 });
console.log(JSON.stringify({ text: card.textContent }));""")
    text = got["text"]
    for leaked in ("MY SECRET", "alice", "playwright", "page.goto", "/pay"):
        assert leaked not in text
    assert "trc_1" in text and "In progress" in text and "Checkout total is wrong" in text
    assert "13 more reports" in text


def test_support_sentences_are_the_three_fixed_ones(tmp_path):
    section = _support_section()
    assert not re.search(r"\b(people|users?)\b", section, re.I), \
        "counts are reports: say so, never people or users"
    got = _run_node(tmp_path, _shared_helpers()
                    + _between("// ---- Support ----", "// ---- Support page ----")
                    + """
console.log(JSON.stringify({ says: SUPPORT_SAYS, status: SUPPORT_STATUS,
  more: [moreReportsText(1), moreReportsText(2), moreReportsText(1300)],
  unknown: supportSays("held") }));""")
    assert got["says"] == {
        "received": "We have your report and it is in the queue.",
        # True for every case the host maps to in progress, a measured red run or a link
        # alone: it claims no reproduction.
        "in_progress": ("We are working on this. "
                        "We will confirm when the fix has been verified."),
        "fixed": "This is fixed, and the fix has been verified."}
    assert {k: v["text"] for k, v in got["status"].items()} == {
        "received": "Received", "in_progress": "In progress", "fixed": "Fixed and proven"}
    assert got["more"] == ["1 more report", "2 more reports", "1,300 more reports"]
    assert got["unknown"] is None, "a status the page does not know gets no sentence"


def test_security_tiles_hide_without_their_fact(tmp_path):
    section = _between("// ---- Security ----", "// ---- end of Security ----")
    assert "Never used" not in section and "never used" not in section
    got = _run_node(tmp_path, _shared_helpers()
                    + _between("// ---- Security ----", "// ---- Security page ----") + """
function keys(p) { return securityTiles(p).map(function (t) { return t.key; }); }
function tile(p, k) {
  return securityTiles(p).filter(function (t) { return t.key === k; })[0];
}
var base = { profile: "financial-services-enterprise", retention_days: 30, distinct_users: 3,
             last_report_at: "2026-12-03T10:00:00Z", scrub_refusals_7d: 0,
             service_version: "0.14.0" };
console.log(JSON.stringify({
  empty: keys({}),
  base: keys(base),
  with_sdk: keys(Object.assign({}, base, { sdk_version: "1.2.3" })),
  zero: tile(base, "refused").value,
  no_refusals: keys(Object.assign({}, base, { scrub_refusals_7d: undefined })),
  note_absent: tile(base, "retention").note,
  note_daily: tile(Object.assign({}, base, { purge_interval_hours: 24 }), "retention").note,
  note_6h: tile(Object.assign({}, base, { purge_interval_hours: 6 }), "retention").note,
  profile: tile(base, "profile").value,
  one_day: tile({ retention_days: 1 }, "retention").value,
  last: tile(base, "last").value,
  used: [lastUsedText(null), lastUsedText(undefined), lastUsedText("")],
  used_real: lastUsedText("2026-12-03T10:00:00Z").slice(-4),
  sdk: tile(Object.assign({}, base, { sdk_version: "1.2.3" }), "sdk").value
}));""")
    assert got["empty"] == [], "no fact, no tile: never a made-up number"
    assert got["base"] == ["retention", "profile", "last", "refused", "service"]
    assert "sdk" not in got["base"] and "sdk" in got["with_sdk"]
    assert got["zero"] == "0", "a real zero stays"
    assert "refused" not in got["no_refusals"]
    assert got["note_absent"] is None, "an interval nobody told the host is left out"
    assert got["note_daily"] == "expired reports are purged daily"
    assert got["note_6h"] == "expired reports are purged every 6 hours"
    assert got["profile"] == "Financial services enterprise"
    assert got["one_day"] == "1 day"
    assert got["last"].endswith("ago")
    assert got["used"] == ["No use recorded"] * 3 and got["used_real"].endswith("ago")
    assert got["sdk"] == "1.2.3"


def test_erase_panel_shows_only_on_a_multi_user_host_and_has_no_control(tmp_path):
    section = _between("// ---- Security ----", "// ---- end of Security ----")
    # The console never carries a destructive verb against evidence (see test_host.py).
    for banned in ("/by-user/", 'method: "DELETE"', "DELETE", "/maintenance/purge"):
        assert banned not in section, f"the Security page must not contain {banned!r}"
    page = _between("async function renderSecurity(", "// ---- end of Security ----")
    assert "eraseCard(" in page
    helpers = (_shared_helpers() + _between("// ---- Security ----", "// ---- Security page ----")
               + _between("function eraseCard(", "function auditCard("))
    got = _run_node(tmp_path, helpers + """
function count(n, tags, out) {
  out = out || 0;
  if (tags.indexOf(n.tag) >= 0) out++;
  n.kids.forEach(function (k) { out = count(k, tags, out); });
  return out;
}
var hidden = [eraseCard({ distinct_users: 1 }), eraseCard({ distinct_users: 0 }),
              eraseCard({}), eraseCard({ distinct_users: null }),
              eraseCard({ distinct_users: "3" })].map(function (c) { return c === null; });
var card = eraseCard({ distinct_users: 2 });
console.log(JSON.stringify({ hidden: hidden, can: [canErase({ distinct_users: 2 }),
  canErase({ distinct_users: 1 })],
  controls: count(card, ["input", "button", "textarea", "select"]),
  text: card.textContent }));""")
    assert got["hidden"] == [True] * 5, "the panel shows only when distinct_users is more than 1"
    assert got["can"] == [True, False]
    assert got["controls"] == 0, "no input and no button: erasing is not done from the console"
    assert "Erase one user's reports" in got["text"]
    assert "API" in got["text"] and "docs/api-reference.md" in got["text"]
    assert "/by-user/" not in got["text"] and "DELETE" not in got["text"]


def test_leadership_says_reports_not_people_and_hides_null_medians(tmp_path):
    section = _between("// ---- Leadership ----", "// ---- end of Leadership ----")
    assert not re.search(r"\b(people|users?)\b", section, re.I)
    assert "reported again after a proven fix" in section
    assert "from the first stored report" in section
    got = _run_node(tmp_path, _shared_helpers()
                    + _between("// ---- Leadership ----", "// ---- Leadership page ----") + """
var weeks = [{ start: "2026-11-02", proven: null }, { start: "2026-11-09", proven: 0 },
             { start: "2026-11-16", proven: 3 }, { start: "2026-11-23", proven: 1 }];
var lead = { weeks: weeks, covered_since: "2026-11-10T08:00:00+00:00",
             window_start: "2026-11-10T08:00:00+00:00",
             median_report_to_proven_hours: null, previous_median_report_to_proven_hours: null,
             reports_fixed: 12, came_back: 1, by_app: [] };
function keys(l, h) { return leadershipTiles(l, h).map(function (t) { return t.key; }); }
function tile(l, h, k) {
  return leadershipTiles(l, h).filter(function (t) { return t.key === k; })[0];
}
var withMedian = Object.assign({}, lead, { median_report_to_proven_hours: 33.6,
                                           previous_median_report_to_proven_hours: 76.8 });
var noPrev = Object.assign({}, withMedian, { previous_median_report_to_proven_hours: null });
var none = { weeks: weeks.map(function (w) { return { start: w.start, proven: null }; }),
             covered_since: null, window_start: null, median_report_to_proven_hours: null,
             previous_median_report_to_proven_hours: null, reports_fixed: null,
             came_back: null, by_app: [] };
console.log(JSON.stringify({
  null_median: keys(lead, { claimed_unproven: null }),
  median: keys(withMedian, {}),
  median_notes: tile(withMedian, {}, "median").note,
  median_value: tile(withMedian, {}, "median").value,
  prev_note_null: tile(noPrev, {}, "median").note,
  claimed_null: tile(lead, { claimed_unproven: null }, "proven").note,
  claimed_none: tile(lead, { claimed_unproven: 0 }, "proven").note,
  claimed_two: tile(lead, { claimed_unproven: 2 }, "proven").note,
  proven_total: tile(lead, {}, "proven").value,
  labels: leadershipTiles(lead, {}).map(function (t) { return t.label; }),
  nothing: leadershipTiles(none, {}).length,
  rows: weekRows(lead).map(function (r) { return [r.value, r.nodata, r.pct]; }),
  row_label: weekRows(lead)[0].label,
  since: [dataSince(lead), dataSince(none),
          dataSince({ covered_since: "2026-11-10T08:00:00+00:00" })],
  weeks: [weeksChoice()]
}));""")
    assert got["null_median"] == ["proven", "fixed", "back"], "a null median hides its tile"
    assert got["median"] == ["proven", "median", "fixed", "back"]
    assert got["median_value"] == "1.4 days"
    assert got["median_notes"] == ["from the first stored report",
                                   "was 3.2 days the 4 weeks before"]
    assert got["prev_note_null"] == ["from the first stored report"]
    assert got["claimed_null"] is None and got["claimed_none"] is None
    assert got["claimed_two"] == "2 claimed fixed, not proven yet, from any week"
    assert got["proven_total"] == "4"
    assert "reported again after a proven fix" in got["labels"]
    assert "reports whose bug was fixed" in got["labels"]
    assert got["nothing"] == 0, "with no data there is no tile, never a 0"
    # No data is not zero: the bar for it is drawn differently.
    assert got["rows"] == [[None, True, 0], [0, False, 0], [3, False, 100], [1, False, 33]]
    assert got["row_label"].startswith("Week of")
    assert got["since"][0].startswith("data since") and got["since"][1] is None
    assert got["since"][2].startswith("data since")
    assert got["weeks"] == [8], "the weeks selector defaults to 8 on a host"


def test_support_security_and_leadership_have_no_guide_slot_and_engineering_keeps_it():
    roles = _between("var ROLE_PAGES = {", "};")
    for role, fn in (("engineering", "renderEngineering"), ("support", "renderSupport"),
                     ("security", "renderSecurity"), ("leadership", "renderLeadership")):
        assert f"{role}: {fn}" in roles, f"{role} has no page registered"
    assert "guide-slot" not in _between("function rolePage(", "// ---- end of role page helpers")
    pages = {
        "support": _support_section(),
        "security": _between("// ---- Security ----", "// ---- end of Security ----"),
        "leadership": _between("// ---- Leadership ----", "// ---- end of Leadership ----"),
    }
    for role, src in pages.items():
        assert src.count("rolePage(") == 1, f"{role} builds its page through rolePage"
        assert src.count('class: "primary"') <= 1, f"{role} has more than one primary action"
        assert "innerHTML" not in src and "fetch(" not in src
    assert pages["support"].count('class: "primary"') == 1
    engineering = _between("function renderEngineering(", "function provenLead(")
    assert "guide-slot" in engineering and engineering.count('class: "primary"') == 0


def test_audit_download_pages_until_done_then_offers_the_json_with_copy(tmp_path):
    section = _between("// ---- Security ----", "// ---- end of Security ----")
    assert '"&before=" + encodeURIComponent(' in section
    card = _between("function auditCard(", "// ---- end of Security ----")
    assert "copyBtn(" in card and "tabindex" in card and 'el("code"' in card
    got = _run_node(tmp_path, _between("// ---- Security ----", "// ---- Security page ----") + """
var asked = [], seen = [];
var pages = { "": { entries: [{ id: 3 }, { id: 2 }], next: "c1" },
              "c1": { entries: [{ id: 1 }], next: "c2" },
              "c2": { entries: [{ id: 0 }], next: null } };
async function main() {
  var done = await collectAudit(async function (before) {
    asked.push(before); return pages[before || ""];
  }, function (n) { seen.push(n); });
  var stuck = await collectAudit(async function () {
    return { entries: [{ id: 9 }], next: "same" };
  });
  var n = 0;
  var endless = await collectAudit(async function () {
    n++; return { entries: [{ id: n }], next: "c" + n };
  });
  var empty = await collectAudit(async function () { return { entries: [], next: null }; });
  console.log(JSON.stringify({ asked: asked, seen: seen,
    ids: done.entries.map(function (e) { return e.id; }), complete: done.complete,
    stuck: [stuck.entries.length, stuck.complete],
    endless: [endless.entries.length, endless.complete, n], empty: empty.entries.length }));
}
main();""")
    assert got["asked"] == [None, "c1", "c2"], "each page continues from the last one's cursor"
    assert got["ids"] == [3, 2, 1, 0] and got["complete"] is True
    assert got["seen"] == [2, 3, 4]
    assert got["stuck"] == [2, True], "a cursor that does not move ends the download"
    assert got["endless"][1] is False and got["endless"][0] == got["endless"][2], \
        "a log longer than the cap says it was cut short"
    assert got["empty"] == 0


# --- 0.15.0: review fixes for the role pages (each test runs the page's own JS in node) -------

def _front_script() -> str:
    """The front page as it ships: the shared helpers, the Support page, the role switch and
    the route that reads /shapes, with only the browser pieces stubbed."""
    return (_shared_helpers()
            + _between("  function appName(", "  function engineeringTiles(")
            + _between("  function engineeringTiles(", "  function renderEngineering(")
            + _ROLE_PAGE_STUBS + _role_section()
            + _support_section()
            + _between("  function noteOverview(", "  // A link is a pointer")
            + _between("  var viewSeq = 0;", "  function go(")
            + """
var current = "needs", currentShapeId = null, lastShapes = [], lastOverview = null;
var lastStatus = null, guideReady = null, viewEl = new Node("div");
var ct = new Node("span");
document.getElementById = function () { return ct; };
var paths = [], mounted = [], went = [], seen = {};
function skeleton() { return new Node("div"); }
function mountLoading() {}
function mount(n) { mounted.push(n); }
function renderStageNav() {}
function fail(e) { return el("p", { class: "err", text: String(e.message) }); }
function weeksChoice() { return 8; }
function go(id) { went.push(id); }
async function adminApi() { return {}; }
async function api(path) {
  paths.push(path);
  var r = routes[path];
  if (r === undefined) throw new Error("HTTP 404");
  if (r instanceof Error) throw r;
  return r;
}
function shape(id, title, apps, traces) {
  return { shape_id: id, plain_summary: title, representative_trace_id: traces[0],
           trace_ids: traces, occurrences: traces.length,
           apps: apps.map(function (a) { return { id: a }; }), fingerprint: {} };
}
var A = shape("sh_a", "Accounts page fails", ["accounts"], ["trc_a1", "trc_a2"]);
var B = shape("sh_b", "Search never answers", ["search"], ["trc_b1"]);
var C = shape("sh_c", "Checkout total is wrong", ["checkout"], ["trc_c1"]);
function overview(n) { return { headline: { need_you: n }, needs_you: [], leadership: {} }; }
var routes = {
  "/shapes": { shapes: [A, B, C], overview: overview(3) },
  "/shapes?app=accounts": { shapes: [A], overview: overview(1) },
  "/shapes?app=accounts&weeks=8": { shapes: [A], overview: overview(1) },
  "/session/trc_a1/status": { status: "received", updated_at: "2026-12-03T10:00:00Z" },
  "/session/trc_b1/status": { status: "in_progress", updated_at: "2026-12-03T10:00:00Z" },
  "/session/trc_c1/status": { status: "fixed", updated_at: "2026-12-03T10:00:00Z" }
};
for (var r in ROLE_PAGES) {
  if (r !== "support") ROLE_PAGES[r] = (function (name) {
    return function (ov, shapes) { seen[name] = shapes.length; return new Node("div"); };
  })(r);
}
async function run(role, app, keepWhole) {
  store.ss_role = role;
  if (app) store.ss_app = app; else delete store.ss_app;
  paths = []; mounted = []; seen = {}; went = [];
  lastShapes = []; lastOverview = null; ct._t = "";
  knownApps = Object.create(null);
  if (!keepWhole) sawWholeHost = false;
  await renderFrontPage();
  return { shapes: paths.filter(function (p) { return p.indexOf("/shapes") === 0; }),
           text: mounted.length && mounted[0] ? mounted[0].textContent : "",
           builders: seen, palette: lastShapes.length, count: ct.textContent };
}
""")


def test_support_and_security_ignore_a_remembered_app_filter(tmp_path):
    got = _run_node(tmp_path, _front_script() + """
async function main() {
  var out = {};
  out.support = await run("support", "accounts");
  out.security = await run("security", "accounts");
  console.log(JSON.stringify(out));
}
main();""")
    # Neither page has a chip to show or clear the filter, so neither reads with it.
    assert got["support"]["shapes"] == ["/shapes"]
    assert got["security"]["shapes"] == ["/shapes"]
    text = got["support"]["text"]
    for title in ("Accounts page fails", "Search never answers", "Checkout total is wrong"):
        assert title in text, "Support lists every recent report, whatever app was chosen"
    assert "All apps" not in text
    assert got["security"]["builders"]["security"] == 3
    # Both reads describe the whole host, so the palette is filled from them.
    assert got["support"]["palette"] == 3 and got["security"]["palette"] == 3


def test_a_remembered_filter_still_fills_the_sidebar_count_and_the_palette(tmp_path):
    got = _run_node(tmp_path, _front_script() + """
async function main() {
  var out = {};
  out.plain = await run("engineering", null);
  out.filtered = await run("engineering", "accounts");
  out.again = await run("engineering", "accounts", true);   // the whole host is already known
  out.leadership = await run("leadership", "accounts");
  lastOverview = overview(4);
  store.ss_role = "security"; out.count_security = needsCount();
  store.ss_role = "engineering"; out.count_engineering = needsCount();
  console.log(JSON.stringify(out));
}
main();""")
    plain, filtered = got["plain"], got["filtered"]
    assert plain["shapes"] == ["/shapes"] and plain["count"] == "3"
    # The list is one app's, and the count and the palette are the whole host's.
    assert filtered["shapes"] == ["/shapes?app=accounts", "/shapes"]
    assert filtered["builders"]["engineering"] == 1
    assert filtered["count"] == "3", "the sidebar count is not the filtered count"
    assert filtered["palette"] == 3, "Ctrl+K lists every failure, not one app's"
    assert got["again"]["shapes"] == ["/shapes?app=accounts"], "the whole host is read once"
    lead = got["leadership"]
    assert lead["shapes"] == ["/shapes?app=accounts&weeks=8", "/shapes"]
    assert lead["palette"] == 3 and lead["builders"]["leadership"] == 1
    # Under another role the entry is renamed, so it carries no Engineering number.
    assert lead["count"] == "" and got["count_security"] == ""
    assert got["count_engineering"] == "4"


def test_a_failed_filtered_read_offers_a_way_out(tmp_path):
    got = _run_node(tmp_path, _front_script() + """
async function main() {
  routes["/shapes?app=accounts"] = new Error("HTTP 500");
  var r = await run("engineering", "accounts");
  var btn = buttonNamed(mounted[0], "Show all apps");
  btn.onclick();
  var cleared = store.ss_app === "";
  var plain = await run("engineering", null);   // no filter: the error stands alone
  routes["/shapes"] = new Error("HTTP 503");
  var bare = await run("engineering", null);
  console.log(JSON.stringify({ text: r.text, cleared: cleared, went: went,
                               bare: bare.text,
                               bare_button: !!buttonNamed(mounted[0], "Show all apps") }));
}
main();""")
    assert "HTTP 500" in got["text"] and "Show all apps" in got["text"]
    assert got["cleared"] is True, "the button clears the remembered app"
    assert got["bare"] == "HTTP 503" and got["bare_button"] is False


def test_a_report_outside_the_failures_read_never_shows_a_summary_headline(tmp_path):
    got = _run_node(tmp_path, _front_script() + """
function sh(id, title, traces, n) {
  return { shape_id: id, plain_summary: title, trace_ids: traces, occurrences: n || traces.length };
}
var HEAD = "User-reported issue: HTTP 500 on /accounts/:id/transfer";
function status(s) { return { status: s, updated_at: "2026-12-03T10:00:00Z" }; }
async function look(ref, failures) {
  paths = [];
  var card = await lookupReport(ref, failures);
  return { text: card.textContent, paths: paths };
}
async function main() {
  routes = {
    "/session/t9/status": status("in_progress"),
    "/session/t9/summary": { summary: { headline: HEAD } },
    "/session/t1/status": status("received"), "/session/t5/status": status("received"),
    "/shapes?limit=1000": { shapes: [sh("w1", "Transfer fails", ["t9", "t10"])] }
  };
  var few = [sh("s1", "Accounts page fails", ["t1"])];                      // window not full
  var full = [sh("s1", "Accounts page fails", ["t1"]), sh("s2", "Search fails", ["t5"], 150),
              sh("big", "Filler", [], 49)];                                  // 200 reports read
  var out = {};
  out.few = await look("t9", few);
  out.wide = await look("t9", full);
  out.floor = await look("t5", full);
  out.zero = await look("t1", full);
  delete routes["/shapes?limit=1000"];
  out.none = await look("t9", full);
  console.log(JSON.stringify(out));
}
main();""")
    for key in ("few", "wide", "floor", "zero", "none"):
        text = got[key]["text"]
        assert "User-reported" not in text and "HTTP 500" not in text, \
            "a summary headline is never shown on Support"
        assert not any("/summary" in p for p in got[key]["paths"])
    # A window that was not full holds every fingerprinted report: nothing more to look up.
    assert "What happened" not in got["few"]["text"]
    assert got["few"]["paths"] == ["/session/t9/status"]
    # A full window gets one wider look, and the plain title comes from the failures list.
    assert got["wide"]["paths"] == ["/session/t9/status", "/shapes?limit=1000"]
    assert "What happened" in got["wide"]["text"] and "Transfer fails" in got["wide"]["text"]
    assert "1 more report" in got["wide"]["text"] and "At least" not in got["wide"]["text"]
    # A count inside a full window is a floor.
    assert "At least 149 more reports" in got["floor"]["text"]
    assert "No other reports found" in got["zero"]["text"]
    # Still in none of them, or the look failed: no title line at all.
    assert "What happened" not in got["none"]["text"] and "In progress" in got["none"]["text"]


def test_support_in_progress_sentence_claims_no_reproduction():
    section = _support_section()
    assert "We are working on this. We will confirm when the fix has been verified." in section
    assert not re.search(r"reproduc", section, re.I)


def test_the_app_filter_survives_ids_named_like_object_members(tmp_path):
    got = _run_node(tmp_path, _front_script() + """
store.ss_app = "constructor";
noteApps([{ apps: [{ id: "__proto__" }, { id: "toString", name: "To string" },
                   { id: "accounts" }] }]);
var labels = findAll(engineeringFilter(), function (n) { return n.tag === "button"; })
  .map(function (n) { return n.textContent; });
console.log(JSON.stringify({ labels: labels, keys: Object.keys(knownApps).sort() }));""")
    assert got["labels"][0] == "All apps"
    assert sorted(got["labels"][1:]) == sorted(
        ["__proto__", "To string", "accounts", "constructor"])
    assert got["keys"] == ["__proto__", "accounts", "toString"]


def test_back_to_engineering_moves_focus_to_the_engineering_button(tmp_path):
    got = _run_node(tmp_path, _front_script() + """
store.ss_role = "support";
var page = rolePending("support");
buttonNamed(page, "Back to Engineering").onclick();
console.log(JSON.stringify({ focus: pendingFocus, went: went, role: currentRole() }));""")
    assert got == {"focus": {"sel": ".rolebtn", "key": "engineering"}, "went": ["needs"],
                   "role": "engineering"}


def test_times_are_read_in_utc_and_a_future_time_is_not_ago(tmp_path):
    got = _run_node(tmp_path, "process.env.TZ = 'America/Los_Angeles';\n" + _shared_helpers() + """
function utc(iso) {
  return new Date(Date.parse(iso)).toLocaleDateString(undefined,
    { day: "numeric", month: "short", timeZone: "UTC" });
}
var late = "2026-07-20T02:24:00Z";   // still the 19th in Los Angeles
var out = { future: whenText("2099-01-01T00:00:00Z"), past: whenText("2020-01-01T00:00:00Z") };
DEMO = true;
out.demo = whenText(late);
out.since = sinceText(late);
out.expect = utc(late);
console.log(JSON.stringify(out));""")
    assert got["future"] == "", "a time that has not come yet is blank, never ' ago'"
    assert got["past"].endswith(" ago") and not got["past"].startswith(" ")
    assert got["demo"] == got["expect"] and got["since"] == "since " + got["expect"]


def test_counts_of_one_read_in_the_singular(tmp_path):
    got = _run_node(tmp_path, _shared_helpers()
                    + _between("// ---- Security ----", "// ---- Security page ----")
                    + _between("// ---- Leadership ----", "// ---- Leadership page ----")
                    + _between("function eraseCard(", "// A long log") + """
function label(tiles, key) { return tiles.filter(function (t) { return t.key === key; })[0].label; }
var one = { weeks: [{ start: "2026-11-02", proven: 1 }], covered_since: "2026-11-02T00:00:00Z",
            reports_fixed: 1, came_back: 1 };
var two = { weeks: [{ start: "2026-11-02", proven: 2 }], covered_since: "2026-11-02T00:00:00Z",
            reports_fixed: 2, came_back: 2 };
console.log(JSON.stringify({
  one: [label(leadershipTiles(one, {}), "proven"), label(leadershipTiles(one, {}), "fixed")],
  two: [label(leadershipTiles(two, {}), "proven"), label(leadershipTiles(two, {}), "fixed")],
  refused: [label(securityTiles({ scrub_refusals_7d: 1 }), "refused"),
            label(securityTiles({ scrub_refusals_7d: 0 }), "refused")],
  note: [1, 0, 2, null, undefined].map(function (n) {
    return singleIdentityNote({ distinct_users: n }) !== null;
  })
}));""")
    assert got["one"] == ["fix proven", "report whose bug was fixed"]
    assert got["two"] == ["fixes proven", "reports whose bug was fixed"]
    assert got["refused"] == ["report refused in the last 7 days",
                              "reports refused in the last 7 days"]
    # Only exactly one identity says so: an empty host holds reports from no one.
    assert got["note"] == [True, False, False, False, False]


def test_revoke_needs_a_deliberate_second_click_and_sends_one_request(tmp_path):
    section = _between("// ---- Security ----", "// ---- end of Security ----")
    assert "/by-user/" not in section and 'method: "DELETE"' not in section
    got = _run_node(tmp_path, _shared_helpers()
                    + _between("// ---- Security ----", "// ---- Security page ----")
                    + _between("function tokenRow(", "function tokensCard(") + """
var calls = [], fake = 1000;
Date.now = function () { return fake; };
async function adminApi(path, opts) {
  calls.push([path, opts && opts.method]);
  await Promise.resolve();
  if (path.indexOf("bad") >= 0) throw new Error("HTTP 500");
}
var note = new Node("p"), heading = new Node("h2");
function row(a) {
  var tr = tokenRow(a, note, heading);
  return findAll(tr, function (n) { return n.tag === "button"; })[0];
}
async function main() {
  var out = {};
  var btn = row({ id: "tok_1", name: "CI token", scope: "verify", revoked: false });
  // A double-click arms and confirms inside a moment: it must do neither twice, nor send.
  btn.onclick(); btn.onclick();
  out.after_double = [calls.length, btn.textContent];
  fake += 600;                              // a person reading "Confirm revoke", then confirming
  await Promise.all([btn.onclick(), btn.onclick(), btn.onclick()]);
  out.calls = calls.slice();
  out.done = [btn.textContent, btn.attrs["aria-label"], note.textContent, btn.disabled];
  var gone = row({ id: "tok_2", name: "Old", scope: "none", revoked: true });
  out.revoked = [gone.textContent, gone.attrs["aria-label"], gone.attrs.disabled];
  calls = [];
  var bad = row({ id: "bad_1", name: "Broken", scope: "repros", revoked: false });
  bad.onclick(); fake += 600; await bad.onclick();
  out.failed = [calls.length, bad.textContent, bad.disabled, note.textContent];
  console.log(JSON.stringify(out));
}
main();""")
    assert got["after_double"] == [0, "Confirm revoke"]
    assert got["calls"] == [["/agents/tok_1/revoke", "POST"]], "one request, however many clicks"
    assert got["done"] == ["Revoked", "CI token is revoked", "CI token is revoked.", True]
    assert got["revoked"] == ["Revoked", "Old is revoked", "disabled"]
    assert got["failed"] == [1, "Revoke", False, "Couldn't revoke Broken. Try again."]


def test_a_failed_audit_download_keeps_what_was_read_and_can_carry_on(tmp_path):
    section = _between("// ---- Security ----", "// ---- end of Security ----")
    assert "async function collectAudit(readPage, onPage, resume)" in section
    got = _run_node(tmp_path, _shared_helpers()
                    + _between("// ---- Security ----", "// ---- Security page ----")
                    + _between("// A long log goes to a file", "async function renderSecurity(")
                    + """
function copyBtn(get, label) { return el("button", { text: label }); }
var routes = {}, flaky = 1;
async function api(path) {
  var r = routes[path];
  if (typeof r === "function") r = r();
  if (r === undefined) throw new Error("HTTP 404");
  return r;
}
async function main() {
  var out = {};
  var asked = [];
  var part = await collectAudit(async function (before) {
    asked.push(before);
    if (before === "c2") throw new Error("HTTP 500");
    return before === null ? { entries: [{ id: 3 }, { id: 2 }], next: "c1" }
         : before === "c1" ? { entries: [{ id: 1 }], next: "c2" } : { entries: [], next: null };
  });
  out.part = [part.entries.length, part.complete, part.failed, part.next];
  var rest = await collectAudit(async function (before) {
    asked.push(before); return { entries: [{ id: 0 }], next: null };
  }, null, { entries: part.entries, before: part.next });
  out.rest = [rest.entries.map(function (e) { return e.id; }), rest.complete, rest.failed];
  out.asked = asked;

  // The card: page 2 fails once, then works.
  routes["/audit?limit=500"] = { entries: [{ id: 3 }, { id: 2 }], next: "c1" };
  routes["/audit?limit=500&before=c1"] = function () {
    if (flaky-- > 0) throw new Error("HTTP 500");
    return { entries: [{ id: 1 }], next: null };
  };
  var card = auditCard();
  await buttonNamed(card, "Download the audit log").onclick();
  var RETRY = "Read on from where it stopped";
  out.partial = { text: card.textContent, retry: !!buttonNamed(card, RETRY) };
  await buttonNamed(card, RETRY).onclick();
  out.finished = { text: card.textContent, retry: !!buttonNamed(card, RETRY) };

  // Nothing read at all: the old message, no JSON.
  routes["/audit?limit=500"] = function () { throw new Error("HTTP 500"); };
  var empty = auditCard();
  await buttonNamed(empty, "Download the audit log").onclick();
  out.empty = { text: empty.textContent,
                pre: findAll(empty, function (n) { return n.tag === "pre"; }).length };

  // A long log shows its first lines only, and can be saved whole.
  var many = [];
  for (var i = 0; i < 300; i++) many.push({ id: i });
  routes["/audit?limit=500"] = { entries: many, next: null };
  var big = auditCard();
  await buttonNamed(big, "Download the audit log").onclick();
  var code = findAll(big, function (n) { return n.tag === "code"; })[0];
  out.big = { lines: code.textContent.split("\\n").length, text: big.textContent,
              save: !!buttonNamed(big, "Save as a file") };
  console.log(JSON.stringify(out));
}
main();""")
    assert got["part"] == [3, False, True, "c2"], "what was read stays, with the cursor to retry"
    assert got["rest"] == [[3, 2, 1, 0], True, False] and got["asked"][-1] == "c2"
    partial = got["partial"]
    assert "partial" in partial["text"] and "2 entries" in partial["text"]
    assert '"id": 3' in partial["text"] and partial["retry"] is True
    finished = got["finished"]
    assert "3 entries, newest first." in finished["text"] and "partial" not in finished["text"]
    assert '"id": 1' in finished["text"] and finished["retry"] is False
    assert "Couldn't read the audit log" in got["empty"]["text"] and got["empty"]["pre"] == 0
    assert got["big"]["lines"] == 400 and got["big"]["save"] is True
    assert "Showing the first 400 of 902 lines" in got["big"]["text"]


# --- the newest navigation wins: a slow earlier render never mounts over a newer page -------
#
# CI flake (governance-editor.spec.ts, "strict profile ..."): the test clicked Governance on a
# cold load, the GET /admin/config/scrub answered, and "Scrub policy" never appeared. The page
# it had just left was still loading; its read answered after Governance had mounted, and it
# mounted over it (the sidebar and the crumbs still said Governance). This runs the console's
# own router, mount and page renders in node, with the reads held and answered in the order
# that lost the page.

_NAV_RACE_HARNESS = """
Node.prototype.hasAttribute = function (k) {
  return Object.prototype.hasOwnProperty.call(this.attrs, k);
};
var token = "t", lastOverview = {}, lastStatus = null, guideReady = null, lastShapes = [];
var ciToken = null, selectedRow = -1, rowShapes = [];
var pageShape = null, pageTrace = null, pageNext = null, selectTab = null;
var viewEl = new Node("main");
function setHash() {}
function renderNav() {}
function syncChrome() {}
function renderCrumbs() {}
function routeLabel(r) { return r.label; }
function loadStatus() {}
function renderGate() {}
function attachGuide() {}
function renderStageNav() {}
function noteOverview() {}
function skeleton() { return el("div", { class: "skeleton" }); }
function spinner(t) { return el("p", { text: t }); }
function fail(e) { return el("p", { class: "err", text: String(e.message) }); }
function firstScreen() { return el("h1", { text: "FIRST SCREEN" }); }
function jsonPut(b) { return { method: "PUT", body: JSON.stringify(b) }; }
function jsonPost(b) { return { method: "POST", body: JSON.stringify(b) }; }
async function renderFrontPage() {}
async function renderSetup() {}
async function renderAgents() {}

// Every read waits until the test answers it, so the order of answers is the test's to pick.
var waiting = [];
function held(path) {
  return new Promise(function (resolve, reject) {
    waiting.push({ path: path, resolve: resolve, reject: reject });
  });
}
function api(path) { return held("api " + path); }
function adminApi(path) { return held("admin " + path); }
function settle() { return new Promise(function (r) { setTimeout(r, 0); }); }
async function answer(path, value) {
  for (var i = 0; i < waiting.length; i++) {
    if (waiting[i].path === path) {
      var w = waiting.splice(i, 1)[0];
      if (value instanceof Error) w.reject(value); else w.resolve(value);
      await settle();
      return;
    }
  }
  throw new Error("nothing is waiting on " + path + "; waiting: " +
                  JSON.stringify(waiting.map(function (w) { return w.path; })));
}
function onScreen() { return viewEl.textContent; }

async function governanceReads() {
  await answer("admin /config/scrub", { strict_schema: false, extra_redactions: [] });
  await answer("api /audit?limit=200", { entries: [] });
}
async function trendsReads(shapes) {
  await answer("api /shapes", shapes instanceof Error ? shapes : { shapes: [], overview: {} });
  if (!(shapes instanceof Error)) await answer("admin /status", {});
}

async function main() {
  var out = {};

  // The flake: Trends (or Failures) is still loading when the person opens Governance, and
  // its answer comes back after Governance is on screen.
  go("trends"); go("governance");
  await governanceReads();
  out.governance_first = onScreen();
  await trendsReads();
  out.after_late_trends = onScreen();
  waiting = [];

  go("board"); go("governance");
  await governanceReads();
  await answer("api /shapes", { shapes: [], overview: {} });
  await answer("admin /status", {});
  out.after_late_board = onScreen();
  waiting = [];

  // An earlier page whose read fails must not put its error over the newer page either.
  go("trends"); go("governance");
  await governanceReads();
  await trendsReads(new Error("HTTP 500 on /shapes"));
  out.after_late_failure = onScreen();
  waiting = [];

  // The other way round: Governance is slow, the person moves on to Trends.
  go("governance"); go("trends");
  await trendsReads();
  await governanceReads();
  out.after_late_governance = onScreen();
  waiting = [];

  // A re-render started for a page the person has left (Save answers after they moved on)
  // neither mounts nor stops the page they are on from mounting.
  go("trends");
  renderGovernance();
  await trendsReads();
  await governanceReads();
  out.left_page_rerender = onScreen();
  waiting = [];

  go("trends");
  renderGovernance();
  await governanceReads();
  await trendsReads();
  out.left_page_rerender_first = onScreen();
  waiting = [];

  // And a lone navigation still draws its page.
  go("governance");
  await governanceReads();
  out.alone = onScreen();

  console.log(JSON.stringify(out));
}
main().catch(function (e) { console.error(e.stack || e); process.exit(1); });
"""


def test_a_slow_earlier_render_never_mounts_over_a_newer_page(tmp_path):
    script = (_between("  function el(", "  function svg(")
              + _between("  function clear(", "  function esc(")
              + _between("  function box(", "  function kvTable(")
              + _between("  var ROUTES = [", "  var lastShapes = [];")
              + _between("  var currentShapeId = null;", "  // ---- token gate")
              + _between("  async function renderOverview(", '  // "/accounts/:id/transfer"')
              + _between("  async function renderBoard(", "  // ---- guide, next action")
              + _between("  // ---- governance ----", "  // ---- URL state")
              + _NAV_RACE_HARNESS)
    got = _run_node(tmp_path, script)
    assert "Scrub policy" in got["governance_first"]
    for case in ("after_late_trends", "after_late_board", "after_late_failure"):
        assert "Scrub policy" in got[case], f"{case}: the earlier page mounted over Governance"
        assert "FIRST SCREEN" not in got[case] and "HTTP 500" not in got[case], case
    assert "FIRST SCREEN" in got["after_late_governance"], \
        "Governance answered late and replaced Trends"
    assert "Scrub policy" not in got["after_late_governance"]
    assert "FIRST SCREEN" in got["left_page_rerender"], \
        "a re-render for a page already left took over the screen"
    assert "FIRST SCREEN" in got["left_page_rerender_first"], \
        "a re-render for a page already left kept the current page from drawing"
    assert "Scrub policy" in got["alone"]


def test_every_mount_carries_its_renders_ticket():
    """The static half of the rule above: mount() and mountLoading() take the ticket of the
    render that calls them, so a page added later cannot skip the check by accident."""
    calls = re.findall(r"\bmount(?:Loading)?\(", DASHBOARD_HTML)
    assert calls, "no mount calls found"
    for m in re.finditer(r"\b(mount(?:Loading)?)\(", DASHBOARD_HTML):
        line_start = DASHBOARD_HTML.rfind("\n", 0, m.start()) + 1
        if (DASHBOARD_HTML[m.start() - 9:m.start()] == "function "
                or "//" in DASHBOARD_HTML[line_start:m.start()]):
            continue   # the definitions, and prose in comments
        depth, i = 0, m.end() - 1
        while True:
            ch = DASHBOARD_HTML[i]
            depth += ch == "("
            depth -= ch == ")"
            if depth == 0:
                break
            i += 1
        call = DASHBOARD_HTML[m.start():i + 1]
        assert re.search(r",\s*(ticket|viewTicket\(\))\)$", call), \
            f"mount without its ticket: {call[:120]!r}"
    # Every page render takes its ticket for the route it draws.
    for fn, route in (("renderFrontPage", "needs"), ("renderBoard", "board"),
                      ("renderOverview", "trends"), ("renderSetup", "setup"),
                      ("renderAgents", "agents"), ("renderGovernance", "governance"),
                      ("openShape", "board")):
        body = _between(f"async function {fn}(", "\n  }\n")
        assert f'viewTicket("{route}")' in body, fn


# --- the last console pass before 0.15.0 ------------------------------------------------------

def test_the_hosted_sample_does_not_claim_an_audit_it_does_not_keep(tmp_path):
    section = _between("// ---- Security ----", "// ---- end of Security ----")
    got = _run_node(tmp_path, _shared_helpers()
                    + _between("// ---- Security ----", "// ---- Security page ----") + """
var out = { live: securityCopy() };
DEMO = true;
out.sample = securityCopy();
console.log(JSON.stringify(out));""")
    live, sample = got["live"], got["sample"]
    assert live["sub"] == ("For security and compliance. "
                           "Every line here is read from the running host.")
    assert "Reading the log is recorded in it too." in live["note"]
    assert sample["sub"] == ("For security and compliance. "
                             "Recorded example: every line comes from the recorded host.")
    assert "recorded in it" not in sample["note"], "the sample keeps no audit"
    assert sample["note"].startswith("Every read and change of evidence")
    # Both lines are built from the one function, never typed again beside it.
    assert section.count("securityCopy()") >= 2
    assert "Reading the log is recorded in it too." not in section.replace(
        'DEMO ? "" : " Reading the log is recorded in it too."', "")


def test_a_token_name_already_taken_gets_a_plain_message(tmp_path):
    got = _run_node(tmp_path, """
var token = "t", API = "/api", ADMIN = "/admin";
function hdr() { return {}; }
var answer = { ok: false, status: 409, detail: "an active agent already has this name" };
function fetch() {
  return Promise.resolve({ ok: answer.ok, status: answer.status,
                           json: function () {
                             return Promise.resolve({ detail: answer.detail });
                           } });
}
""" + _between("  async function req(", "  function jsonPost(")
        + _between("  async function callHost(", "  function saveBlob(") + """
async function caught(fn) { try { await fn(); return null; } catch (e) { return e; } }
function said(e) { e = registerError(e); return e && e.message ? e.message : String(e); }
async function main() {
  var out = {};
  out.admin = said(await caught(function () { return adminApi("/agents"); }));
  out.setup = said(await caught(function () { return callHost("/admin", "/agents"); }));
  answer = { ok: false, status: 500, detail: "boom" };
  out.other = said(await caught(function () { return callHost("/admin", "/agents"); }));
  out.admin_other = said(await caught(function () { return adminApi("/agents"); }));
  out.plain = said(new Error("offline"));
  console.log(JSON.stringify(out));
}
main();""")
    message = "A token with that name already exists. Pick another name or revoke the old one."
    assert got["admin"] == message and got["setup"] == message
    assert got["other"] == "boom", "any other refusal keeps the host's own reason"
    assert got["admin_other"] == "HTTP 500 on /agents"
    assert got["plain"] == "offline"
    # Both places that issue a token say it: the Setup page's CI token and agent connections.
    html = DASHBOARD_HTML
    ci = html[html.index('callHost(ADMIN, "/agents"'):]
    assert "registerError(e)" in ci[:600]
    issue = html[html.index('adminApi("/agents", jsonPost('):]
    assert "registerError(e)" in issue[:400]


def test_the_front_page_entry_is_not_a_second_copy_of_the_role_name(tmp_path):
    got = _run_node(tmp_path, """
var role = "engineering";
function currentRole() { return role; }
""" + _between("  function routeLabel(", "  function rolePending(") + """
var needs = { id: "needs", label: "Needs you" }, trends = { id: "trends", label: "Trends" };
var out = {};
["engineering", "support", "security", "leadership"].forEach(function (r) {
  role = r; out[r] = [routeLabel(needs), routeLabel(trends)];
});
console.log(JSON.stringify(out));""")
    assert got["engineering"] == ["Needs you", "Trends"]
    for role in ("support", "security", "leadership"):
        assert got[role] == ["Front page", "Trends"], role


def test_a_report_seconds_old_reads_just_now(tmp_path):
    got = _run_node(tmp_path, _shared_helpers() + """
var now = Date.parse("2026-12-03T12:00:00Z");
function at(secs) { return new Date(now - secs * 1000).toISOString(); }
console.log(JSON.stringify([
  whenText(at(0), now), whenText(at(10), now), whenText(at(59), now), whenText(at(60), now),
  whenText(at(150), now), whenText(at(3 * 3600), now), whenText(at(-30), now)]));""")
    assert got == ["just now", "just now", "just now", "1 min ago", "2 min ago", "3 h ago", ""]


def test_the_hosted_sample_leadership_opens_on_four_weeks(tmp_path):
    got = _run_node(tmp_path, _shared_helpers()
                    + _between("// ---- Leadership ----", "// ---- Leadership page ----") + """
var out = { host: weeksChoice() };
DEMO = true;
out.sample = weeksChoice();
setPref("weeks", "12");
out.chosen = weeksChoice();
console.log(JSON.stringify(out));""")
    assert got == {"host": 8, "sample": 4, "chosen": 12}


def test_support_scrolls_its_answer_to_the_top_of_the_screen(tmp_path):
    got = _run_node(tmp_path, _shared_helpers()
                    + _between("// ---- Support ----", "// ---- Support page ----")
                    + _between("// ---- Support page ----", "// ---- end of Support ----") + """
var scrolled = [];
var calls = [];
function roleBar() { return el("div", {}); }
function foldGuideForAnswer() { calls.push("fold"); }
Node.prototype.scrollIntoView = function (o) { calls.push("scroll"); scrolled.push(o); };
function api() { return Promise.resolve({}); }
async function lookupReport() { return el("p", { text: "found" }); }
async function main() {
  var page = await renderSupport({}, []);
  var form = findAll(page, function (n) { return n.tag === "form"; })[0];
  var input = findAll(page, function (n) { return n.tag === "input"; })[0];
  input.value = "trc_1";
  form.onsubmit({ preventDefault: function () {} });
  await new Promise(function (r) { setTimeout(r, 20); });
  console.log(JSON.stringify({ scrolled: scrolled, calls: calls }));
}
main();""")
    assert got["scrolled"] == [{"block": "start"}]
    # The guide folds first, so the scroll lands where the answer is no longer covered.
    assert got["calls"] == ["fold", "scroll"]


def _guide_fold(tmp_path, wide: bool, mode: str) -> dict:
    return _run_node(tmp_path, _between("  // Folded for this page only", "  function guideSteps")
                     + """
var attached = 0;
var savedMode = %s;
function guideMode() { return savedMode; }
function attachGuide() { attached++; }
var window = { matchMedia: function (q) {
  return { matches: q === "(max-width: 900px)" && !%s };
} };
var before = shownGuideMode();
foldGuideForAnswer();
var after = shownGuideMode();
foldGuideForAnswer();          // a second answer on the same page changes nothing more
var twice = attached;
guideFolded = false;           // what mount() does for the next page
console.log(JSON.stringify({ before: before, after: after, attached: twice,
                             nextPage: shownGuideMode() }));""" % (
        '"' + mode + '"', "true" if wide else "false"))


def test_an_answer_on_a_phone_folds_the_open_guide_for_that_page_only(tmp_path):
    got = _guide_fold(tmp_path, wide=False, mode="open")
    assert got == {"before": "open", "after": "min", "attached": 1, "nextPage": "open"}


def test_the_guide_stays_as_it_was_on_a_wide_screen_or_when_already_folded(tmp_path):
    assert _guide_fold(tmp_path, wide=True, mode="open") == {
        "before": "open", "after": "open", "attached": 0, "nextPage": "open"}
    for mode in ("min", "closed"):
        assert _guide_fold(tmp_path, wide=False, mode=mode) == {
            "before": mode, "after": mode, "attached": 0, "nextPage": mode}


def test_folding_for_an_answer_never_changes_the_saved_guide_choice():
    fold = _between("  function foldGuideForAnswer()", "  function guideSteps")
    assert "setGuideMode" not in fold and "setPref" not in fold
    # Show clears the fold, and a new page mounts unfolded.
    assert "guideFolded = false;\n    setGuideMode(\"open\");" in _between(
        "  function reopenGuide()", "  }")
    mount = _between("  function mount(node, ticket)", "  function mountLoading")
    assert "guideFolded = false;" in mount


def test_row_meta_text_stays_readable_on_a_hovered_row():
    css = _between(".ny-meta {", "}")
    assert "color:var(--muted)" in css


def test_a_failure_row_reflows_on_the_list_width_not_the_window():
    # Beside the sidebar and an open guide, a 1000px window leaves the list about 360px; the
    # row must stack there instead of squeezing its title to a word per line.
    assert "container-type:inline-size" in _between(".ny-rows {", "}")
    narrow = _between("@container (max-width: 680px) {", "\n  }\n")
    assert ".ny-row { grid-template-columns:minmax(0,1fr) auto;" in narrow
    assert ".ny-main, .ny-fix { grid-column:1 / -1; }" in narrow
