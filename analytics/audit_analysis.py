"""Phase 9.11: reproduce historical scores independently of revised live actuals."""

from decimal import Decimal
import json

from analytics.anomaly_scoring import calculate, classify_score
from analytics.phase9_common import complete, digest, load_run
from pipeline.extract_mvp import json_bytes
from pipeline.mysql_connection import connect_project_database
from pipeline.scope import ROOT


def verify_rows(records, pairs, stored):
    planned = {(r["summary_id"], r["main"]["model_version"]): r["main"] for r in pairs}
    index = {(r["summary_id"], r["model_version"]): r for r in stored}
    if len(index) != len(stored):
        raise ValueError("Duplicate stored score identity.")
    changed = []
    for expected in records:
        key = (expected["summary_id"], expected["model_version"])
        row, model = index.get(key), planned[key]
        if row is None:
            raise ValueError("Expected historical score is missing.")
        if (row["actual_value_snapshot"] != Decimal(expected["actual_value_snapshot"])
                or row["predicted_value"] != Decimal(expected["predicted_value"])
                or row["residual"] != Decimal(expected["residual"])
                or row["residual"] != row["actual_value_snapshot"] - row["predicted_value"]
                or row["anomaly_score"] != float(expected["signed_score"])
                or row["direction"] != expected["direction"] or bool(row["is_anomaly"]) != expected["is_anomaly"]
                or row["prediction_lower_bound"] != (Decimal(model["prediction_lower_bound"]) if model["prediction_lower_bound"] is not None else None)
                or row["prediction_upper_bound"] != (Decimal(model["prediction_upper_bound"]) if model["prediction_upper_bound"] is not None else None)
                or row["forecast_scored_at"] is None or row["anomaly_scored_at"] is None):
            raise ValueError("Historical forecast or anomaly differs from archived evidence.")
        if row["current_actual"] != row["actual_value_snapshot"]:
            changed.append({"summary_id": row["summary_id"], "historical_actual": str(row["actual_value_snapshot"]),
                            "current_actual": str(row["current_actual"])})
    return changed


def run():
    from dotenv import load_dotenv
    folder, manifest, pairs = load_run()
    meta = json.loads((ROOT / "reports/phase9_10_anomaly_storage_results.json").read_bytes())
    content = (folder / "classified_scores.json").read_bytes()
    if meta["run_id"] != manifest["run_id"] or digest(content) != meta["classified_scores_sha256"]:
        raise ValueError("Stored-score manifest does not match this run.")
    records = json.loads(content)
    policy = json.loads((folder / "anomaly_policy.json").read_bytes())
    calibration = json.loads((folder / "calibration_pairs.json").read_bytes())
    recomputed = [{**r, **classify_score(r["signed_score"], policy)} for r in calculate(pairs, calibration, policy)
                  if r["score_status"] == "scored"]
    if records != recomputed:
        raise ValueError("Historical scoring cannot be reproduced from its archived calibration.")
    load_dotenv(ROOT / ".env", override=False)
    c = connect_project_database()
    try:
        c.start_transaction(consistent_snapshot=True, readonly=True)
        versions = sorted({r["model_version"] for r in records})
        with c.cursor(dictionary=True) as cur:
            cur.execute("""SELECT a.anomaly_id,a.forecast_id,f.summary_id,f.model_version,f.predicted_value,
                f.prediction_lower_bound,f.prediction_upper_bound,f.scored_at AS forecast_scored_at,
                a.actual_value_snapshot,a.residual,a.anomaly_score,a.direction,a.is_anomaly,
                a.scored_at AS anomaly_scored_at,m.total_general_import_value AS current_actual
                FROM flow_anomalies a JOIN flow_forecasts f USING(forecast_id)
                JOIN port_commodity_monthly m USING(summary_id)
                WHERE f.model_version IN (""" + ",".join(["%s"] * len(versions)) + ") ORDER BY a.anomaly_id", versions)
            stored = cur.fetchall()
        if len(stored) != len(records):
            raise ValueError("Stored row count differs from this run's scored observations.")
        differences = verify_rows(records, pairs, stored)
    finally:
        c.rollback(); c.close()
    tests = json.loads((ROOT / "reports/phase9_storage_test_results.json").read_bytes())
    revision_test = (tests["status"] == "pass" and
                     "test_actual_revision_does_not_overwrite_historical_score" in tests["output"])
    if not revision_test:
        raise ValueError("Run the disposable source-revision persistence test before completing auditability.")
    body = f"""**PASS:** all {len(records):,} stored forecast/score pairs reproduce from archived training, policy, predictions and actual snapshots.

- The actual used for scoring is `flow_anomalies.actual_value_snapshot`, not a fresh read of a potentially revised mart value.
- `flow_anomalies.forecast_id` identifies the forecast; `flow_forecasts.model_version` identifies its method and training/model/policy hashes. Full hashes and calibration traces are retained in immutable run evidence.
- Stored residuals equal historical actual minus stored prediction. Scores, direction, flag and bounds match independently recomputed archived evidence.
- Current actuals differing from historical snapshots: **{len(differences)}**. A revision does not invalidate the old calculation; it means the score describes the retained historical actual rather than today's value.
- A real-MySQL disposable test revised a source summary from 100 to 101 and attempted rescoring under the same forecast version. The write was refused and the old actual snapshot, residual, score, IDs and timestamp remained unchanged. The project dataset was not modified for that test.

## Revision procedure

After an approved source correction, refresh the mart and rebuild analysis evidence. Changed training rows produce a new training hash and model version; old rows coexist. If only a held-out actual changes, predictions and the training-based version remain unchanged. Existing scores are preserved: the same-version write refuses a conflicting actual or policy. For an explicit new scoring pass, create a new model specification version/prefix and retain the old run. Do not update a historical anomaly row in place. Record both analyses and explain the revision.

Live mart values are useful for a revision comparison, but must never be silently substituted into old score calculations. Keep the immutable run directory with database exports: the schema alone does not store training scales or full policy documents. Code and configuration are packaged in step 9.13.

Run `{manifest['run_id']}`. Current revision differences: `{json.dumps(differences)}`.
Reproduce: `py -m analytics.audit_analysis`. This audit is read-only.
"""
    result = complete(11, "auditability", "score auditability after source revisions", body,
                      {"run_id": manifest["run_id"], "verified_forecasts_and_scores": len(records),
                       "current_actual_differences": differences, "source_revision_test_pass": revision_test,
                       "database_writes": 0}, folder=folder)
    print(f"Phase 9.11 PASS: {len(records):,} historical scores reproduced; {len(differences)} live-actual revisions; revision protection tested.")
    return result


if __name__ == "__main__":
    run()
