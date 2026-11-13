"""Phase 9.12: review top flags against history, a reference and country facts."""

from collections import Counter, defaultdict
import csv
from decimal import Decimal
import io
import json
from statistics import mean

from analytics.anomaly_scoring import score_observation, classify_score
from analytics.explore_monthly_mart import csv_bytes
from analytics.phase9_common import complete, digest, immutable, load_run
from pipeline.extract_mvp import json_bytes
from pipeline.mysql_connection import connect_project_database
from pipeline.scope import ROOT


def run():
    from dotenv import load_dotenv
    folder, manifest, pairs = load_run()
    audit = json.loads((ROOT / "reports/phase9_11_auditability_results.json").read_bytes())
    if audit["run_id"] != manifest["run_id"]:
        raise ValueError("Audit the current run before reviewing anomalies.")
    meta = json.loads((ROOT / "reports/phase9_10_anomaly_storage_results.json").read_bytes())
    content = (folder / "classified_scores.json").read_bytes()
    if meta["run_id"] != manifest["run_id"] or digest(content) != meta["classified_scores_sha256"]:
        raise ValueError("Review classifications differ from persisted scoring evidence.")
    scores = json.loads(content)
    ranked = sorted((r for r in scores if r["is_anomaly"]),
                    key=lambda r: (-abs(Decimal(r["signed_score"])), -abs(Decimal(r["residual"])),
                                   r["port_code"], r["hs2_code"], r["period"]))
    if not ranked:
        raise ValueError("No flagged anomalies to review; record an empty-review outcome explicitly.")
    candidates = ranked[:20] + [r for r in ranked if r["direction"] == "high"][:5] + [r for r in ranked if r["direction"] == "low"][:5]
    selected, seen = [], set()
    for row in candidates:
        if row["summary_id"] not in seen:
            selected.append(row); seen.add(row["summary_id"])
    rank_map = {r["summary_id"]: i + 1 for i, r in enumerate(ranked)}
    selected.sort(key=lambda r: rank_map[r["summary_id"]])
    pair_map = {r["summary_id"]: r for r in pairs}
    calibration = json.loads((folder / "calibration_pairs.json").read_bytes())
    policy = json.loads((folder / "anomaly_policy.json").read_bytes())
    source = list(csv.DictReader(io.StringIO((folder / "mart_snapshot.csv").read_text(encoding="utf-8"))))
    history = defaultdict(dict)
    for row in source:
        history[(row["port_code"], row["hs2_code"])][row["period"]] = int(row["import_value_usd"])
    persistence = Counter((r["port_code"], r["hs2_code"], r["direction"]) for r in ranked)
    load_dotenv(ROOT / ".env", override=False)
    c = connect_project_database()
    contexts, reviews = {}, []
    try:
        c.start_transaction(consistent_snapshot=True, readonly=True)
        for row in selected:
            with c.cursor(dictionary=True) as cur:
                year, month = map(int, row["period"].split("-"))
                cur.execute("""SELECT c.country_code,c.country_name,f.general_import_value_usd,
                    s.file_path,r.pipeline_name,p.port_name,h.hs2_description
                    FROM trade_flows f JOIN countries c USING(country_id) JOIN ports p USING(port_id)
                    JOIN commodities h USING(commodity_id) JOIN time_periods t USING(period_id)
                    JOIN source_files s USING(source_file_id) JOIN pipeline_runs r ON r.run_id=s.run_id
                    WHERE p.port_code=%s AND h.hs2_code=%s AND t.report_year=%s AND t.report_month=%s
                    ORDER BY f.general_import_value_usd DESC,c.country_code""",
                    (row["port_code"], row["hs2_code"], year, month))
                facts = cur.fetchall()
            if not facts:
                raise ValueError("A reviewed observation has no current country-level facts.")
            fact_total = sum(int(f["general_import_value_usd"]) for f in facts)
            reconciled = fact_total == row["actual_value_snapshot"]
            key = (row["port_code"], row["hs2_code"])
            series = history[key]
            year_2023 = [v for m,v in series.items() if m.startswith("2023-")]
            year_2024 = [v for m,v in series.items() if m.startswith("2024-")]
            level_ratio = (mean(year_2024) / mean(year_2023)) if len(year_2023) == len(year_2024) == 12 and mean(year_2023) else None
            reference = pair_map[row["summary_id"]]["reference"]
            ref_score = score_observation(row["actual_value_snapshot"], reference["predicted_value"],
                [e["absolute_error_usd"] for e in calibration[reference["calibration_key"]]], policy)
            ref_direction = classify_score(ref_score["signed_score"], policy)["direction"] if ref_score["signed_score"] is not None else "unscored"
            risks = []
            if ref_direction == "normal":
                risks.append("model-sensitive flag: the naive-reference diagnostic is normal")
            if persistence[(*key, row["direction"])] >= 6:
                risks.append("persistent same-direction deviations: possible level change rather than isolated spike")
            if level_ratio is not None and (level_ratio >= 2 or level_ratio <= .5):
                risks.append("large recent training-level change: last-year baseline may lag a changing regime")
            if Decimal(row["training_scale_usd"]) <= 1:
                risks.append("USD 1 scale floor can amplify small absolute changes")
            if Decimal(row["predicted_value"]) == 0:
                risks.append("zero forecast anchor: percentage growth is undefined")
            if not risks:
                risks.append("unexplained statistical deviation; cannot infer a data error or causal event")
            top = facts[0]
            review = {"global_absolute_score_rank": rank_map[row["summary_id"]], **row,
                      "port_name": top["port_name"], "hs2_description": top["hs2_description"],
                      "country_fact_total_usd": fact_total, "country_facts_match_actual_snapshot": reconciled,
                      "top_country_code": top["country_code"], "top_country_name": top["country_name"],
                      "top_country_share_pct": str(Decimal(int(top["general_import_value_usd"])) * 100 / fact_total) if fact_total else None,
                      "reference_signed_score": ref_score["signed_score"], "reference_direction": ref_direction,
                      "same_direction_flagged_months_in_series": persistence[(*key, row["direction"])],
                      "training_2024_to_2023_mean_ratio": level_ratio,
                      "potential_false_alarm_or_model_risks": "; ".join(risks),
                      "review_disposition": "source arithmetic checked; true/false anomaly label unverified"}
            reviews.append(review)
            contexts[str(row["summary_id"])] = [{k: str(v) if isinstance(v, Decimal) else v for k,v in f.items()} for f in facts]
    finally:
        c.rollback(); c.close()
    immutable(folder / "ranked_anomalies.csv", csv_bytes([{"global_absolute_score_rank": i+1, **r} for i,r in enumerate(ranked)]))
    immutable(folder / "reviewed_anomalies.csv", csv_bytes(reviews))
    immutable(folder / "review_country_context.json", json_bytes(contexts))
    plot_review(folder, history, selected, pair_map)
    model_sensitive = sum(r["reference_direction"] == "normal" for r in reviews)
    persistent = sum(r["same_direction_flagged_months_in_series"] >= 6 for r in reviews)
    mismatch = sum(not r["country_facts_match_actual_snapshot"] for r in reviews)
    body = f"""**Complete:** reviewed {len(reviews)} observations: the highest 20 absolute scores, plus the five highest high and low flags where not already included.

There are {len(ranked)} flagged observations overall. Ranked scores are dimensionless training-error multiples, not probabilities. Reviews checked the forecast anchor/history, actual-minus-prediction arithmetic, current country contributions and source-file lineage, persistence across 2025, a recent training-level comparison and a prespecified naive-reference diagnostic.

- Country fact totals differing from the historical actual snapshot: **{mismatch}**.
- Reviewed flags that are normal under the last-observed reference's own training-only scale: **{model_sensitive}**.
- Reviewed flags in a series with at least six same-direction flagged months: **{persistent}**.

## Reviewed sample

| Global rank | Port | HS2 | Month | Direction | Signed score | Actual USD | Predicted USD | Review risks |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | --- |
"""
    for r in reviews:
        body += (f"| {r['global_absolute_score_rank']} | {r['port_code']} | {r['hs2_code']} | {r['period']} | "
                 f"{r['direction']} | {Decimal(r['signed_score']):.2f} | {r['actual_value_snapshot']:,} | "
                 f"{Decimal(r['predicted_value']):,.2f} | {r['potential_false_alarm_or_model_risks']} |\n")
    body += f"""
## Interpretation and possible false alarms

The strongest flag is port {reviews[0]['port_code']} ({reviews[0]['port_name']}), HS2 {reviews[0]['hs2_code']}, {reviews[0]['period']}: actual USD {reviews[0]['actual_value_snapshot']:,} versus expected USD {Decimal(reviews[0]['predicted_value']):,.2f}, score {Decimal(reviews[0]['signed_score']):.2f}. The country-level sum is checked above. That verifies the stored arithmetic, not the correctness of the original external reports or a causal explanation.

The {model_sensitive} reference-normal cases are **potential model-induced false alarms**: flagging depends on the baseline and error scale. The {persistent} persistent cases may reflect a sustained new trade level, for which repeating last year can repeatedly flag legitimate observations. A large 2024/2023 mean ratio identifies a recent training-level change for review; it is not a formal break test. Small scales, zero anchors and low-value series can also amplify scores. All such mechanisms are documented per observation in `reviewed_anomalies.csv`.

**Confirmed true/false labels remain unknown.** No labeled incidents, external event investigation or independent source verification is available. The report does not invent a confirmed false alarm or call legitimate trade changes data errors. Reference comparison is a review diagnostic only: no stored flag, model, threshold or held-out prediction was changed after inspecting these results. Investigate source records and operational context before taking action on a flag.

## Limitations and artifacts

The analysis covers only the frozen ports, commodities and 15 origin countries. It uses an already-explored 2025 backtest. Simple yearly repetition cannot anticipate policy changes, reporting shifts or evolving trends; the historical error scale can both suppress large-series changes and amplify stable-series changes. Thresholds have no calibrated false-positive guarantee, and reviewing many series creates multiple-comparison concerns. Current country context can diverge after a source revision; the archived actual and original score remain authoritative for historical reproduction.

The immutable run directory retains `ranked_anomalies.csv`, `reviewed_anomalies.csv`, `review_country_context.json`, and `review_series.png`. The figure shows the highest-ranked distinct series and marks the fixed training cutoff; the full ranked table includes all high and low flags. Run `{manifest['run_id']}`. No database rows changed. Reproduce: `py -m analytics.review_anomalies`.
"""
    result = complete(12, "review", "ranked anomaly review and limitations", body,
                      {"run_id": manifest["run_id"], "flagged_observations": len(ranked), "reviewed_observations": len(reviews),
                       "country_total_mismatches": mismatch, "potential_model_sensitive_flags": model_sensitive,
                       "persistent_deviation_examples": persistent, "confirmed_true_false_labels": "unknown; no ground truth",
                       "review_csv_sha256": digest(csv_bytes(reviews)), "database_writes": 0}, folder=folder)
    print(f"Phase 9.12 complete: {len(reviews)} top/directional cases reviewed; {model_sensitive} model-sensitive potential false alarms; {mismatch} country-total mismatches.")
    return result


