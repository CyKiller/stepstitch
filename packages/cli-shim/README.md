# stepstitch

The launcher for [StepStitch](https://github.com/CyKiller/stepstitch), which turns a
user-reported bug into a runnable Playwright test and proves the fix: red before it, green
after it, signed.

```bash
npx stepstitch start --demo
```

That opens the StepStitch console on a demo store and a small demo bank app with one planted
bug, then guides you through the whole loop: the test fails 5 of 5, a fix lands, the test
passes 5 of 5 and a hidden check, and you download a signed proof and check it offline.

## What it installs

This package has no npm dependencies. It is a small Node script that finds
[uv](https://docs.astral.sh/uv/) and runs the engine through it:

```text
uvx --python ">=3.10" --from "stepstitch-service[local]==<pinned version>" stepstitch <your arguments>
```

- **uv / uvx.** If uv is not installed, the launcher stops and prints the command that
  installs it. It installs uv itself only when you pass `--install-uv` or set
  `STEPSTITCH_AUTO_INSTALL=1`; it then runs the official installer from astral.sh.
- **Python.** uv picks, and if needed downloads, a Python 3.10 or later. Your system Python
  is not touched.
- **stepstitch-service.** The engine from [PyPI](https://pypi.org/project/stepstitch-service/),
  with the `local` extra, at the exact version this launcher was released with. The launcher
  and the engine always share a version number.

Requirements: Node 18 or later to run the launcher, and Node 20+ and git for the guided demo.
The first demo run may ask to install the test browser, about 150 MB, once.

## Commands

Everything after `npx stepstitch` is passed to the engine's `stepstitch` command.

| Command | What it does |
|---|---|
| `start` | Run StepStitch Local: console, API and a SQLite store on 127.0.0.1:8321. Prints the dashboard address and the ingest token. |
| `start --demo` | The same, on a separate demo store in `.stepstitch/demo/`, plus the demo app on port 8322. |
| `init` | Wire your app: detect the framework, write a same-origin ingest proxy and a tracker wrapper, send one sample report. `--uninstall` removes what it wrote. |
| `connect <agent>` | Register a coding agent (`claude`, `codex`, `gemini`) with a least-privilege token. The easy way is `start --connect <agent>`; on its own it needs `STEPSTITCH_ADMIN_TOKEN`. |
| `mcp` | Serve the StepStitch MCP tools over stdio. |
| `doctor` | Check that an install is wired correctly. Never prints a secret. |
| `reproduce <trace id>` | Run a report's reproduction locally and say what happened. |
| `proof verify fixproof.json --policy <policy>` | Check a signed fix proof offline. |
| `policy verify <fixtures>` | Show how the scrub policy treats your test payloads. |

`init`, `connect`, `doctor` and `reproduce` talk to a host at `http://localhost:8000` (a
self-hosted server) unless you pass `--host` or set `STEPSTITCH_HOST`. For StepStitch Local,
use `--host http://127.0.0.1:8321`. Run `npx stepstitch <command> --help` for every option.

## Flags

`start` takes:

| Flag | Meaning |
|---|---|
| `--demo` | Use the separate demo store and serve the demo app. Cannot be combined with `--db`. |
| `--port <n>` | Console and API port. Default 8321. |
| `--db <path>` | Path for the local store. Default `.stepstitch/local.db`. |
| `--no-browser` | Do not open the console in a browser. |
| `--connect <agent>` | Once the host is up, register `claude`, `codex` or `gemini` against it. |

The launcher itself reads:

| Flag or variable | Meaning |
|---|---|
| `--install-uv` | Install uv if it is missing (downloads it from astral.sh). |
| `STEPSTITCH_AUTO_INSTALL=1` | The same, for scripts. |
| `STEPSTITCH_SERVICE_VERSION` | Run a different engine version than the pinned one. |
| `STEPSTITCH_SERVICE_SPEC` | Replace the whole `--from` spec, for example `./service[local]` to test a checkout. |

## Links

- [Repository and README](https://github.com/CyKiller/stepstitch)
- [Getting started](https://github.com/CyKiller/stepstitch/blob/main/docs/getting-started.md)
- [All guides](https://github.com/CyKiller/stepstitch/blob/main/docs/README.md)
- [Browser SDK on npm: `@stepstitch/tracker`](https://www.npmjs.com/package/@stepstitch/tracker)
- [Security policy](https://github.com/CyKiller/stepstitch/blob/main/SECURITY.md)
- [Issues](https://github.com/CyKiller/stepstitch/issues)

Apache-2.0.
