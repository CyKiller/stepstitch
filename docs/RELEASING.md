# Releasing

Cutting a release is cheap; an unusable published version is not. Every version on npm and
PyPI is permanent and public, so the goal here is **one careful release**, not a fast one
followed by a hotfix.

## The rule

**Finalize everything on `main` and verify it there. Then tag once.**

Do not tag to find out whether something works. If a published release turns out broken,
batch the fix with whatever else is pending rather than immediately cutting another —
a version list that reads `0.9.0, 0.9.1` an hour apart tells a stranger the release
process is not careful, which is exactly the opposite of what this project claims.

## Steps

1. **Land everything.** All PRs merged, `main` green, `git log <last-tag>..main` contains
   everything you intend to ship.
2. **Merge the release-please PR** (`--admin` is required; branch protection blocks the
   bot). This writes the version into every tracked file. It does **not** create the tag
   (`skip-github-release`).
3. **Cut the tag:** `gh workflow run release-cut.yml -f version=X.Y.Z`. It verifies the
   version matches `main`, creates the tag + GitHub Release, and records the actor. It also
   moves the release PR from `autorelease: pending` to `autorelease: tagged`. release-please
   won't open another release PR while a merged one is still `pending`, and its run stays
   green while it refuses, so check that label if a release PR doesn't appear.
4. **Approve the publish.** The cut run starts a `release.yml` run for the version it
   just tagged, so there is nothing to dispatch. (It is started as a run of its own, never
   called as a reusable workflow, so the trusted publishers that name `release.yml` hold
   on npm and PyPI alike.) The publish
   jobs park on the protected `release` environment until a maintainer approves the run
   (Actions → the run → "Review deployments" → approve `release`). npm and PyPI are
   reached with trusted publishing (OIDC) — no tokens, and a missing publisher fails the
   job rather than skipping it.

   To re-run a publish on its own (say the workflow itself was just fixed):
   `gh workflow run release.yml --ref main -f version=X.Y.Z`. Dispatch on `main`, not on
   the tag — a tag dispatch runs the workflow *as of that tag*, which is wrong when the
   fix is to the workflow. Either way the source built is the tag's commit.
5. **Verify as a stranger, from the registries:**

   ```bash
   scripts/verify-published-release.sh X.Y.Z
   ```

   The release pipeline runs the same checks in its `installable` job. Run the script too
   when you want an independent answer.
6. **Only then** say the release is good.

## Why step 5 is not optional

Green CI has said a release was fine when it was not, twice, in one afternoon:

- `stepstitch` — the launcher every doc tells people to run — **was never published to
  npm.** `release.yml` only published the tracker.
- Once published, the launcher installed the engine **without the `[local]` extra**, so
  `npx stepstitch start` printed an apology instead of starting.

Both passed every gate, because the first-run gate exercises a *local* `npm pack` of the
shim and overrides the service spec with `./service[local]`. The working tree is not the
registry. Nothing that reads the working tree can answer the question a release makes.

## What tracks the version

`release-please-config.json` lists the files whose versions are rewritten, besides the root
`package.json`. Every one of them drifts silently when missed:

- `src/tracker.ts` — the SDK's `SDK_VERSION`
- `service/pyproject.toml` — the engine
- `service/stepstitch_service/github_bridge/workflow.py` — the `stepstitch-service` version
  the generated CI workflow installs
- `web/src/lib/version.ts` — the version the website shows
- `docs/STATUS.md` — the status ledger
- `service/server.json` — both the top-level `version` and `packages[0].version`
  (the plain-path updater only touched the first; both are jsonpath entries now)
- `packages/cli-shim/package.json` — **both** its `version` and its pinned
  `stepstitch.serviceVersion`, so the launcher and the engine always move together
