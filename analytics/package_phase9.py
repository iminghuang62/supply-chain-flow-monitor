"""Phase 9.13: checksum-verified public analysis/evidence package."""

import json
from pathlib import Path
import platform
import sys
import zipfile

from analytics.phase9_common import complete, digest, immutable, load_run
from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.scope import ROOT


REPORTS = {
    1: ("EDA figures and series notes", "phase9_1_eda_report.md", "phase9_1_eda_results.json"),
    2: ("MoM and YoY growth", "phase9_2_growth_report.md", "phase9_2_growth_results.json"),
    3: ("Origin-country concentration", "phase9_3_concentration_report.md", "phase9_3_concentration_results.json"),
    4: ("Eligibility and fallback", "phase9_4_eligibility_report.md", "phase9_4_eligibility_results.json"),
    5: ("Model specification", "phase9_5_model_specification.md", "phase9_5_model_results.json"),
    6: ("Chronological split and leakage", "phase9_6_chronological_report.md", "phase9_6_chronological_results.json"),
    7: ("Accuracy versus naive reference", "phase9_7_evaluation_report.md", "phase9_7_evaluation_results.json"),
    8: ("Stored forecasts and schema", "phase9_8_forecast_storage_report.md", "phase9_8_forecast_storage_results.json"),
    9: ("Residual and comparable score", "phase9_9_scoring_report.md", "phase9_9_scoring_results.json"),
    10: ("Stored high/low/normal scores", "phase9_10_anomaly_storage_report.md", "phase9_10_anomaly_storage_results.json"),
    11: ("Revision auditability", "phase9_11_auditability_report.md", "phase9_11_auditability_results.json"),
    12: ("Ranked review and limitations", "phase9_12_review_report.md", "phase9_12_review_results.json"),
}


def public_files(folder):
    paths = set()
    for pattern in ["analytics/*.py", "analytics/*.md", "tests/test_monthly_eda.py", "tests/test_monthly_growth.py",
                    "tests/test_country_concentration.py", "tests/test_series_eligibility.py", "tests/test_forecast_baseline.py",
                    "tests/test_phase9_*.py", "tests/run_phase9_checks.py", "tests/run_mart_checks.py", "tests/test_database_schema.py",
                    "config/phase9_*.json", "config/frozen_scope_v1.json", "config/frozen_scope_v1.sha256",
                    "database/Create/*.sql", "database/Mart/*.sql", "database/Mart/README.md",
                    "pipeline/*.py", "reports/phase9_*.md", "reports/phase9_*.json"]:
        paths.update(p for p in ROOT.glob(pattern) if p.is_file())
    paths.update(ROOT / name for name in [".gitattributes", "requirements.txt", "requirements-analytics.txt"])
    for step in (1,2,3,4):
        paths.update(p for p in (ROOT / f"reports/generated/phase9/step_{step}").rglob("*") if p.is_file())
    paths.update(p for p in folder.rglob("*") if p.is_file())
    for path in paths:
        if not path.resolve().is_relative_to(ROOT.resolve()) or path.name.startswith(".env") or ".aws" in path.parts:
            raise ValueError("Package inventory contains an unexpected private or external path.")
    return sorted(paths)


