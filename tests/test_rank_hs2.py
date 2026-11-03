"""Offline HS2 selection checks; synthetic data never enters real results."""

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

from pipeline.rank_hs2 import fetch_batch, parse_batch, rank_records, reconcile, run


HEADERS = ["I_COMMODITY", "I_COMMODITY_LDESC", "GEN_VAL_MO", "time",
           "PORT", "COMM_LVL", "CTY_CODE", "SUMMARY_LVL"]


def source_row(code="01", value="10", period="2019-01", port="0101", name="CATEGORY"):
    return [code, name, value, period, port, "HS2", "-", "DET"]


class HS2RankingTests(unittest.TestCase):
    def test_two_digit_and_special_chapters_preserve_codes_and_values(self):
        records = parse_batch([HEADERS, source_row(), source_row("98", "20"), source_row("99", "30")], "0101", ["2019-01"])
        self.assertEqual([r["hs2_code"] for r in records], ["01", "98", "99"])
        self.assertEqual(sum(r["gen_val_mo"] for r in records), 60)

    def test_year_month_response_matches_time_response(self):
        headers = [*HEADERS[:3], "YEAR", "MONTH", *HEADERS[4:]]
        row = source_row()
        year_month_row = [*row[:3], "2019", "01", *row[4:]]
        by_time = parse_batch([HEADERS, row], "0101", ["2019-01"])
        by_year_month = parse_batch([headers, year_month_row], "0101", ["2019-01"])
        self.assertEqual(by_time, by_year_month)
        with self.assertRaisesRegex(ValueError, "Contradictory"):
            parse_batch([headers + ["time"], year_month_row + ["2020-01"]], "0101", ["2019-01"])

    def test_duplicate_rows_and_headers_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            parse_batch([HEADERS, source_row(), source_row()], "0101", ["2019-01"])
        with self.assertRaisesRegex(ValueError, "columns"):
            parse_batch([HEADERS + ["PORT"], source_row() + ["0101"]], "0101", ["2019-01"])

    def test_scope_and_value_errors_are_rejected(self):
        changes = [(0, "-"), (0, "0101"), (2, None), (2, "-10"), (2, "10.5"),
                   (3, "2024-01"), (4, "9999"), (5, "HS4"), (6, "1220"), (7, "CGP")]
        for index, value in changes:
            row = source_row()
            row[index] = value
            with self.subTest(index=index, value=value), self.assertRaises(ValueError):
                parse_batch([HEADERS, row], "0101", ["2019-01"])

    def test_missing_month_is_not_silently_accepted(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            parse_batch([HEADERS, source_row()], "0101", ["2019-01", "2019-02"])

    def test_reconciliation_rejects_gaps_and_duplicates(self):
        records = parse_batch([HEADERS, source_row()], "0101", ["2019-01"])
        self.assertEqual(reconcile(records, {("0101", "2019-01"): 10})[0]["status"], "passed")
        for rows, baseline in [
            (records, {("0101", "2019-01"): 11}),
            (records * 2, {("0101", "2019-01"): 20}),
            (records, {("0101", "2019-01"): 10, ("0101", "2019-02"): 0}),
        ]:
            with self.subTest(baseline=baseline), self.assertRaises(ValueError):
                reconcile(rows, baseline)

    def test_exact_integer_totals_annual_evidence_ties_and_latest_description(self):
        large = 10 ** 18 + 1
        periods = ["2019-12", "2020-01"]
        records = parse_batch([HEADERS,
            source_row("02", str(large), "2019-12", name="OLD"),
            source_row("01", str(large), "2019-12", name="OLD"),
            source_row("02", "2", "2020-01", name="NEW"),
            source_row("01", "2", "2020-01", name="NEW"),
        ], "0101", periods)
        ranked = rank_records(list(reversed(records)), periods, ["0101"])
        self.assertEqual([r["hs2_code"] for r in ranked], ["01", "02"])
        self.assertEqual(ranked[0]["total_gen_val_mo"], large + 2)
        self.assertEqual(ranked[0]["gen_val_2019"], large)
        self.assertEqual(ranked[0]["gen_val_2020"], 2)
        self.assertEqual(ranked[0]["hs2_description"], "NEW")
        self.assertEqual(ranked[0]["cumulative_share_pct"], 50)
        self.assertEqual(ranked[-1]["cumulative_share_pct"], 100)

    def test_missing_description_does_not_discard_import_value(self):
        periods = ["2019-01", "2019-02"]
        records = parse_batch([HEADERS,
            source_row(name="KNOWN"), source_row(period="2019-02", name=None),
        ], "0101", periods)
        ranked = rank_records(records, periods, ["0101"])
        self.assertEqual(ranked[0]["total_gen_val_mo"], 20)
        self.assertEqual(ranked[0]["rows_without_description"], 1)
        self.assertEqual(ranked[0]["hs2_description"], "KNOWN")

    def test_network_error_never_exposes_authenticated_url(self):
        class Session:
            def get(self, *args, **kwargs):
                raise requests.ConnectionError("URL contains test-only-credential")
        with patch("pipeline.rank_hs2.time.sleep"), self.assertRaises(RuntimeError) as raised:
            fetch_batch(Session(), "0101", ["2019-01"], "test-only-credential")
        self.assertNotIn("test-only-credential", str(raised.exception))

    def test_full_selection_outputs_offline_cache_and_baseline_protection(self):
        settings = {"start_month": "2019-01", "end_month": "2023-12", "top_n": 20,
                    "metric": "GEN_VAL_MO", "ports_file": "config/selected_ports.json",
                    "country_scope": "all countries", "commodity_level": "HS2",
                    "tie_breaker": "hs2_code_ascending"}
        periods = [f"{y}-{m:02d}" for y in range(2019, 2024) for m in range(1, 13)]
        ports = [f"{100+i:04d}" for i in range(1, 16)]
        def fixture(session, port, months, key):
            multiplier = int(port) - 100
            return [HEADERS, *[source_row(f"{i:02d}", str(i * multiplier), p, port, f"CATEGORY {i}")
                               for p in months for i in range(1, 22)]]

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "config").mkdir()
            (root / "reports").mkdir()
            config = root / "config/hs2_selection.json"
            config.write_text(json.dumps(settings))
            baseline_dir = root / "data/raw/port_ranking_2019_2023"
            baseline_dir.mkdir(parents=True)
            sources = []
            for p in periods:
                rows = [[port, f"PORT {port}", str(231 * (int(port) - 100)), p] for port in ports]
                national = sum(int(r[2]) for r in rows)
                data = [["PORT", "PORT_NAME", "GEN_VAL_MO", "time"], ["-", "TOTAL", str(national), p], *rows]
                path = baseline_dir / f"{p}.json"
                path.write_text(json.dumps(data))
                sources.append({"path": path.relative_to(root).as_posix(), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
            (root / "reports/port_selection_evidence.json").write_text(json.dumps({"source_files": sources}))
            port_settings = {"start_month": "2019-01", "end_month": "2023-12", "ports": ports,
                             "selected_import_value_usd": 231 * sum(range(1, 16)) * 60}
            (root / "config/selected_ports.json").write_text(json.dumps(port_settings))
            output = io.StringIO()
            with patch("pipeline.rank_hs2.ROOT", root), patch("pipeline.rank_hs2.CONFIG", config), \
                 patch("pipeline.rank_hs2.load_dotenv"), \
                 patch("pipeline.rank_hs2.os.getenv", return_value="test-only-credential"), \
                 patch("pipeline.rank_hs2.time.sleep"), \
                 patch("pipeline.rank_hs2.fetch_batch", side_effect=fixture) as fetch, \
                 contextlib.redirect_stdout(output):
                run()
                self.assertEqual(fetch.call_count, 75)
                fetch.reset_mock()
                with patch("pipeline.rank_hs2.os.getenv", return_value=""):
                    run()
                fetch.assert_not_called()
                selection = json.loads((root / "config/selected_hs2.json").read_text())
                self.assertEqual(selection["hs2_codes"], [f"{i:02d}" for i in range(21, 1, -1)])
                self.assertEqual(selection["coverage_within_selected_ports_pct"], 99.5671)
                evidence = json.loads((root / "reports/hs2_selection_evidence.json").read_text())
                self.assertEqual(evidence["reconciled_port_months"], 900)
                self.assertEqual(evidence["ranked_hs2_count"], 21)
                self.assertEqual(evidence["port_hs2_month_rows"], 18900)
                saved = (root / "config/selected_hs2.json").read_bytes()
                (baseline_dir / "2019-01.json").write_text("[]")
                with self.assertRaisesRegex(ValueError, "baseline changed"):
                    run()
                self.assertEqual(saved, (root / "config/selected_hs2.json").read_bytes())
            for path in root.rglob("*"):
                if path.is_file():
                    self.assertNotIn("test-only-credential", path.read_text())
            self.assertNotIn("test-only-credential", output.getvalue())


if __name__ == "__main__":
    unittest.main()
