"""Offline checks for ranking integrity; no credentials or live API calls."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline.rank_ports import parse_month, rank_records, run


class PortRankingTests(unittest.TestCase):
    def payload(self, rows):
        return [["PORT", "PORT_NAME", "GEN_VAL_MO", "time"], *rows]

    def test_national_total_is_excluded_and_reconciled(self):
        records, national = parse_month(self.payload([
            ["-", "TOTAL", "30", "2019-01"],
            ["0101", "PORT A", "10", "2019-01"],
            ["0102", "PORT B", "20", "2019-01"],
        ]), "2019-01")
        self.assertEqual(national, 30)
        self.assertEqual([r["port_code"] for r in records], ["0101", "0102"])
        self.assertEqual(sum(r["gen_val_mo"] for r in records), 30)

    def test_inconsistent_national_total_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "reconcile"):
            parse_month(self.payload([
                ["-", "TOTAL", "999", "2019-01"],
                ["0101", "PORT A", "10", "2019-01"],
            ]), "2019-01")

    def test_missing_name_retains_value_and_preserves_known_name(self):
        first, _ = parse_month(self.payload([
            ["0101", "KNOWN PORT", "10", "2019-01"],
        ]), "2019-01")
        second, _ = parse_month(self.payload([
            ["0101", None, "20", "2019-02"],
        ]), "2019-02")
        self.assertTrue(second[0]["port_name_missing"])
        ranked = rank_records(first + second, ["2019-01", "2019-02"])
        self.assertEqual(ranked[0]["total_gen_val_mo"], 30)
        self.assertEqual(ranked[0]["port_name"], "KNOWN PORT")
        self.assertEqual(ranked[0]["months_without_port_name"], 1)

    def test_duplicate_port_month_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            parse_month(self.payload([
                ["0101", "PORT A", "10", "2019-01"],
                ["0101", "PORT A", "10", "2019-01"],
            ]), "2019-01")

    def test_wrong_month_and_invalid_values_are_rejected(self):
        for value, period in [("1", "2024-01"), (None, "2019-01"), ("-1", "2019-01"), ("1.5", "2019-01")]:
            with self.subTest(value=value, period=period), self.assertRaises(ValueError):
                parse_month(self.payload([["0101", "PORT A", value, period]]), "2019-01")

    def test_country_detail_cannot_be_mixed_with_totals(self):
        payload = [
            ["PORT", "PORT_NAME", "GEN_VAL_MO", "time", "CTY_CODE"],
            ["0101", "PORT A", "10", "2019-01", "1220"],
        ]
        with self.assertRaisesRegex(ValueError, "country/commodity"):
            parse_month(payload, "2019-01")

    def test_integer_sums_annual_evidence_and_ties(self):
        periods = ["2019-12", "2020-01"]
        large = 10 ** 18 + 1
        records = [
            {"period": period, "port_code": code, "port_name": code, "gen_val_mo": value}
            for period, code, value in [
                ("2019-12", "0102", large),
                ("2019-12", "0101", large),
                ("2020-01", "0102", 2),
                ("2020-01", "0101", 2),
                ("2020-01", "0103", 9),
            ]
        ]
        ranked = rank_records(records, periods)
        self.assertEqual([r["port_code"] for r in ranked], ["0101", "0102", "0103"])
        self.assertEqual(ranked[0]["total_gen_val_mo"], large + 2)
        self.assertEqual(ranked[0]["gen_val_2019"], large)
        self.assertEqual(ranked[0]["gen_val_2020"], 2)
        self.assertEqual(ranked[0]["months_observed"], 2)
        self.assertEqual(ranked[2]["months_observed"], 1)

    def test_repeated_rows_and_out_of_window_months_are_rejected(self):
        row = {"period": "2019-01", "port_code": "0101", "port_name": "PORT A", "gen_val_mo": 1}
        with self.assertRaises(ValueError):
            rank_records([row, row], ["2019-01"])
        with self.assertRaises(ValueError):
            rank_records([row], ["2020-01"])
        with self.assertRaises(ValueError):
            rank_records([row], ["2019-01", "2019-02"])

    def test_full_window_outputs_and_offline_cache_have_no_credentials(self):
        settings = {
            "start_month": "2019-01", "end_month": "2023-12", "top_n": 15,
            "metric": "GEN_VAL_MO", "tie_breaker": "port_code_ascending",
            "port_scope": "all Census import ports, including sea, air, and land",
            "commodity_scope": "all commodities", "country_scope": "all countries",
        }
        def fixture(session, period, key):
            rows = [[f"{100+i:04d}", f"PORT {i}", str(i * 100), period] for i in range(1, 17)]
            total = sum(int(r[2]) for r in rows)
            return self.payload([["-", "TOTAL", str(total), period], *rows])

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            config = root / "config" / "port_selection.json"
            config.parent.mkdir()
            config.write_text(json.dumps(settings))
            output = io.StringIO()
            with patch("pipeline.rank_ports.ROOT", root), patch("pipeline.rank_ports.CONFIG", config), \
                 patch("pipeline.rank_ports.load_dotenv"), \
                 patch("pipeline.rank_ports.os.getenv", return_value="test-only-credential"), \
                 patch("pipeline.rank_ports.time.sleep"), \
                 patch("pipeline.rank_ports.fetch_month", side_effect=fixture) as fetch, \
                 contextlib.redirect_stdout(output):
                run()
                self.assertEqual(fetch.call_count, 60)
                self.assertEqual(fetch.call_args_list[0].args[1], "2019-01")
                self.assertEqual(fetch.call_args_list[-1].args[1], "2023-12")
                fetch.reset_mock()
                with patch("pipeline.rank_ports.os.getenv", return_value=""):
                    run()
                fetch.assert_not_called()
            selected = json.loads((root / "config" / "selected_ports.json").read_text())
            self.assertEqual(len(selected["ports"]), 15)
            self.assertEqual(selected["ports"][0], "0116")
            self.assertNotIn("0101", selected["ports"])
            evidence = json.loads((root / "reports" / "port_selection_evidence.json").read_text())
            self.assertEqual(evidence["processed_months"], 60)
            self.assertEqual(evidence["national_total_rows_excluded"], 60)
            self.assertEqual(evidence["ranked_port_count"], 16)
            self.assertTrue(evidence["selected_ports_all_months_present"])
            for path in root.rglob("*"):
                if path.is_file():
                    self.assertNotIn("test-only-credential", path.read_text())
            self.assertNotIn("test-only-credential", output.getvalue())


if __name__ == "__main__":
    unittest.main()