def plot_review(folder, history, selected, pair_map):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    keys = list(dict.fromkeys((r["port_code"], r["hs2_code"]) for r in selected))[:6]
    fig, axes = plt.subplots(3, 2, figsize=(12, 10))
    for ax, key in zip(axes.flat, keys):
        months = sorted(history[key])
        values = [history[key][m] for m in months]
        unit = 1e9 if max(values) >= 1e9 else 1e6
        ax.plot(range(len(months)), [v/unit for v in values], color="#176f9b", label="Observed")
        targets = [r for r in pair_map.values() if (r["port_code"],r["hs2_code"]) == key]
        ax.plot([months.index(r["period"]) for r in targets], [float(r["main"]["predicted_value"])/unit for r in targets],
                color="#bd603a", linestyle="--", label="Seasonal expected")
        cutoff = sum(m <= "2024-12" for m in months) - .5
        ax.axvline(cutoff, color="#777", linestyle=":", linewidth=1)
        for r in selected:
            if (r["port_code"],r["hs2_code"]) == key:
                ax.scatter(months.index(r["period"]),r["actual_value_snapshot"]/unit,color="#a83232",s=18,zorder=3)
        ticks = list(range(0,len(months),24))
        ax.set(title=f"Port {key[0]} | HS2 {key[1]}", xticks=ticks,
               xticklabels=[months[i][:4] for i in ticks], ylabel="USD billions" if unit==1e9 else "USD millions")
        ax.grid(axis="y",alpha=.15)
    for ax in list(axes.flat)[len(keys):]:
        ax.set_visible(False)
    axes.flat[0].legend(fontsize=8)
    fig.suptitle("Reviewed anomaly series | dots: reviewed flags; vertical line: fixed training cutoff")
    fig.tight_layout(rect=(0,0,1,.96))
    # Same input generates the same named plot; CSV and input evidence remain immutable.
    fig.savefig(folder / "review_series.png",dpi=140)
    plt.close(fig)


if __name__ == "__main__":
    run()
