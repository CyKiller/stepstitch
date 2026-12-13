#!/usr/bin/env node
// Run a repository Python script with the service package importable, on any shell.
//
//   node scripts/run-demo.mjs                                    # the offline demo
//   node scripts/run-demo.mjs scripts/generate_compliance_evidence.py
//   node scripts/run-demo.mjs scripts/demo_red_to_green.py --measure
//
// `PYTHONPATH=service python3 ...` only works in a POSIX shell, so `npm run demo` failed in
// PowerShell and cmd. This sets PYTHONPATH itself and picks the interpreter in this order:
// an activated virtualenv, the repository's .venv, then python3 / python (and `py -3` on
// Windows) from PATH. The first one that answers `--version` is used.
import { spawnSync } from "node:child_process"
import { existsSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"

const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..")
const WINDOWS = process.platform === "win32"
const DEFAULT_SCRIPT = "scripts/demo_red_to_green.py"

function venvPython(dir) {
  const exe = WINDOWS ? path.join(dir, "Scripts", "python.exe") : path.join(dir, "bin", "python")
  return existsSync(exe) ? [exe] : null
}

function works(cmd) {
  const probe = spawnSync(cmd[0], [...cmd.slice(1), "--version"], { stdio: "ignore" })
  return !probe.error && probe.status === 0
}

function findPython() {
  const candidates = []
  if (process.env.VIRTUAL_ENV) candidates.push(venvPython(process.env.VIRTUAL_ENV))
  candidates.push(venvPython(path.join(REPO, ".venv")))
  candidates.push(["python3"], ["python"])
  if (WINDOWS) candidates.push(["py", "-3"])
  return candidates.filter(Boolean).find(works) ?? null
}

const [script = DEFAULT_SCRIPT, ...rest] = process.argv.slice(2)
const python = findPython()
if (!python) {
  console.error(
    "No Python found. Install Python 3.10+ and the service package (pip install ./service),\n" +
      "or activate the virtualenv you installed it into, then run this again.",
  )
  process.exit(1)
}

const service = path.join(REPO, "service")
const pythonPath = [service, process.env.PYTHONPATH].filter(Boolean).join(path.delimiter)
const child = spawnSync(python[0], [...python.slice(1), path.resolve(REPO, script), ...rest], {
  cwd: REPO,
  stdio: "inherit",
  env: { ...process.env, PYTHONPATH: pythonPath },
})
if (child.error) {
  console.error(`could not start ${python[0]}: ${child.error.message}`)
  process.exit(1)
}
process.exit(child.status ?? 1)
