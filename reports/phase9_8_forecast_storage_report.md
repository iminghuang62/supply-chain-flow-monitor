# Phase 9.8: forecast rows and schema check

**PASS:** 3,600 main-model forecasts are stored in `flow_forecasts` for observed 2025 `summary_id` values.

- Inserted on this invocation: 0; existing identical rows retained: 3,600.
- Stored predicted values, paired bounds (or paired NULLs), version and UTC `scored_at` were checked against immutable forecast evidence.
- Schema types, numeric precision, model-version width, transactional engine and required unique/FK/CHECK constraint names passed inspection.
- The whole mart's observed values were locked and compared with the analysis snapshot before writes.
- A second invocation inserted zero rows and preserved all forecast IDs, values and timestamps.
- Existing conflicting forecast versions cause rollback, never overwrite. Only main-model rows are persisted; reference predictions remain in evaluation artifacts.

Run `e95570722350ef521ff14cb1`. Forecast IDs and full storage fingerprints are in the JSON results and immutable receipt. No trade facts or mart rows were changed. Reproduce: `py -m analytics.store_forecasts`.

