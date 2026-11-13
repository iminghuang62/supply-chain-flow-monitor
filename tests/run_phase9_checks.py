"""Run all database-free Phase 9 calculation and leakage tests."""

from datetime import datetime, timezone
import io
import json
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PATTERNS = ["test_monthly_eda.py", "test_monthly_growth.py", "test_country_concentration.py",
            "test_series_eligibility.py", "test_forecast_baseline.py", "test_phase9_chronological.py",
            "test_phase9_evaluation.py", "test_phase9_scoring.py", "test_phase9_audit.py"]


def main():
    suite = unittest.TestSuite()
    loader = unittest.TestLoader()
    for pattern in PATTERNS:
        suite.addTests(loader.discover(str(ROOT / "tests"), pattern=pattern))
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    output = stream.getvalue()
    print(output)
    status = "pass" if result.wasSuccessful() and not result.skipped else "fail"
    record = {"phase": "9 calculation tests", "status": status,
              "checked_at_utc": datetime.now(timezone.utc).isoformat(),
              "tests_run": result.testsRun, "skipped": len(result.skipped),
              "failures": len(result.failures), "errors": len(result.errors), "output": output}
    (ROOT / "reports/phase9_calculation_test_results.json").write_text(json.dumps(record,indent=2)+"\n",encoding="utf-8")
    return 0 if status == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
