"""Phase 9.1: reproducible, read-only exploration of the frozen monthly mart.

Run from the project directory: py -m analytics.explore_monthly_mart
"""

import csv
from datetime import datetime, timezone
import hashlib
import io
import itertools
import json
import math
from pathlib import Path
from statistics import mean

from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.mysql_connection import connect_project_database
from pipeline.scope import ROOT, load_frozen_scope


OUTPUT = Path("reports/generated/phase9/step_1")
WINDOW = 6
SHIFT_THRESHOLD = 2.0


def correlation(pairs):
    if len(pairs) < 12:
        return None
    left, right = zip(*pairs)
    a, b = mean(left), mean(right)
    numerator = sum((x - a) * (y - b) for x, y in pairs)
    denominator = math.sqrt(sum((x - a) ** 2 for x in left) * sum((y - b) ** 2 for y in right))
    return numerator / denominator if denominator else None


def seasonality(months, values):
    """Normalize each complete, nonzero year by its own annual monthly mean."""
    years = {}
    for month, value in zip(months, values):
        years.setdefault(month[:4], {})[int(month[5:])] = value
    buckets = [[] for _ in range(12)]
    for entries in years.values():
        if set(entries) != set(range(1, 13)) or any(v is None for v in entries.values()):
            continue
        average = mean(entries.values())
        if average == 0:
            continue
        for month, value in entries.items():
            buckets[month - 1].append(float(value / average))
    return [mean(bucket) if bucket else None for bucket in buckets]


def series_notes(months, values):
    if len(months) != len(values):
        raise ValueError("Month and value lengths differ.")
    observed = [i for i, value in enumerate(values) if value is not None]
    lag_pairs = [(math.log1p(values[i]), math.log1p(values[i - 12]))
                 for i in range(12, len(values))
                 if values[i] is not None and values[i - 12] is not None]
    # Candidate screen only: ratio of geometric means of (USD + 1), using
    # six observed calendar months on each side. This is not a significance test.
    best = None
    for i in range(WINDOW, len(values) - WINDOW + 1):
        before, after = values[i - WINDOW:i], values[i:i + WINDOW]
        if any(v is None for v in (*before, *after)):
            continue
        change = mean(math.log1p(v) for v in after) - mean(math.log1p(v) for v in before)
        candidate = (abs(change), i, change)
        if best is None or candidate[0] > best[0]:
            best = candidate
    first = values[:12]
    last = values[-12:]
    first_mean = mean(first) if len(first) == 12 and all(v is not None for v in first) else None
    last_mean = mean(last) if len(last) == 12 and all(v is not None for v in last) else None
    return {
        "observed_months": len(observed), "missing_months": len(values) - len(observed),
        "zero_months": sum(v == 0 for v in values if v is not None),
        "missing_month_list": ";".join(m for m, v in zip(months, values) if v is None),
        "first_observed_month": months[observed[0]] if observed else None,
        "last_observed_month": months[observed[-1]] if observed else None,
        "total_import_value_usd": sum(v for v in values if v is not None),
        "first_12_calendar_month_mean_usd": first_mean,
        "last_12_calendar_month_mean_usd": last_mean,
        "last_to_first_12_month_mean_ratio": float(last_mean / first_mean)
            if first_mean is not None and first_mean > 0 and last_mean is not None else None,
        "lag12_log1p_correlation": correlation(lag_pairs),
        "lag12_observed_pairs": len(lag_pairs),
        "largest_shift_month": months[best[1]] if best else None,
        "largest_shift_log_change": best[2] if best else None,
        "largest_shift_geomean_plus_one_ratio": math.exp(best[2]) if best else None,
        "level_shift_review_flag": bool(best and best[0] >= math.log(SHIFT_THRESHOLD)),
    }