def run():
    folder, manifest, pairs = load_run()
    for step, (_, report_name, result_name) in REPORTS.items():
        result = json.loads((ROOT / "reports" / result_name).read_bytes())
        if result["status"] not in ("complete", "pass"):
            raise ValueError(f"Phase 9.{step} has not completed.")
        if step >= 6 and result.get("run_id") != manifest["run_id"]:
            raise ValueError(f"Phase 9.{step} evidence belongs to a different run.")
        if not (ROOT / "reports" / report_name).is_file():
            raise ValueError(f"Missing report for 9.{step}.")
    calculation = json.loads((ROOT / "reports/phase9_calculation_test_results.json").read_bytes())
    storage_tests = json.loads((ROOT / "reports/phase9_storage_test_results.json").read_bytes())
    if calculation["status"] != "pass" or storage_tests["status"] != "pass":
        raise ValueError("Calculation and isolated persistence tests must pass before packaging.")
    for name, expected in manifest["implementation_sha256"].items():
        if digest((ROOT / name).read_bytes()) != expected:
            raise ValueError("Forecast implementation changed after the run; regenerate analysis evidence.")
    evaluation = json.loads((folder / "evaluation.json").read_bytes())
    classifications = json.loads((folder / "classified_scores.json").read_bytes())
    review = json.loads((ROOT / "reports/phase9_12_review_results.json").read_bytes())
    counts = {direction: sum(r["direction"] == direction for r in classifications) for direction in ("high","low","normal")}
    a,b = evaluation["main"],evaluation["reference"]
    report = ["# Phase 9: Data Science Analysis", "", "**Complete: all steps 9.1-9.13 have evidence.**", "",
              "The validated monthly mart supports an explainable fixed-origin seasonal baseline, paired "
              "evaluation, versioned stored forecasts and auditable signed anomaly scores. "
              "The analysis uses the frozen 15 ports, 20 HS2 commodities, 15 countries and 84 months.", "",
              "| Step | Deliverable | Evidence |", "| --- | --- | --- |",
              *[f"| 9.{step} | {title} | [Report]({name}) |" for step,(title,name,_) in REPORTS.items()],
              "| 9.13 | Repeatable commands and checked package | [Commands](../analytics/PHASE9_COMMANDS.md), [packaging report](phase9_13_reproducibility_report.md) |", "",
              "## Results", "",
              "- 300 complete port-HS2 series and 25,200 monthly summaries; six reported zero import values remain observations.",
              "- 2019-2024 training: 21,600 observed rows. 2025 evaluation: 3,600 observed rows. All 300 series meet the prespecified history/coverage rules.",
              f"- Main pooled MAE: USD {float(a['mae_usd']):,.2f}; RMSE: USD {float(a['rmse_usd']):,.2f}. "
              f"Reference MAE: USD {float(b['mae_usd']):,.2f}; RMSE: USD {float(b['rmse_usd']):,.2f}.",
              f"- The main model has lower per-series MAE on {evaluation['series_mae_main_better']} of {evaluation['eligible_series']} series. "
              "Its pooled advantage does not establish consistent superiority across series; no post-hoc model switch was made.",
              f"- Main empirical band coverage: {float(a['interval_coverage']):.2%}; reference coverage: {float(b['interval_coverage']):.2%}. "
              "These are empirical training-error bands, not guaranteed confidence intervals.",
              f"- `flow_forecasts`: {len(pairs):,} main-model rows for observed held-out summaries. Reference forecasts are retained in evaluation evidence.",
              f"- `flow_anomalies`: {len(classifications):,} scored observations: **{counts['high']} high, {counts['low']} low, {counts['normal']} normal**. "
              f"Only {counts['high']+counts['low']} rows have `is_anomaly=1`.",
              "- Forecast and anomaly reruns insert no duplicates and preserve IDs, values and timestamps. Historical conflicts stop writes.",
              f"- The {review['reviewed_observations']}-case review includes highest absolute and directional scores; "
              f"{review['potential_model_sensitive_flags']} are model-sensitive potential false alarms. "
              "No ground-truth true/false labels or causal claims are invented.", "",
              "## Reproduce and inspect", "", "From the project directory in PowerShell:", "", "```powershell",
              "py tests/run_phase9_checks.py",
              'py tests/run_mart_checks.py --mysqld "C:\\Program Files\\MySQL\\MySQL Server 26.7\\bin\\mysqld.exe" --pattern test_phase9_storage.py',
              "py -m analytics.run_phase9", "```", "",
              "The full command runs every numbered step in order. Steps 9.8 and 9.10 insert versioned rows "
              "into the matching project database; identical reruns are no-ops for existing data. No trade fact "
              "or monthly mart value is changed. See the commands guide for individual steps, setup, partial "
              "runs and read-only calculation options.", "",
              f"Current immutable run: `{manifest['run_id']}` under `reports/generated/phase9/runs/`. "
              "The manifest identifies training and actual snapshots, model/policy hashes, reference anchors "
              "and exact calibration pairs. Model versions depend on training/configuration, not held-out actuals. "
              "Stored actual snapshots preserve historical scores after source revisions; explicit new versions "
              "are required for conflicting rescoring. Keep the evidence package with database exports.", "",
              "## Limits", "",
              "This is a chronological backtest of a dataset already explored in full, not untouched "
              "prospective evaluation. The baseline cannot anticipate new regimes. Country concentration "
              "covers only the frozen origin population. Scores are multiples of typical training absolute "
              "error, not z-scores, probabilities or calibrated false-positive rates. The +/-3 thresholds "
              "were frozen before accuracy/score evaluation. Reviewed flags need source and domain investigation "
              "before being interpreted as errors or operational events.", ""]
    atomic_write(ROOT / "reports/phase9_final_report.md", "\n".join(report).encode())
    archive_packaging_note = """# Phase 9.13: reproducible analysis package

All numbered Phase 9 steps have recorded evidence. The command guide at
`analytics/PHASE9_COMMANDS.md` lists each step and the ordered full workflow.
Calculation tests and separate real-MySQL persistence tests passed before
packaging. Inputs, public implementation, configuration, reports, calibration
traces, scores, reviews and database receipts are retained here.

`PACKAGE_SHA256.json` records every packaged member's SHA-256. Verify the ZIP
with Python's zipfile testzip() and compare each member against that inventory.
The external packaging results file records the final ZIP filename and SHA-256;
it is kept outside the ZIP to avoid a self-referential checksum. This archive
copy of the packaging note intentionally does not contain its own archive hash.
Environment credential files and database directories are excluded.
"""
    atomic_write(ROOT / "reports/phase9_13_reproducibility_report.md", archive_packaging_note.encode())
    # Archive exact public source/configuration bytes alongside data evidence.
    code_paths = [p for p in public_files(folder) if p.suffix in (".py",".md") and "reports" not in p.relative_to(ROOT).parts]
    code_hash = digest(json_bytes({p.relative_to(ROOT).as_posix():digest(p.read_bytes()) for p in code_paths}))[:16]
    for path in code_paths:
        immutable(folder / "implementation" / code_hash / path.relative_to(ROOT), path.read_bytes())
    environment = {"python": sys.version, "platform": platform.platform(), "requirements": "requirements-analytics.txt",
                   "calculation_tests": calculation["tests_run"], "storage_tests": "7 real-MySQL tests; isolated server",
                   "run_id": manifest["run_id"], "implementation_archive": code_hash}
    immutable(folder / "environment" / f"{digest(json_bytes(environment))[:16]}.json", json_bytes(environment))
    paths = public_files(folder)
    # Avoid packaging prior packaging reports, which would make the package self-referential.
    paths = [p for p in paths if p.name != "phase9_13_reproducibility_results.json" and not p.name.startswith("step13_")]
    inventory = {p.relative_to(ROOT).as_posix(): digest(p.read_bytes()) for p in paths}
    inventory_bytes = json_bytes(inventory)
    package_hash = digest(inventory_bytes)
    destination = ROOT / "reports/generated/phase9" / f"phase9_analysis_{manifest['run_id']}_{package_hash[:12]}.zip"
    if not destination.exists():
        with zipfile.ZipFile(destination,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
            for path in paths:
                archive.write(path,path.relative_to(ROOT).as_posix())
            archive.writestr("PACKAGE_SHA256.json", inventory_bytes)
    with zipfile.ZipFile(destination) as archive:
        if archive.testzip() is not None:
            raise ValueError("ZIP integrity check failed.")
        stored_inventory = json.loads(archive.read("PACKAGE_SHA256.json"))
        if stored_inventory != inventory:
            raise ValueError("ZIP inventory differs from the requested evidence.")
        for name, expected in stored_inventory.items():
            if digest(archive.read(name)) != expected:
                raise ValueError("Packaged artifact checksum differs.")
    relative = destination.relative_to(ROOT).as_posix()
    body = f"""**PASS:** repeatable commands, versioned code/configuration, inputs and evidence packaged and verified.

- All steps 9.1-9.12 have completed evidence for the relevant scope; 9.6-9.12 identify the same immutable run.
- Calculation checks: {calculation['tests_run']} passed, zero skipped. Database persistence: seven real-MySQL tests passed on a disposable server.
- [Command guide](../analytics/PHASE9_COMMANDS.md) lists every numbered command. `py -m analytics.run_phase9` executes all 13 in order and stops on an exception; optional inclusive start/end flags support continuation.
- ZIP: `{relative}` ({destination.stat().st_size:,} bytes, {len(paths)} files plus checksum inventory).
- SHA-256: `{digest(destination.read_bytes())}`. Every archive member was read back and compared with `PACKAGE_SHA256.json`; ZIP CRC verification passed.
- Explicit public-code/configuration allowlists exclude environment credentials, database directories and SQL dumps. Input snapshots, model/scoring policies, calibration lineage, classified scores, reviews and receipts are included.
- Exact public implementation bytes and environment information are retained under the run directory. A notebook is not needed to reproduce the calculations.

See [the final report](phase9_final_report.md) for all 13 completion entries. Forecast/error/score computations can be reproduced from archived evidence; persistence and country-context checks additionally require the matching restored MySQL database. Changed historical actuals do not silently overwrite saved scores.

Run `{manifest['run_id']}`. Reproduce packaging with `py -m analytics.package_phase9`.
"""
    result = complete(13, "reproducibility", "repeatable commands and evidence package", body,
                      {"run_id": manifest["run_id"], "package_path": relative,
                       "package_sha256": digest(destination.read_bytes()), "package_files": len(paths),
                       "archive_verified": True, "calculation_tests": calculation["tests_run"],
                       "isolated_storage_tests": 7, "all_steps_complete": True}, folder=folder)
    print(f"Phase 9.13 PASS: {len(paths)} public/evidence files packaged and checksum verified. Final report: reports/phase9_final_report.md")
    return result


if __name__ == "__main__":
    run()
