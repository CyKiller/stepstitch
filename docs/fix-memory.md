# Fix Memory

**Privacy-safe institutional memory: "you've fixed this shape before."**

Bugs recur. Engineers — and increasingly agents — re-solve the same failures because the
knowledge of *how a class of bug was fixed* lives in people's heads or in tickets full of PII
nobody can safely feed an LLM. Fix Memory turns StepStitch's verified-fix corpus into a
structural, scrubbed knowledge base you can query and that compounds over time.

## How it works

Every time a **red→green** fix is confirmed (`confirmed_fixed`; `repro_mismatch`,
`tests_modified` and `unverified_template` rows are never matched), StepStitch reduces the
trace to a **structural fingerprint** and stores it alongside the verdict:

- route template (`/accounts/:id/transfer`), diagnostic type (`api_error`), failing HTTP status,
  exception type, diagnostic endpoint, and the terminal selector.

The fingerprint is persisted at verify-time, so it **survives body purge** — a confirmed fix stays
matchable long after the trace body is retention-expired. Fingerprints are **structure-derived** by
construction: routes are templated and selectors are structural (the server-side scrubber already
guaranteed this at ingest).

Only **measured or signed** verifications are matched: ones where StepStitch ran the frozen
reproduction itself (the local `freeze` -> `verify-fix` path). A result CI posts to
`POST /session/{id}/verify` is graded *asserted*, because StepStitch did not observe it; it is
kept in the verification history but never matched, and the response says so
(`"corpus": "measured evidence only (asserted verifications are excluded)"`).

When a new bug comes in, its fingerprint is matched against the corpus by weighted structural
similarity. Matching is **deterministic, dependency-free, and explainable** — every match reports
the fields that agreed.

## Use it

```bash
# Match a trace against the verified-fix corpus
curl -H "Authorization: Bearer $ADMIN_TOKEN" \
  "$BASE_URL/api/stepstitch/v1/session/$TRACE_ID/similar-fixes"
```

```json
{
  "fingerprint": { "route": "/accounts/:id/transfer", "diagnostic_type": "api_error", "failing_status": 500, "...": "..." },
  "similar_fixes": [
    { "trace_id": "…", "fix_ref": "PR#42", "run_url": "https://ci/…", "similarity": 1.0,
      "reasons": ["same route", "same diagnostic_type", "same failing_status"] }
  ]
}
```

- **MCP tool:** `match_verified_fixes` — agents get "you've fixed this before" with the prior fix
  reference, without ever seeing raw data.
- **Dashboard:** a *Seen before? — Fix Memory* card on the trace detail.

## Configure

Match weights are `fix_memory.DEFAULT_WEIGHTS`, which weight the route most heavily. The
service's `match()` accepts other weights, but the shipped host does not override them and
reads no environment variable for them. Source: `service/stepstitch_service/fix_memory.py`.
