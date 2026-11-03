"""Offline country-selection checks with temporary synthetic source data."""

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from pipeline.rank_countries import fetch_batch, parse_batch, parse_catalog, rank_records, reconcile, run


HEADERS = ["CTY_CODE", "CTY_NAME", "GEN_VAL_YR", "YEAR", "MONTH", "PORT",
           "I_COMMODITY", "COMM_LVL", "SUMMARY_LVL"]


def source_row(country="1220", value="10", hs2="84", year="2019", port="0101", name="CANADA"):
    return [country, name, value, year, "12", port, hs2, "HS2", "DET"]


class CountryRankingTests(unittest.TestCase):
    def test_schedule_c_reference_and_duplicate_codes(self):
        text = "header\n1220 | Canada | CA\n5820 | Hong Kong | HK\n"
        catalog = parse_catalog(text)
        self.assertEqual(catalog["1220"], {"name": "Canada", "iso_code": "CA"})
        self.assertEqual(catalog["5820"]["iso_code"], "HK")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            parse_catalog(text + "1220 | Canada | CA\n")
        with self.assertRaises(ValueError):
            parse_catalog("invalid reference")

    def test_world_total_excluded_and_december_matches_monthly_baseline(self):
        rows, world = parse_batch([HEADERS, source_row("-", "30", name="TOTAL"),
                                   source_row(), source_row("2010", "20", name="MEXICO")], "0101", "2019", ["84"])
        self.assertEqual(len(rows), 2)
        self.assertEqual(world, {"84": 30})
        checks = reconcile(rows, world, {("0101", "84", "2019"): 30}, "0101", "2019")
        self.assertEqual(checks[0]["status"], "passed")
        self.assertNotIn("-", [r["country_code"] for r in rows])

    def test_wrong_month_scope_group_or_values_are_rejected(self):
        for index, value in [(0, "EU"), (2, None), (2, "-1"), (2, "1.5"), (3, "2024"),
                             (4, "11"), (5, "9999"), (6, "85"), (7, "HS4"), (8, "CGP")]:
            row = source_row()
            row[index] = value
            with self.subTest(index=index, value=value), self.assertRaises(ValueError):
                parse_batch([HEADERS, source_row("-", "10"), row], "0101", "2019", ["84"])

    def test_duplicates_and_missing_world_total_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            parse_batch([HEADERS, source_row("-"), source_row(), source_row()], "0101", "2019", ["84"])
        with self.assertRaisesRegex(ValueError, "totals"):
            parse_batch([HEADERS, source_row()], "0101", "2019", ["84"])

    def test_country_detail_and_ytd_must_both_match_monthly_value(self):
        rows, world = parse_batch([HEADERS, source_row("-", "20"), source_row(value="10")], "0101", "2019", ["84"])
        for value in [10, 20, 30]:
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "reconcile"):
                reconcile(rows, world, {("0101", "84", "2019"): value}, "0101", "2019")

    def test_rank_ties_exact_integers_and_reference_eligibility(self):
        amount = 10 ** 18 + 1
        records, _ = parse_batch([HEADERS, source_row("-", str(amount * 2)),
                                  source_row("2010", str(amount), name="MEXICO"),
                                  source_row("1220", str(amount))], "0101", "2019", ["84"])
        catalog = {"1220": {"name": "Canada", "iso_code": "CA"}, "2010": {"name": "Mexico", "iso_code": "MX"}}
        ranked = rank_records(records, catalog, ["2019"], ["0101"], ["84"], amount * 2)
        self.assertEqual([r["country_code"] for r in ranked], ["1220", "2010"])
        self.assertEqual(ranked[0]["gen_val_2019"], amount)
        self.assertEqual(ranked[0]["cumulative_share_pct"], 50)
        self.assertEqual(ranked[-1]["cumulative_share_pct"], 100)
        with self.assertRaisesRegex(ValueError, "Schedule C"):
            rank_records(records, {"1220": catalog["1220"]}, ["2019"], ["0101"], ["84"], amount * 2)
        with self.assertRaisesRegex(ValueError, "denominator"):
            rank_records(records, catalog, ["2019"], ["0101"], ["84"], 1)

    def test_zero_world_total_allows_no_country_records(self):
        rows, world = parse_batch([HEADERS, source_row("-", "0")], "0101", "2019", ["84"])
        self.assertEqual(rows, [])
        self.assertEqual(reconcile(rows, world, {("0101", "84", "2019"): 0}, "0101", "2019")[0]["status"], "passed")

    def test_network_errors_do_not_echo_authenticated_urls(self):
        class Session:
            def get(self, *args, **kwargs):
                raise requests.ConnectionError("URL includes test-only-credential")
        with patch("pipeline.rank_countries.time.sleep"), self.assertRaises(RuntimeError) as raised:
            fetch_batch(Session(), "0101", "2019", ["84"], "test-only-credential")
        self.assertNotIn("test-only-credential", str(raised.exception))

    def test_complete_selection_maximizes_coverage_and_reproduces_offline(self):
        settings = {"start_month": "2019-01", "end_month": "2023-12", "top_n": 15,
                    "ports_file": "config/selected_ports.json", "hs2_file": "config/selected_hs2.json",
                    "metric": "aggregate_general_import_value_usd",
                    "source_measure": "December GEN_VAL_YR, reconciled to the sum of monthly GEN_VAL_MO",
                    "eligibility": "individual Census Schedule C countries and areas", "tie_breaker": "country_code_ascending"}
        ports = [f"{100+i:04d}" for i in range(1, 16)]
        codes = [f"{i:02d}" for i in range(1, 21)]
        years = [str(y) for y in range(2019, 2024)]
        countries = {str(2000+i): {"name": f"COUNTRY {i}", "iso_code": f"X{chr(64+i)}"} for i in range(1, 22)}
        def fixture(session, port, year, hs2_codes, key):
            rows = []
            for hs2 in hs2_codes:
                multiplier = (int(port) - 100) * int(hs2) * 12
                rows.append(source_row("-", str(231 * multiplier), hs2, year, port, "WORLD"))
                rows.extend(source_row(str(2000+i), str(i * multiplier), hs2, year, port, f"COUNTRY {i}") for i in range(1, 22))
            return [HEADERS, *rows]

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "config").mkdir()
            (root / "reports").mkdir()
            config = root / "config/country_selection.json"
            config.write_text(json.dumps(settings))
            sources = []
            base_headers = ["I_COMMODITY", "I_COMMODITY_LDESC", "GEN_VAL_MO", "time", "PORT", "COMM_LVL", "CTY_CODE", "SUMMARY_LVL"]
            for port in ports:
                for year in years:
                    data = [base_headers, *[[h, f"GROUP {h}", str(231 * (int(port)-100) * int(h)),
                                             f"{year}-{m:02d}", port, "HS2", "-", "DET"] for h in codes for m in range(1, 13)]]
                    path = root / f"data/raw/hs2_ranking_2019_2023/{port}/{year}.json"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps(data))
                    sources.append({"port_code": port, "year": year, "path": path.relative_to(root).as_posix(),
                                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
            (root / "reports/hs2_selection_evidence.json").write_text(json.dumps({"source_files": sources}))
            denominator = 231 * sum(range(1, 16)) * sum(range(1, 21)) * 60
            scope = {"start_month": "2019-01", "end_month": "2023-12", "ports": ports}
            (root / "config/selected_ports.json").write_text(json.dumps(scope))
            (root / "config/selected_hs2.json").write_text(json.dumps({**scope, "hs2_codes": codes, "selected_import_value_usd": denominator}))
            catalog_path = root / "data/raw/country_reference/schedule_c_country.txt"
            catalog_path.parent.mkdir(parents=True)
            catalog_path.write_text("\n".join(f"{c} | {v['name']} | {v['iso_code']}" for c, v in countries.items()))
            catalog_source = {"url": "https://www.census.gov/foreign-trade/schedules/c/country.txt",
                              "path": catalog_path.relative_to(root).as_posix(), "sha256": hashlib.sha256(catalog_path.read_bytes()).hexdigest()}
            output = io.StringIO()
            with patch("pipeline.rank_countries.ROOT", root), patch("pipeline.rank_countries.CONFIG", config), \
                 patch("pipeline.rank_countries.load_dotenv"), \
                 patch("pipeline.rank_countries.os.getenv", return_value="test-only-credential"), \
                 patch("pipeline.rank_countries.load_catalog", return_value=(countries, catalog_source)), \
                 patch("pipeline.rank_countries.time.sleep"), \
                 patch("pipeline.rank_countries.fetch_batch", side_effect=fixture) as fetch, \
                 contextlib.redirect_stdout(output):
                run()
                self.assertEqual(fetch.call_count, 75)
                selection = json.loads((root / "config/selected_countries.json").read_text())
                self.assertEqual(selection["country_codes"], [str(2000+i) for i in range(21, 6, -1)])
                self.assertEqual(selection["country_coverage_pct"], 90.909091)
                evidence = json.loads((root / "reports/country_selection_evidence.json").read_text())
                self.assertEqual(evidence["reconciled_port_hs2_years"], 1500)
                self.assertEqual(evidence["validated_monthly_baseline_rows"], 18000)
                self.assertEqual(evidence["ranked_country_count"], 21)
                self.assertEqual(evidence["selected_country_count"], 15)
                self.assertGreater(evidence["cutoff_country_value_usd"], evidence["next_country_value_usd"])
                fetch.reset_mock()
                with patch("pipeline.rank_countries.os.getenv", return_value=""):
                    run()
                fetch.assert_not_called()
                saved = (root / "config/selected_countries.json").read_bytes()
                (root / sources[0]["path"]).write_text("[]")
                with self.assertRaisesRegex(ValueError, "baseline changed"):
                    run()
                self.assertEqual(saved, (root / "config/selected_countries.json").read_bytes())
            for path in root.rglob("*"):
                if path.is_file():
                    self.assertNotIn("test-only-credential", path.read_text())
            self.assertNotIn("test-only-credential", output.getvalue())


if __name__ == "__main__":
    unittest.main()
