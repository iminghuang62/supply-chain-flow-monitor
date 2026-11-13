"""Phase 9.7: paired held-out point accuracy and empirical interval coverage."""

from collections import defaultdict
from decimal import Decimal, localcontext

from analytics.explore_monthly_mart import csv_bytes
from analytics.phase9_common import complete, immutable, load_run
from pipeline.extract_mvp import json_bytes


def metrics(rows, name):
    if not rows:
        raise ValueError("No eligible paired observations to evaluate.")
    with localcontext() as context:
        context.prec = 65
        residuals = [Decimal(r["actual_value_snapshot"]) - Decimal(r[name]["predicted_value"]) for r in rows]
        n = len(residuals)
        bounded = [r for r in rows if r[name]["prediction_lower_bound"] is not None
                   and r[name]["prediction_upper_bound"] is not None]
        inside = sum(Decimal(r[name]["prediction_lower_bound"]) <= Decimal(r["actual_value_snapshot"])
                     <= Decimal(r[name]["prediction_upper_bound"]) for r in bounded)
        widths = [Decimal(r[name]["prediction_upper_bound"]) - Decimal(r[name]["prediction_lower_bound"]) for r in bounded]
        return {"observations": n,
                "mae_usd": str(sum(abs(e) for e in residuals) / n),
                "rmse_usd": str((sum(e * e for e in residuals) / n).sqrt()),
                "bias_actual_minus_predicted_usd": str(sum(residuals) / n),
                "interval_observations": len(bounded), "interval_covered_observations": inside,
                "interval_coverage": str(Decimal(inside) / len(bounded)) if bounded else None,
                "mean_interval_width_usd": str(sum(widths) / len(widths)) if widths else None}


def evaluate(pairs):
    seen = set()
    for row in pairs:
        if row["summary_id"] in seen:
            raise ValueError("Duplicate target in evaluation.")
        seen.add(row["summary_id"])
        if any(row[name]["predicted_value"] is None for name in ("main", "reference")):
            raise ValueError("Evaluation requires a matched main/reference pair.")
    rows = [r for r in pairs if r["series_evaluation_eligible"]]
    main, reference = metrics(rows, "main"), metrics(rows, "reference")
    groups = defaultdict(list)
    for row in rows:
        groups[(row["port_code"], row["hs2_code"])].append(row)
    series = []
    wins = ties = losses = 0
    for (port, hs2), entries in sorted(groups.items()):
        a, b = metrics(entries, "main"), metrics(entries, "reference")
        x, y = Decimal(a["mae_usd"]), Decimal(b["mae_usd"])
        verdict = "main_better" if x < y else "reference_better" if x > y else "tie"
        wins += x < y; losses += x > y; ties += x == y
        series.append({"port_code": port, "hs2_code": hs2,
                       **{f"main_{k}": v for k, v in a.items()},
                       **{f"reference_{k}": v for k, v in b.items()}, "mae_comparison": verdict})
    horizons = []
    for horizon in sorted({r["main"]["horizon_months"] for r in rows}):
        entries = [r for r in rows if r["main"]["horizon_months"] == horizon]
        horizons.append({"horizon_months": horizon,
                         **{f"main_{k}": v for k, v in metrics(entries, "main").items()},
                         **{f"reference_{k}": v for k, v in metrics(entries, "reference").items()}})
    improvement = ((Decimal(reference["mae_usd"]) - Decimal(main["mae_usd"]))
                   / Decimal(reference["mae_usd"]) * 100) if Decimal(reference["mae_usd"]) else None
    return {"eligible_series": len(groups), "paired_observations": len(rows),
            "excluded_ineligible_observations": len(pairs) - len(rows),
            "main": main, "reference": reference, "main_mae_improvement_pct": str(improvement) if improvement is not None else None,
            "series_mae_main_better": wins, "series_mae_reference_better": losses, "series_mae_tied": ties}, series, horizons


def run():
    folder, manifest, pairs = load_run()
    result, series, horizons = evaluate(pairs)
    immutable(folder / "evaluation.json", json_bytes(result))
    immutable(folder / "evaluation_by_series.csv", csv_bytes(series))
    immutable(folder / "evaluation_by_horizon.csv", csv_bytes(horizons))
    a, b = result["main"], result["reference"]
    body = f"""**Complete:** paired chronological evaluation on {result['paired_observations']:,} observed 2025 actuals across {result['eligible_series']} eligible series.

| Metric | Seasonal/fallback baseline | Last-observed reference |
| --- | ---: | ---: |
| MAE (USD) | {Decimal(a['mae_usd']):,.2f} | {Decimal(b['mae_usd']):,.2f} |
| RMSE (USD) | {Decimal(a['rmse_usd']):,.2f} | {Decimal(b['rmse_usd']):,.2f} |
| Bias, actual minus predicted (USD) | {Decimal(a['bias_actual_minus_predicted_usd']):,.2f} | {Decimal(b['bias_actual_minus_predicted_usd']):,.2f} |
| Actuals with bounds | {a['interval_observations']} | {b['interval_observations']} |
| Empirical coverage | {Decimal(a['interval_coverage'] or '0'):.2%} | {Decimal(b['interval_coverage'] or '0'):.2%} |
| Mean band width (USD) | {Decimal(a['mean_interval_width_usd'] or '0'):,.2f} | {Decimal(b['mean_interval_width_usd'] or '0'):,.2f} |

MAE = mean(abs(actual - prediction)); RMSE = sqrt(mean((actual - prediction)^2)). Positive bias means underprediction. Each paired observed month gets equal weight. Large-dollar series can dominate pooled USD metrics; per-series results are provided separately. Zero actuals remain in all dollar-error metrics. No percentage-error metric divides by zero.

By per-series MAE, the main baseline wins {result['series_mae_main_better']} series, loses {result['series_mae_reference_better']} and ties {result['series_mae_tied']}. Main pooled MAE improvement versus reference: {result['main_mae_improvement_pct']}%. Negative improvement means the reference is better. The seasonal baseline is retained as the prespecified explainable method; no post-hoc switch or parameter tuning is performed.

Both models use the same fixed 2024-12 origin and identical observed eligible targets. Interval coverage uses only rows with both bounds, with availability shown above. Empirical bands are not guaranteed 90% intervals; observed coverage is a diagnostic. No actuals were invented, imputed, or dropped because they were zero. This is a backtest on an already explored dataset, not untouched prospective validation.

Run `{manifest['run_id']}`. Detailed `evaluation_by_series.csv`, `evaluation_by_horizon.csv` and `evaluation.json` are retained in its immutable evidence directory. No database writes. Reproduce: `py -m analytics.evaluate_forecasts`.
"""
    output = complete(7, "evaluation", "forecast accuracy versus naive reference", body,
                      {"run_id": manifest["run_id"], **result, "database_writes": 0}, folder=folder)
    print(f"Phase 9.7 complete: main MAE ${Decimal(a['mae_usd']):,.2f}; reference ${Decimal(b['mae_usd']):,.2f}; "
          f"main better on {result['series_mae_main_better']}/{result['eligible_series']} series.")
    return output


if __name__ == "__main__":
    run()
