"""Phase 9.10: prespecified thresholds and immutable actual snapshots in MySQL."""

from collections import Counter
import json

from analytics.anomaly_scoring import classify_score, calculate, validate_anomaly_policy
from analytics.explore_monthly_mart import csv_bytes
from analytics.phase9_common import complete, digest, immutable, load_run
from analytics.phase9_storage import expected_mart_from_csv, store_anomalies
from pipeline.extract_mvp import json_bytes
from pipeline.mysql_connection import connect_project_database
from pipeline.scope import ROOT


def run():
    from dotenv import load_dotenv
    folder, manifest, pairs = load_run()
    score_meta = json.loads((ROOT / "reports/phase9_9_scoring_results.json").read_bytes())
    score_bytes = (folder / "scores.json").read_bytes()
    if score_meta["run_id"] != manifest["run_id"] or digest(score_bytes) != score_meta["scores_sha256"]:
        raise ValueError("Scoring evidence differs from the verified analysis run.")
    scores = json.loads(score_bytes)
    policy = json.loads((folder / "anomaly_policy.json").read_bytes())
    validate_anomaly_policy(policy)
    recomputed = calculate(pairs, json.loads((folder / "calibration_pairs.json").read_bytes()), policy)
    if recomputed != scores:
        raise ValueError("Stored scoring artifacts do not reproduce from their inputs.")
    records = [{**r, **classify_score(r["signed_score"], policy)} for r in scores if r["score_status"] == "scored"]
    immutable(folder / "classified_scores.json", json_bytes(records))
    immutable(folder / "classified_scores.csv", csv_bytes(records))
    load_dotenv(ROOT / ".env", override=False)
    c = connect_project_database()
    expected = expected_mart_from_csv((folder / "mart_snapshot.csv").read_bytes())
    try:
        first = store_anomalies(c, records, expected, pairs)
        repeat = store_anomalies(c, records, expected, pairs)
        if repeat["inserted"] or first["fingerprint_after"] != repeat["fingerprint_after"]:
            raise ValueError("Anomaly rerun changed historical records.")
    finally:
        c.close()
    counts = dict(Counter(r["direction"] for r in records))
    body = f"""**PASS:** {len(records):,} scored observations stored in `flow_anomalies`, including normal observations for a complete scoring audit.

| Direction | Rows |
| --- | ---: |
| High | {counts.get('high', 0)} |
| Low | {counts.get('low', 0)} |
| Normal | {counts.get('normal', 0)} |

High means signed score >= +3; low means signed score <= -3; otherwise normal. `is_anomaly` is true only for high/low. Direction must agree with the signed residual, defined as actual minus prediction. Nonzero residuals below threshold are allowed to be normal.

The +/-3 threshold is a fixed heuristic in `{policy['policy_version']}`, frozen before forecast evaluation. It means three times the series' typical absolute training error, **not three standard deviations**. No p-value, probability, external event cause or guaranteed false-positive rate is claimed. Thresholds have not been tuned on held-out results. Bands from 9.5 and anomaly thresholds serve different purposes.

Every row stores `actual_value_snapshot`, exact signed residual, signed dimensionless score, direction, flag, forecast ID and UTC timestamp. The forecast links to the stable summary and its training/configuration-based model version. Scales, pair traces and full hashes remain in immutable run evidence. {len(scores)-len(records)} observations lack enough calibration and are explicitly unscored, not assigned zero scores.

Transactional insert-only persistence checked the live mart against the snapshot, verified stored forecasts and schema constraints, and refused conflicting historical scores. First invocation inserted {first['inserted']:,} rows; its repeat inserted zero and preserved IDs, scores and timestamps. No trade fact, mart value or historical score was overwritten.

Run `{manifest['run_id']}`. Reproduce: `py -m analytics.store_anomalies`.
"""
    output = complete(10, "anomaly_storage", "thresholds and stored anomaly rows", body,
                      {"run_id": manifest["run_id"], "direction_counts": counts, "thresholds": {"high": "3", "low": "-3"},
                       "classified_scores_sha256": digest(json_bytes(records)), "storage": first,
                       "repeat_check": repeat, "repeat_pass": True}, folder=folder)
    print(f"Phase 9.10 PASS: {len(records):,} rows stored; {counts.get('high', 0)} high, {counts.get('low', 0)} low, "
          f"{counts.get('normal', 0)} normal; repeat unchanged.")
    return output


if __name__ == "__main__":
    run()
