"""Phase 9.8: store main forecasts for observed held-out summary IDs."""

from analytics.phase9_common import complete, load_run
from analytics.phase9_storage import expected_mart_from_csv, store_forecasts
from pipeline.mysql_connection import connect_project_database
from pipeline.scope import ROOT


def run():
    from dotenv import load_dotenv
    folder, manifest, pairs = load_run()
    expected = expected_mart_from_csv((folder / "mart_snapshot.csv").read_bytes())
    load_dotenv(ROOT / ".env", override=False)
    c = connect_project_database()
    try:
        first = store_forecasts(c, pairs, expected)
        repeat = store_forecasts(c, pairs, expected)
        if repeat["inserted"] or first["fingerprint_after"] != repeat["fingerprint_after"]:
            raise ValueError("Forecast repeat changed stored rows or timestamps.")
    finally:
        c.close()
    body = f"""**PASS:** {first['requested']:,} main-model forecasts are stored in `flow_forecasts` for observed 2025 `summary_id` values.

- Inserted on this invocation: {first['inserted']:,}; existing identical rows retained: {first['unchanged']:,}.
- Stored predicted values, paired bounds (or paired NULLs), version and UTC `scored_at` were checked against immutable forecast evidence.
- Schema types, numeric precision, model-version width, transactional engine and required unique/FK/CHECK constraint names passed inspection.
- The whole mart's observed values were locked and compared with the analysis snapshot before writes.
- A second invocation inserted zero rows and preserved all forecast IDs, values and timestamps.
- Existing conflicting forecast versions cause rollback, never overwrite. Only main-model rows are persisted; reference predictions remain in evaluation artifacts.

Run `{manifest['run_id']}`. Forecast IDs and full storage fingerprints are in the JSON results and immutable receipt. No trade facts or mart rows were changed. Reproduce: `py -m analytics.store_forecasts`.
"""
    result = complete(8, "forecast_storage", "forecast rows and schema check", body,
                      {"run_id": manifest["run_id"], "storage": first, "repeat_check": repeat,
                       "repeat_pass": True}, folder=folder)
    print(f"Phase 9.8 PASS: {first['requested']:,} stored forecasts; {first['inserted']:,} inserted; unchanged rerun verified.")
    return result


if __name__ == "__main__":
    run()
