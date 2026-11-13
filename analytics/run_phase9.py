"""Run Phase 9 in order, with explicit inclusive start/end steps.

py -m analytics.run_phase9
py -m analytics.run_phase9 --from-step 6 --to-step 13
"""

import argparse
import importlib


STEPS = {
    1: "explore_monthly_mart", 2: "monthly_growth", 3: "country_concentration",
    4: "series_eligibility", 5: "forecast_baseline", 6: "chronological_forecasts",
    7: "evaluate_forecasts", 8: "store_forecasts", 9: "anomaly_scoring",
    10: "store_anomalies", 11: "audit_analysis", 12: "review_anomalies", 13: "package_phase9",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-step", type=int, choices=range(1,14), default=1)
    parser.add_argument("--to-step", type=int, choices=range(1,14), default=13)
    args = parser.parse_args()
    if args.from_step > args.to_step:
        parser.error("Start step must not exceed end step.")
    for number in range(args.from_step, args.to_step + 1):
        print(f"Running Phase 9.{number}: {STEPS[number]}", flush=True)
        importlib.import_module("analytics." + STEPS[number]).run()


if __name__ == "__main__":
    main()
