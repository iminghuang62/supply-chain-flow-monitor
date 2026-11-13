# Monthly analytical mart

The completed Phase 8 deliverable, validation counts, refresh evidence and
query-source examples are in the [monthly mart report](../../reports/phase8_monthly_mart_report.md).

`trade_flows` contains one observation per port, country, HS2 commodity and
month. `port_commodity_monthly` combines countries into one row per
`(port_id, commodity_id, period_id)`. Its unique constraint enforces that grain.

## Initial build and validation

In an administrator MySQL session, run `08_1_build_port_commodity_monthly.sql`
once against an empty mart. It populates the existing table, without recreating
the schema or changing trade facts. Then run
`08_2_validate_port_commodity_monthly.sql`. The latter only reads the database
and rolls back its consistent snapshot when finished.

The frozen scope is 15 ports, 20 HS2 commodities and 84 months (January 2019
through December 2025): 25,200 potential groups. Coverage checks report missing
groups; the build never creates zero-valued observations to fill a gap.

## Refresh after new or revised facts

From the project directory in PowerShell, run:

```powershell
py -m pipeline.refresh_monthly_mart --verify-rerun
```

This uses the project's `.env` connection settings. The application account
needs SELECT, INSERT and UPDATE privileges; no schema changes are required.
Keep credentials private.

`pipeline.refresh_monthly_mart.refresh` performs one refresh transaction:

1. Acquire a database-specific advisory lock to serialize this refresh routine.
2. Read all trade facts in a repeatable-read snapshot and aggregate observed groups.
3. Lock the current summary rows. Insert new groups and update changed groups
   in place. Preserve existing `summary_id` values and leave unchanged rows,
   including their `refreshed_at` timestamps, untouched.
4. Compare the resulting summaries with the fact snapshot and verify existing IDs.
5. Commit the whole refresh, or roll it back on an error. Release the lock.

The repeat option runs the refresh again and checks that IDs, totals, counts
and timestamps have the same fingerprint. Run while fact loading is idle so a
concurrent fact revision does not legitimately change the second snapshot.
Results are saved to `reports/phase8_3_refresh_results.json`.

A group that loses all facts stops the refresh for investigation. Summaries
are never deleted automatically, since forecasts can reference their IDs.
The routine does not mark existing forecasts as rescored; model refresh belongs
to the next phase.

## Measures and lineage

| Mart field | Derivation from `trade_flows` | Unit |
| --- | --- | --- |
| `total_general_import_value` | `SUM(general_import_value_usd)` | USD |
| `total_vessel_shipping_weight_kg` | `SUM(vessel_shipping_weight_kg)` | kg |
| `total_air_shipping_weight_kg` | `SUM(air_shipping_weight_kg)` | kg |
| `total_containerized_vessel_shipping_weight_kg` | `SUM(containerized_vessel_shipping_weight_kg)` | kg |
| `observed_country_count` | `COUNT(DISTINCT country_id)` | countries |
| Each weight observation count | `COUNT` of its corresponding weight column | non-NULL observations |

SUM ignores NULL and returns NULL when all weights are missing. COUNT(weight)
includes reported zero and excludes NULL. Weight measures are separate;
containerized vessel weight overlaps vessel weight and must not be added to it.
Existing CHECK constraints enforce observation-count and NULL consistency.

There is no direct foreign key from the mart to trade facts: one summary comes
from multiple facts. Join the two on port, commodity and period when examining
derivation. Join facts to `source_files` and `pipeline_runs` for source lineage.
Use the mart for monthly trends and modeling, and `trade_flows` for country detail.

## Disposable refresh tests

For this Windows installation, run in PowerShell:

```powershell
py tests/run_mart_checks.py --mysqld "C:\Program Files\MySQL\MySQL Server 26.7\bin\mysqld.exe"
```

The runner creates a separate local server, reads no `.env`, and never connects
to the project database. Six real-MySQL tests cover missing versus zero weights,
unchanged reruns, revised facts with stable IDs and forecast references, new
groups, rollback after a partial update fails, and disappeared groups. Test
evidence is saved to `reports/phase8_3_refresh_test_results.json`.
