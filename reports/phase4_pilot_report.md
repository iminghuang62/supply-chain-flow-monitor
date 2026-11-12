# Phase 4 representative pilot report

**Phase 4 is complete. Decision: GO for Phase 5 using the existing month-port
batching strategy.** Reviewed November 8, 2026 (America/Los_Angeles). The pilot
was extracted, validated, loaded into MySQL 8.4.11, reconciled and safely
reloaded. The full January 2019-December 2025 extraction has not been started.

## Scope and evidence

Frozen scope `v1` uses SHA-256
`5b99bbffbaafeda6c965e0bab2d053b54f7c50d67f7bb046bf82b4b75f2548b7`.
The pilot combines **2019-01, 2020-04 and 2025-12** with ports **2704 Los Angeles,
1012 JFK Airport and 2304 Laredo**. Each of its nine batches includes all
**20 selected HS2 groups and 15 selected countries**. These varied dates and
sea, air and land gateways test pipeline behavior; they do not establish
statistical representativeness of all 84 months and 15 ports.

| Work | Outcome | Evidence |
| --- | --- | --- |
| Original sample archive | Verified historical JSON/CSV/metrics and explained LF/CRLF checksum difference | [4.1 verification](phase4_sample_verification.md) |
| Fixed pilot selection | Nine explicit month-port batches within frozen v1 | [Pilot scope](phase4_pilot_scope.txt) |
| Extraction and quality | 2,234 accepted records; 0 exclusions, rejections, duplicates or quality flags | [4.3 verification](phase4_extraction_verification.md) |
| MySQL pilot load | First run inserted 259; nine-batch run inserted 1,975 and kept 259 unchanged | [4.4 load report](phase4_load_verification.md) |
| Reconciliation | Files, staging, fact values and audits agree; 0 unexplained differences | [4.5 reconciliation](phase4_reconciliation.md) |
| Entire pilot reload | Run 3 inserted 0, kept all 2,234 unchanged; exact snapshots match | [4.6 reload report](phase4_rerun_verification.md) |

## Quality loading and rerun results

Every returned record matched the requested month, port, frozen HS2/country
lists and DET/HS2 reporting level. All four monthly measures were present:
general import value in USD, and separate vessel, air and containerized-vessel
weights in kg. Containerized-vessel weight overlaps vessel weight; these are
not added together. No absent country-commodity combinations were invented.
Reported zeros were retained. No missing weights occurred in these observations;
synthetic tests covered missing values, NULL/zero distinctions and malformed data.

One InnoDB transaction per batch preserves staging, dimension/fact inserts,
source references and same-run quality lineage. UTC conventions and Phase 3
integrity fixes remain enforced. Isolated MySQL tests demonstrated rollback
after writes, preservation of earlier committed batches and refusal to overwrite
conflicting existing facts. The pilot uses the restricted project account.

The main load reconciles as **2,234 raw = 2,234 accepted + 0 excluded + 0 rejected**,
and **2,234 accepted = 1,975 inserted + 259 unchanged**. All four measures and
all business keys match the reviewed files. Run 3's full reload preserved every
fact column, including IDs, source references and load timestamps, plus dimension
and prior audit rows. There are no failed project batches or rejection reasons
to explain; failure paths were tested in the disposable database.

At the last verified reload checkpoint there were **2,234 facts**, **3 runs**,
**19 source records**, **4,727 staging rows**, **38 quality results** and **0
rejection rows**. Staging/audit growth records repeated executions; it does not
increase the unique fact count. Detailed snapshots remain local and ignored.

## Full extraction estimates

The full scope is **84 months x 15 ports = 1,260 month-port batches** before
retries, with at most **20 x 15 = 300 possible business keys per batch**.
Nine production cache pairs were revalidated locally for this report, leaving
**1,251 additional batch downloads** if those caches remain valid at Phase 5.

The pilot returned 170-289 rows per batch, averaging about 248.22 (2,234 / 9).
The estimates below scale the observed batch average to all 1,260 batches:

| Item | Observed pilot | Rough full-scope estimate |
| --- | ---: | ---: |
| Accepted records | 2,234 | 312,760 |
| Saved raw JSON | 656,600 bytes | 91.9 MB |
| Processed CSV | 473,803 bytes | 66.3 MB |
| Metadata JSON | 10,602 bytes | 1.5 MB |
| Combined saved files | 1,141,005 bytes | 159.7 MB |

Scaling the smallest/largest observed batches gives an illustrative
**214,200-364,140 rows** and **105.3-189.4 MB** combined saved-file range.
These are not confidence intervals or guaranteed bounds. The actual record
count can fall outside that row range, up to the **378,000 possible-key ceiling**.
Saved-file estimates assume the same fields and formatting; MB means 1,000,000
bytes. MySQL/index storage, logs, snapshots and backups are excluded. These
file sizes are not original HTTP response sizes or network-transfer estimates.

HTTP response bytes, per-request latency and attempt counts were not measured.
An explicit planning scenario of **1-3 seconds per fresh batch** gives
**21-63 minutes for 1,260 fresh requests**, or **20.85-62.55 minutes for the
remaining 1,251**, before cache checks, validation, file writes, retries and
rate-limit delays. This is an assumed request-time scenario, not measured
end-to-end runtime or a guaranteed duration. The original January 2025 sample's
historical latency is preserved as archive evidence and was not used here.

[Exact calculations and assumptions](phase4_full_run_estimates.json) include
input-evidence hashes, cache count, formulas and unrounded byte estimates.

## Decision and Phase 5 handoff

**Proceed with the current one-month, one-port batch shape**, explicit frozen
HS2/country filters, validated cache reuse, timeouts, bounded retries and
reject-before-save checks. No batching redesign is indicated by this pilot.
During Phase 5, record actual measurements for fresh requests, review early
progress and investigate failed or changed responses before continuing.

Keep the frozen membership unchanged and resume verified batches after an
interruption. Complete full-dataset validation and audit review as planned;
the pilot does not certify every future response. The current SQL loader is
pilot-specific; full-dataset loading, reconciliation, summaries and modeling
remain work for later phases. This report does not execute Phase 5 or make
additional API calls or database writes.
