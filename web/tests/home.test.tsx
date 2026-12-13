import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import Home from "@/app/page";
import { ConsolePicture } from "@/components/console-picture";
import { AGENT_PROMPT } from "@/components/agents-section";
import { COPY_FAILED } from "@/components/command-line";
import {
  AGENT_CONNECT,
  DEMO_PREREQS,
  DEMO_SINCE,
  DEMO_SINCE_NOTE,
  DEMO_START,
} from "@/lib/quickstart-commands";
import { BYO_ROUTES, ROLE_PAGES } from "@/lib/roles";
import { GITHUB_URL } from "@/lib/links";
import { BENCHMARK, REFEREE_RUNS, REFEREE_SOURCE } from "@/lib/proof";
import {
  CARDS,
  CONSOLE_TITLE,
  FACTS,
  FIX,
  LIFECYCLE,
  NOTES,
  STATUS,
} from "@/lib/console-sample";

// The home page has one job: get a developer to run the guided demo. Everything it shows
// is checked here against the file it came from, so the page cannot drift from the README,
// the benchmark, or the console it pictures.

const REPO = join(process.cwd(), "..");
const read = (rel: string) => readFileSync(join(REPO, rel), "utf8");

beforeAll(() => {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  }));
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
      takeRecords() {
        return [];
      }
    },
  );
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("the hero leads with the README's demo command", () => {
  it("shows the same command the README and quickstart document", () => {
    render(<Home />);
    expect(read("README.md")).toContain(DEMO_START);
    const hero = document.getElementById("top")!;
    const commands = [...hero.querySelectorAll("code")].map((c) => c.textContent);
    expect(commands).toContain("$" + DEMO_START);
    expect(within(hero).getByRole("button", { name: `Copy command: ${DEMO_START}` })).toBeTruthy();
  });

  it("states the prerequisites as the README and quickstart do: Node 20+, git and uv", () => {
    render(<Home />);
    expect(DEMO_PREREQS).toBe("Needs Node 20+, git and uv.");
    expect(screen.getByTestId("demo-prereqs").textContent).toContain(DEMO_PREREQS);
    // The README's demo heading names the same three tools.
    expect(read("README.md")).toMatch(/^### Watch it fix a bug, start to finish \(Node 20\+, Git and uv\)$/m);
    const quickstart = readFileSync(join(process.cwd(), "src/app/quickstart/page.tsx"), "utf8");
    expect(quickstart).toContain("${DEMO_PREREQS}");
  });

  it("claims a few minutes, not a number the console's own estimate contradicts", () => {
    render(<Home />);
    const line = screen.getByTestId("demo-prereqs").textContent ?? "";
    expect(line).toContain("A few minutes on your machine");
    expect(line).not.toMatch(/\b(five|5) minutes\b/i);
  });

  it("says the copy failed, to the eye and to a screen reader, when the clipboard refuses", async () => {
    const writeText = vi.fn().mockRejectedValue(new Error("denied"));
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    render(<Home />);
    const hero = document.getElementById("top")!;
    await act(async () => {
      fireEvent.click(within(hero).getByRole("button", { name: `Copy command: ${DEMO_START}` }));
    });
    expect(within(hero).getByRole("button", { name: COPY_FAILED })).toBeTruthy();
    expect(within(hero).getByText(COPY_FAILED, { selector: "[aria-live]" })).toBeTruthy();
  });

  it("hides Watch the demo run under reduced motion, since the picture is already complete", () => {
    render(<Home />);
    expect(screen.getByRole("button", { name: "Watch the demo run" }).className).toContain(
      "motion-reduce:hidden",
    );
  });

  it("says the typed amount in the demo's test is a test value, not a captured one", () => {
    render(<Home />);
    expect(screen.getByText(/25\.005 is a test value the demo sets/)).toBeTruthy();
    const demo = read("service/stepstitch_service/host/demo_mode.py");
    expect(demo).toContain('"input_values": {"by_type": {"number": "25.005"}}');
  });

  it("has a keyboard-reachable Watch the demo run button and a How it works link", () => {
    render(<Home />);
    expect(screen.getByRole("button", { name: "Watch the demo run" })).toBeTruthy();
    expect(screen.getAllByRole("link", { name: "How it works" })[0].getAttribute("href")).toBe("#how");
    expect(document.getElementById("how")).not.toBeNull();
  });

  it("keeps the page to seven sections or fewer", () => {
    const { container } = render(<Home />);
    const sections = container.querySelectorAll("main > section");
    expect(sections.length).toBeGreaterThan(3);
    expect(sections.length).toBeLessThanOrEqual(7);
  });
});

describe("the proof numbers equal docs/benchmark-sdk-overhead.md", () => {
  const doc = read(BENCHMARK.doc);

  it("matches the result heading: date, versions and run count", () => {
    expect(doc).toContain(
      `## Result (${BENCHMARK.date}, StepStitch ${BENCHMARK.stepstitchVersion} vs rrweb ${BENCHMARK.rrwebVersion},`,
    );
    expect(doc).toContain(`median of ${BENCHMARK.runs} runs)`);
  });

  it("matches the script-time and capture rows", () => {
    expect(doc).toContain(
      `| Script time | **${BENCHMARK.scriptTime.stepstitch}** | ${BENCHMARK.scriptTime.rrweb} |`,
    );
    expect(doc).toContain(
      `| Capture held in memory | **${BENCHMARK.capture.stepstitch}** | ${BENCHMARK.capture.rrweb} |`,
    );
  });

  it("states the referee's run count as the runner defines it", () => {
    expect(read(REFEREE_SOURCE.path)).toMatch(new RegExp(`^REFEREE_RUNS = ${REFEREE_RUNS}$`, "m"));
    for (const t of REFEREE_SOURCE.tests) expect(read(t).length).toBeGreaterThan(0);
  });

  it("renders those numbers and names the document as the source", () => {
    render(<Home />);
    const numbers = screen.getAllByTestId("proof-number").map((n) => n.textContent ?? "");
    expect(numbers).toHaveLength(4);
    expect(numbers[0]).toContain(`At least ${REFEREE_RUNS}`);
    expect(numbers[0]).toContain("every one must fail");
    expect(numbers[0]).toContain("A dead app never counts as a bug.");
    expect(numbers[1]).toContain(BENCHMARK.scriptTime.stepstitch);
    expect(numbers[1]).toContain(BENCHMARK.scriptTime.rrweb);
    expect(numbers[2]).toContain(BENCHMARK.capture.stepstitch);
    expect(numbers[2]).toContain(BENCHMARK.capture.rrweb);
    expect(screen.getByRole("link", { name: BENCHMARK.doc })).toBeTruthy();
  });
});

describe("the console picture says what the console says", () => {
  const dashboard = read("service/stepstitch_service/host/dashboard.py");

  it("titles the demo's failure the way humanize.plain_summary does", () => {
    const demo = read("service/stepstitch_service/host/demo_mode.py");
    const humanize = read("service/stepstitch_service/humanize.py");
    // route /accounts/:id/transfer -> "Transfer"; [data-testid=send] -> "Send"; 500 -> errored.
    expect(demo).toContain('_ROUTE = "/accounts/:id/transfer"');
    expect(demo).toContain('_SEND = "[data-testid=send]"');
    expect(demo).toContain('"status": 500');
    expect(humanize).toContain('return "the server errored"');
    expect(humanize).toContain('return f"{page}: {phrase} after {action}"');
    expect(CONSOLE_TITLE).toBe("Transfer: the server errored after Send");
  });

  it("uses the console's own stage words, facts and card labels", () => {
    expect(dashboard).toContain('var LIFECYCLE = [["reported", "Reported"]');
    expect(dashboard).toContain('draft: "Test written"');
    expect(dashboard).toContain('reproduced: "Fails as reported"');
    expect(dashboard).toContain('confirmed_fixed: "Fix verified"');
    expect(LIFECYCLE).toEqual(["Reported", "Test written", "Fails as reported", "Fix verified"]);
    expect(dashboard).toContain('VOCAB.draft + ", not run yet"');
    expect(STATUS.written).toBe("Test written, not run yet");
    for (const text of [
      FACTS[0],
      CARDS.before.label,
      CARDS.before.caption,
      CARDS.after.label,
      CARDS.after.caption,
      CARDS.hidden.label,
      CARDS.hidden.caption,
      CARDS.notRunYet,
      `"${CARDS.hiddenNotRun}"`,
      NOTES.written,
      NOTES.failingPending,
      NOTES.fixedPending,
    ]) {
      expect(dashboard, text).toContain(text);
    }
  });

  it("shows the demo's real fix, line for line", () => {
    const patch = read("service/stepstitch_service/host/demo_bank/fix.patch");
    expect(patch).toContain(`--- a/${FIX.file}`);
    expect(patch).toContain(` ${FIX.context}`);
    expect(patch).toContain(`-${FIX.removed}`);
    expect(patch).toContain(`+${FIX.added}`);
    expect(read("service/stepstitch_service/host/demo_bank/repo.py")).toContain(
      `FIX_MESSAGE = "${FIX.message}"`,
    );
  });

  it("starts on the finished page: failed 5 of 5, passed 5 of 5, hidden check passed", () => {
    const { container } = render(<ConsolePicture runId={0} />);
    expect(screen.getByText(CONSOLE_TITLE)).toBeTruthy();
    expect(screen.getByTestId("console-status").textContent).toBe(STATUS.fixed);
    expect(screen.getAllByText(`Failed ${REFEREE_RUNS} of ${REFEREE_RUNS}`).length).toBeGreaterThan(0);
    expect(screen.getAllByText(`Passed ${REFEREE_RUNS} of ${REFEREE_RUNS}`).length).toBeGreaterThan(0);
    expect(screen.getByText(CARDS.hiddenPassed)).toBeTruthy();
    expect(container.textContent).toContain(`+${FIX.added}`);
    expect(container.textContent).toContain(`-${FIX.removed}`);
  });

  it("Watch the demo run replays the strip: written, then failing, then verified", () => {
    vi.useFakeTimers();
    render(<Home />);
    const status = () => screen.getByTestId("console-status").textContent;
    fireEvent.click(screen.getByRole("button", { name: "Watch the demo run" }));
    expect(status()).toBe(STATUS.written);
    act(() => {
      vi.advanceTimersByTime(3200);
    });
    expect(status()).toBe(STATUS.failing);
    act(() => {
      vi.advanceTimersByTime(4000);
    });
    expect(status()).toBe(STATUS.fixed);
    expect(screen.getByRole("button", { name: "Watch it again" })).toBeTruthy();
  });

  it("under reduced motion, the picture stays on the finished page", async () => {
    // motion reads the system preference once per process, so stand its hook in directly
    // and load a fresh copy of the page that uses it.
    vi.resetModules();
    vi.doMock("motion/react", async (original) => ({
      ...(await original<typeof import("motion/react")>()),
      useReducedMotion: () => true,
    }));
    const { default: FreshHome } = await import("@/app/page");
    vi.doUnmock("motion/react");
    vi.useFakeTimers();
    render(<FreshHome />);
    fireEvent.click(screen.getByRole("button", { name: "Watch the demo run" }));
    expect(screen.getByTestId("console-status").textContent).toBe(STATUS.fixed);
    act(() => {
      vi.advanceTimersByTime(500);
    });
    expect(screen.getByTestId("console-status").textContent).toBe(STATUS.fixed);
  });
});

describe("the agents section", () => {
  it("shows the documented connect command and a prompt that forbids editing the test", () => {
    render(<Home />);
    expect(read("README.md")).toContain(AGENT_CONNECT);
    const agents = document.getElementById("agents")!;
    expect([...agents.querySelectorAll("code")].map((c) => c.textContent)).toContain(
      "$" + AGENT_CONNECT,
    );
    expect(AGENT_PROMPT).toContain(CONSOLE_TITLE);
    expect(AGENT_PROMPT).toContain("Do not edit the test.");
    expect(screen.getByRole("button", { name: "Copy this prompt for your agent" })).toBeTruthy();
    expect(
      screen.getByText(
        "The token connect gives an agent can read evidence. It can never record a verdict.",
      ),
    ).toBeTruthy();
  });

  it("links the reviewer card to the reviewer page", () => {
    render(<Home />);
    expect(
      screen.getByRole("link", { name: /Open the reviewer page/ }).getAttribute("href"),
    ).toBe("/security");
  });
});

describe("the run strip shows the proof in the first screen", () => {
  it("starts on the finished run: five failing marks, then five passing marks", () => {
    render(<Home />);
    const strip = screen.getByTestId("run-strip");
    // The strip sits in the hero, before the command, so a phone sees it without scrolling.
    const hero = document.getElementById("top")!;
    expect(hero.contains(strip)).toBe(true);
    const command = within(hero).getByRole("button", { name: `Copy command: ${DEMO_START}` });
    expect(strip.compareDocumentPosition(command) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(strip.querySelectorAll('[data-mark="fail"]')).toHaveLength(REFEREE_RUNS);
    expect(strip.querySelectorAll('[data-mark="pass"]')).toHaveLength(REFEREE_RUNS);
    expect(screen.getByTestId("strip-before").textContent).toBe(`Failed ${REFEREE_RUNS} of ${REFEREE_RUNS}`);
    expect(screen.getByTestId("strip-after").textContent).toBe(`Passed ${REFEREE_RUNS} of ${REFEREE_RUNS}`);
  });

  it("replays with the console picture, as one run: empty, then red, then green", () => {
    vi.useFakeTimers();
    render(<Home />);
    const strip = screen.getByTestId("run-strip");
    fireEvent.click(screen.getByRole("button", { name: "Watch the demo run" }));
    expect(strip.querySelectorAll('[data-mark="pending"]')).toHaveLength(REFEREE_RUNS * 2);
    expect(screen.getByTestId("strip-before").textContent).toBe(CARDS.notRunYet);
    act(() => {
      vi.advanceTimersByTime(3200);
    });
    expect(screen.getByTestId("strip-before").textContent).toBe(`Failed ${REFEREE_RUNS} of ${REFEREE_RUNS}`);
    expect(screen.getByTestId("console-status").textContent).toBe(STATUS.failing);
    act(() => {
      vi.advanceTimersByTime(4000);
    });
    expect(strip.querySelectorAll('[data-mark="pass"]')).toHaveLength(REFEREE_RUNS);
    expect(screen.getByTestId("console-status").textContent).toBe(STATUS.fixed);
  });

  it("marks the demo command as 0.15.0 or later, on the home page and the quickstart", () => {
    render(<Home />);
    expect(DEMO_SINCE).toBe("0.15.0");
    expect(screen.getByTestId("demo-since").textContent).toBe(DEMO_SINCE_NOTE);
    expect(DEMO_SINCE_NOTE).toContain("0.15.0 or later");
    const quickstart = readFileSync(join(process.cwd(), "src/app/quickstart/page.tsx"), "utf8");
    expect(quickstart).toContain("${DEMO_SINCE_NOTE}");
  });
});

describe("the rest of the team", () => {
  it("shows the three role pages with the console's own titles", () => {
    render(<Home />);
    const titles = screen.getAllByTestId("role-page").map((li) => li.querySelector("h3")?.textContent);
    expect(titles).toEqual([
      "Where is this customer's report?",
      "What StepStitch holds, and who can reach it",
      "Are customer bugs getting fixed, and can we prove it?",
    ]);
    expect(ROLE_PAGES.map((r) => r.role)).toEqual(["Support", "Security", "Leadership"]);
    // A role is a front page, not an access level: the copy must not promise access control.
    const teams = document.getElementById("teams")!.textContent ?? "";
    expect(teams).toContain("not what anyone can see");
    expect(teams).not.toMatch(/role-based access|RBAC|permission/i);
  });

  it("points teams that bring their own UI at the docs on GitHub", () => {
    render(<Home />);
    const own = document.getElementById("own-ui")!;
    const hrefs = [...own.querySelectorAll("a")].map((a) => a.getAttribute("href"));
    expect(hrefs).toEqual([
      `${GITHUB_URL}/blob/main/docs/build-your-own-console.md`,
      `${GITHUB_URL}/blob/main/docs/api-reference.md`,
      `${GITHUB_URL}/blob/main/docs/api/openapi.json`,
      `${GITHUB_URL}/tree/main/examples/headless-console`,
    ]);
    for (const r of BYO_ROUTES) expect(own.textContent).toContain(r.route);
    expect(BYO_ROUTES.map((r) => r.route.split(" ")[1].split("?")[0])).toEqual([
      "/events",
      "/session/{trace_id}/status",
      "/session/{trace_id}/links",
      "/audit",
    ]);
  });
});
