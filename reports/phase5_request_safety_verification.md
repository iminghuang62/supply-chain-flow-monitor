# Phase 5.2 request safety verification

Result: **PASS**. Verified November 9, 2026 (America/Los_Angeles).
Phase 5.2 is complete. Checks used simulated responses, temporary folders and
dummy credentials. No real environment file, trade API or MySQL connection was
accessed. This does not verify whether the user's real API key is accepted.
The complete historical download remains pending.

## Verified request behavior

| Check | Result |
| --- | --- |
| Frozen filters | All 1,260 batches use the frozen month/port, all 20 HS2 groups and 15 countries, and DET/HS2 detail |
| Requested measures | GEN_VAL_MO, VES_WGT_MO, AIR_WGT_MO and CNT_WGT_MO |
| Key loading | Fresh downloads load CENSUS_API_KEY from the environment or ignored .env without overriding existing environment values; surrounding environment-value whitespace is removed |
| Missing key | Empty or blank keys stop fresh downloads before creating a network session; the transport also rejects missing/blank keys |
| Cache use | Validated cached input can be reused without loading a key or sending an HTTP request |
| Private data | Keys appear only in authenticated transport parameters; not in generated files, stdout or surfaced errors |
| Key echo | Plain-text and JSON-escaped echoes stop before raw JSON, metadata or processed CSV are saved |
| Request timeout | 60 seconds for connect/read inactivity; this is not a total wall-clock deadline |
| Attempts and backoff | At most three attempts per batch; normally one then two seconds between attempts |
| Retryable failures | Connection/request exceptions and HTTP 429, 500, 502, 503 and 504 |
| Retry-After | Integer seconds and HTTP dates honored; automatic wait is the greater of backoff and server delay |
| Automatic wait bound | Up to 60 seconds; a longer valid server wait stops with no early retry, and resumption must wait until that period has elapsed |
| Malformed retry header | Existing bounded backoff is used; raw header values are not logged |
| Authentication/client errors | HTTP 400/401/403 stop without retries or saving a valid batch |
| Redirects | Redirect following is disabled; a simulated HTTP 302 stops without a follow-up request |
| Error pages or JSON errors | HTML/invalid JSON and JSON error objects stop without saving a valid batch |
| Data validity | Wrong scope, levels, missing fields, invalid measures and duplicate keys remain rejected before saving |
| Run evidence | Simulated request/response failures produce failed run reports with full_mvp_complete=false and no successful batch entries |

The implementation keeps the existing sequential month-port request shape.
It adds no dependency or database change. Long Retry-After waits stop rather
than being shortened to the automatic wait limit. HTTP-date waits round up to
whole seconds, and unusually large integer values are handled without an
unbounded integer conversion.

## API guidance checked

The current [Census query-limits guidance](https://www.census.gov/data/developers/guidance/api-user-guide.Query_Limits.html)
requires a key for all data queries and allows up to 50 requested variables.
Our requests contain 11 get variables, use explicit frozen filters, reuse valid
caches and do not run concurrent downloads. This does not assume unlimited
throughput or bypass future server-side restrictions.

[RFC 9110 section 10.2.3](https://www.rfc-editor.org/rfc/rfc9110.html#section-10.2.3)
defines Retry-After as either an HTTP date or a nonnegative integer delay.
The 60-second automatic wait limit is our local operating choice, not a Census
limit. No live throttling or intentional invalid-key API requests were performed.

## Reproduction and evidence

```bash
python -m unittest discover -s tests -p 'test_extract_mvp.py' -v
python -m pipeline.plan_extraction --check
python -m unittest discover -s tests -p 'test_*.py' -q
```

Results: **22 focused tests passed**; the full suite reported **83 tests with
6 database integration classes skipped**. Eight new tests cover missing-key
guards, environment loading and private transport, immediate client/auth errors,
timeout/retry exhaustion, server-delay recovery, malformed/long delay handling,
invalid/error payloads and JSON-escaped secret echoes.
Existing tests continue to cover scope, field contracts, numeric values,
duplicates, cache integrity, no-data responses and cached runs without a key.

The Phase 5.1 manifest still matches the same frozen plan byte for byte.
Configuration, saved data, Phase 4 evidence and Phase 5.1 evidence remain
unchanged. The project document marks 5.1 and 5.2 Done; 5.3-5.7 are Pending.
Measured request telemetry, full execution, resume evidence and completeness
reconciliation remain tasks for later steps.