def csv_bytes(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def read_mart(scope):
    connection = connect_project_database()
    try:
        connection.start_transaction(isolation_level="REPEATABLE READ", consistent_snapshot=True, readonly=True)
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute("""SELECT m.summary_id, p.port_code, p.port_name,
                h.hs2_code, h.hs2_description, t.report_year, t.report_month,
                m.total_general_import_value, m.observed_country_count,
                m.vessel_weight_observed_count, m.air_weight_observed_count,
                m.container_weight_observed_count, m.refreshed_at
                FROM port_commodity_monthly m
                JOIN ports p USING(port_id) JOIN commodities h USING(commodity_id)
                JOIN time_periods t USING(period_id)
                ORDER BY p.port_code, h.hs2_code, t.report_year, t.report_month""")
            rows = cursor.fetchall()
            cursor.execute("SELECT COUNT(*) FROM port_commodity_monthly")
            if len(rows) != cursor.fetchone()["COUNT(*)"]:
                raise ValueError("Mart dimension joins omitted rows.")
        seen = set()
        for row in rows:
            row["period"] = f"{row.pop('report_year'):04d}-{row.pop('report_month'):02d}"
            key = (row["port_code"], row["hs2_code"], row["period"])
            if (key in seen or key[0] not in scope.ports or key[1] not in scope.hs2_codes
                    or key[2] not in scope.months):
                raise ValueError("Duplicate or out-of-scope mart group.")
            seen.add(key)
            value = row.pop("total_general_import_value")
            if value is None or value < 0:
                raise ValueError("Observed import values must be nonnegative and non-NULL.")
            row["import_value_usd"] = int(value)
        if not rows:
            raise ValueError("Build and validate the Phase 8 mart first.")
        return rows
    finally:
        connection.rollback()
        connection.close()


def plot_figures(folder, scope, panel, notes, seasonal):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.colors import ListedColormap, BoundaryNorm

    plt.rcParams.update({"font.size": 9, "axes.spines.top": False, "axes.spines.right": False})
    months = scope.months
    ticks = list(range(0, len(months), 12))
    keys = list(panel)
    totals = [sum(panel[k][i] for k in keys if panel[k][i] is not None) for i in range(len(months))]
    fig, ax = plt.subplots(figsize=(11, 4))
    ax.plot(range(len(months)), [v / 1e9 for v in totals], color="#156f9b", linewidth=1.8)
    ax.set(xticks=ticks, xticklabels=[months[i] for i in ticks], ylabel="Observed import value (USD billions)",
           title="Monthly import value across the frozen ports and HS2 commodities")
    ax.grid(axis="y", alpha=.2)
    fig.tight_layout(); fig.savefig(folder / "monthly_import_trend.png", dpi=160); plt.close(fig)

    coverage = [[0 if v is None else 1 if v == 0 else 2 for v in panel[k]] for k in keys]
    fig, ax = plt.subplots(figsize=(11, 6))
    cmap = ListedColormap(["#d9d9d9", "#efb64e", "#156f9b"])
    image = ax.imshow(coverage, aspect="auto", interpolation="nearest", cmap=cmap,
                      norm=BoundaryNorm([-.5, .5, 1.5, 2.5], 3))
    ax.set(xticks=ticks, xticklabels=[months[i] for i in ticks], ylabel="Port-HS2 series (frozen order)",
           title="Coverage: missing months remain distinct from reported zero")
    fig.colorbar(image, ax=ax, ticks=[0, 1, 2]).ax.set_yticklabels(["Missing", "Observed zero", "Observed positive"])
    fig.tight_layout(); fig.savefig(folder / "month_coverage.png", dpi=160); plt.close(fig)

    fig, ax = plt.subplots(figsize=(10, 6))
    seasonal_image = ax.imshow([[float("nan") if v is None else v for v in seasonal[k]] for k in keys],
                              aspect="auto", interpolation="nearest", cmap="RdBu_r", vmin=0, vmax=2)
    ax.set(xticks=range(12), xticklabels=range(1, 13), xlabel="Calendar month", ylabel="Port-HS2 series (frozen order)",
           title="Seasonal profiles: mean ratio to each complete year's monthly mean")
    fig.colorbar(seasonal_image, ax=ax, extend="max", label="Ratio (1 = annual monthly mean; scale clipped at 2)")
    fig.tight_layout(); fig.savefig(folder / "seasonal_profiles.png", dpi=160); plt.close(fig)

    with PdfPages(folder / "all_series_trends.pdf") as pdf:
        for start in range(0, len(keys), 12):
            fig, axes = plt.subplots(4, 3, figsize=(12, 10))
            for ax, key in zip(axes.flat, keys[start:start + 12]):
                values = [float("nan") if v is None else v / 1e6 for v in panel[key]]
                ax.plot(range(len(months)), values, linewidth=1, color="#156f9b")
                note = notes[key]
                if note["level_shift_review_flag"]:
                    ax.axvline(months.index(note["largest_shift_month"]), color="#b95437", linestyle=":")
                ax.set(title=f"Port {key[0]} | HS2 {key[1]}", ylabel="USD millions",
                       xticks=ticks[::2], xticklabels=[months[i][:4] for i in ticks[::2]])
                ax.grid(axis="y", alpha=.15)
            for ax in list(axes.flat)[len(keys[start:start + 12]):]:
                ax.set_visible(False)
            fig.suptitle("Observed monthly imports | dotted line: candidate level shift, not a confirmed break")
            fig.tight_layout(rect=(0, 0, 1, .97)); pdf.savefig(fig); plt.close(fig)


def run():
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env", override=False)
    scope = load_frozen_scope()
    rows = read_mart(scope)
    snapshot = csv_bytes(rows)
    panel = {key: [None] * len(scope.months) for key in itertools.product(scope.ports, scope.hs2_codes)}
    lookup = {month: i for i, month in enumerate(scope.months)}
    labels = {}
    for row in rows:
        key = (row["port_code"], row["hs2_code"])
        panel[key][lookup[row["period"]]] = row["import_value_usd"]
        labels[key] = (row["port_name"], row["hs2_description"])
    notes = {key: series_notes(scope.months, values) for key, values in panel.items()}
    seasonal = {key: seasonality(scope.months, values) for key, values in panel.items()}
    totals = [sum(values[i] for values in panel.values() if values[i] is not None)
              for i in range(len(scope.months))]
    low, high = min(range(len(totals)), key=totals.__getitem__), max(range(len(totals)), key=totals.__getitem__)
    ratios = [note["last_to_first_12_month_mean_ratio"] for note in notes.values()]
    seasonal_means = [mean(profile[i] for profile in seasonal.values() if profile[i] is not None)
                      if any(profile[i] is not None for profile in seasonal.values()) else None for i in range(12)]
    seasonal_available = [i for i, value in enumerate(seasonal_means) if value is not None]
    table = [{"port_code": k[0], "hs2_code": k[1],
              "port_name": labels.get(k, (None, None))[0],
              "hs2_description": labels.get(k, (None, None))[1], **notes[k]} for k in panel]
    folder = ROOT / OUTPUT
    folder.mkdir(parents=True, exist_ok=True)
    atomic_write(folder / "mart_snapshot.csv", snapshot)
    atomic_write(folder / "series_notes.csv", csv_bytes(table))
    seasonal_table = [{"port_code": k[0], "hs2_code": k[1],
                       **{f"month_{i+1:02d}_ratio": v for i, v in enumerate(seasonal[k])}} for k in panel]
    atomic_write(folder / "seasonal_profiles.csv", csv_bytes(seasonal_table))
    ranked = sorted((row for row in table if row["level_shift_review_flag"]),
                    key=lambda r: abs(r["largest_shift_log_change"]), reverse=True)
    # Keep the header even if no candidates pass the screen.
    atomic_write(folder / "level_shift_candidates.csv", csv_bytes(ranked) if ranked else csv_bytes(table[:1]).split(b"\r\n", 1)[0] + b"\r\n")
    plot_figures(folder, scope, panel, notes, seasonal)
    metadata = {"phase": "9.1", "status": "complete", "checked_at_utc": datetime.now(timezone.utc).isoformat(),
                "scope_version": scope.scope_version, "scope_sha256": scope.sha256,
                "input_csv_sha256": hashlib.sha256(snapshot).hexdigest(), "source_table": "port_commodity_monthly",
                "target": "total_general_import_value", "unit": "USD", "read_only": True,
                "series": len(panel), "months": len(scope.months), "observed_rows": len(rows),
                "expected_groups": len(panel) * len(scope.months),
                "missing_groups": sum(n["missing_months"] for n in notes.values()),
                "observed_zero_groups": sum(n["zero_months"] for n in notes.values()),
                "complete_series": sum(n["missing_months"] == 0 for n in notes.values()),
                "level_shift_review_candidates": len(ranked),
                "level_shift_screen": {"window_months_each_side": WINDOW, "minimum_fold_change": SHIFT_THRESHOLD,
                    "formula": "mean(log1p(next 6 USD values)) - mean(log1p(previous 6 USD values))",
                    "interpretation": "descriptive candidates only; not a statistical break test"},
                "descriptive_findings": {
                    "lowest_month": scope.months[low], "lowest_month_import_usd": totals[low],
                    "highest_month": scope.months[high], "highest_month_import_usd": totals[high],
                    "series_last12_above_first12": sum(r is not None and r > 1 for r in ratios),
                    "series_last12_below_first12": sum(r is not None and r < 1 for r in ratios),
                    "mean_seasonal_ratios_equal_series_weight": seasonal_means,
                },
                "artifacts": [(OUTPUT / name).as_posix() for name in (
                    "mart_snapshot.csv", "series_notes.csv", "seasonal_profiles.csv", "level_shift_candidates.csv",
                    "monthly_import_trend.png", "month_coverage.png", "seasonal_profiles.png", "all_series_trends.pdf")]}
    atomic_write(ROOT / "reports/phase9_1_eda_results.json", json_bytes(metadata))
    report = ["# Phase 9.1: monthly mart exploration", "", "**Complete: read-only exploratory analysis.**", "",
              f"Source: `{metadata['source_table']}`. Measure: general import value, USD.", "",
              "| Coverage check | Result |", "| --- | ---: |",
              *[f"| {label} | {metadata[field]:,} |" for label, field in (
                  ("Port-HS2 series", "series"), ("Calendar months", "months"), ("Observed rows", "observed_rows"),
                  ("Missing groups", "missing_groups"), ("Observed zero groups", "observed_zero_groups"),
                  ("Complete series", "complete_series"), ("Candidate level shifts for review", "level_shift_review_candidates"))],
              "", "## Descriptive observations", "",
              f"Across the frozen scope, the lowest observed monthly total is {scope.months[low]} (${totals[low] / 1e9:.2f} billion), and the highest is {scope.months[high]} (${totals[high] / 1e9:.2f} billion). These totals describe the selected scope, not all US imports.", "",
              f"The last 12-calendar-month mean exceeds the first 12-month mean in {sum(r is not None and r > 1 for r in ratios)} series and is lower in {sum(r is not None and r < 1 for r in ratios)} series. This endpoint comparison summarizes change; it does not imply a smooth trend.", "",
              (f"Averaging normalized seasonal profiles equally across series, the strongest month is {max(seasonal_available, key=lambda i: seasonal_means[i]) + 1:02d} and the weakest is {min(seasonal_available, key=lambda i: seasonal_means[i]) + 1:02d}. Individual profiles differ, and these descriptive profiles do not establish a forecasting advantage."
               if seasonal_available else "No complete nonzero annual profiles are available for seasonal comparison."), "",
              f"The level-shift screen flags {len(ranked)} series for review. The table below lists the largest ratios in either direction; those flags do not establish why a shift occurred or whether it should be considered anomalous.", "",
              "## Figures and series notes", "",
              "- [Monthly totals](generated/phase9/step_1/monthly_import_trend.png): observed values across the frozen scope, USD billions.",
              "- [Coverage](generated/phase9/step_1/month_coverage.png): missing, observed zero and observed positive are separate states.",
              "- [Seasonal profiles](generated/phase9/step_1/seasonal_profiles.png): each complete nonzero year is divided by its own monthly mean before averaging by calendar month. Missing or all-zero years are excluded; unavailable ratios remain missing.",
              "- [All 300 series](generated/phase9/step_1/all_series_trends.pdf): one panel per frozen port-HS2 series; gaps stay gaps. Dotted lines mark review candidates.",
              "- [Series notes](generated/phase9/step_1/series_notes.csv): coverage, zero counts, first/last observed dates, first/last 12-calendar-month means, lag-12 log1p correlation and strongest level-shift screen per series.",
              "- [Seasonal values](generated/phase9/step_1/seasonal_profiles.csv) and [level-shift candidates](generated/phase9/step_1/level_shift_candidates.csv).", "",
              "## Interpretation rules", "",
              "Trend comparison uses the first and last 12 calendar months only when both windows are complete. If the first window's mean is zero, its ratio is undefined, not infinity.", "",
              "Lag-12 correlation pairs observed values exactly 12 calendar months apart after log1p transformation; it requires at least 12 pairs and nonzero variance. It is descriptive: persistence or trend can also create correlation, so it does not prove seasonality.", "",
              "The level-shift screen compares geometric means of (USD + 1) for six consecutive observed months before and after each eligible boundary. The largest absolute log change per series is flagged if the ratio is at least 2 or at most 0.5. The boundary month is the first month after the split. This is a transparent heuristic, not a confirmed structural break, significance test, anomaly model or causal explanation. Near-zero values can produce large ratios. Selection across many boundaries can produce false alarms.", "",
              "### Strongest candidate level shifts", "", "| Port | HS2 | Boundary month | After/before geometric-mean ratio (USD + 1) |",
              "| --- | --- | --- | ---: |",
              *[f"| {r['port_code']} | {r['hs2_code']} | {r['largest_shift_month']} | {r['largest_shift_geomean_plus_one_ratio']:.4g} |" for r in ranked[:10]],
              "", "## Reproducibility and next steps", "", "Run from the project directory in PowerShell:", "",
              "```powershell", "py -m analytics.explore_monthly_mart", "```", "",
              "Install plotting dependencies if needed with `py -m pip install -r requirements-analytics.txt`.", "",
              f"Scope hash: `{scope.sha256}`. Input CSV hash: `{metadata['input_csv_sha256']}`. The exported [mart snapshot](generated/phase9/step_1/mart_snapshot.csv) and [run metadata](phase9_1_eda_results.json) identify the analyzed inputs. Generated figures and detailed CSVs are local artifacts under `reports/generated/phase9/step_1/`; package that directory when sharing the report.", "",
              "This exploration describes the full frozen 2019-2025 window. It has not trained a model, performed held-out evaluation, or written forecast/anomaly rows. For the later evaluation, specify the split and baseline independently, fit transformations and thresholds on training data only, and do not tune them using held-out outcomes or the full-window review candidates. No future or missing months have been manufactured as zero-valued actuals. Growth rates, country concentration, eligibility, forecasting and anomaly scoring remain later Phase 9 steps.", ""]
    atomic_write(ROOT / "reports/phase9_1_eda_report.md", "\n".join(report).encode("utf-8"))
    print(f"Phase 9.1 complete: {len(panel)} series, {len(rows):,} observed months, "
          f"{metadata['missing_groups']} missing, {metadata['observed_zero_groups']} reported zeros.")
    print(f"Figures and CSVs: {OUTPUT}; report: reports/phase9_1_eda_report.md")
    return metadata


if __name__ == "__main__":
    run()
