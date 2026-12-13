"""Repeat one read-only Phase 11 fact-query plan on an isolated Phase 13 copy.

Run once with required indexes and once after adding p11_fact_pcp to the copy.
The database is selected by the caller's private .env; no DDL is issued here.
"""

import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from dotenv import load_dotenv

from pipeline.mysql_connection import connect_project_database
from pipeline.scope import ROOT


QUERY = ROOT / "queries/validation/01_monthly_trend_facts.sql"
PARAMS = {"port_code": "2704", "hs2_code": "84", "start_ym": 201901, "end_ym": 202512}


def run(label: str, output: Path) -> dict:
    load_dotenv(ROOT / ".env", override=False)
    sql = "\n".join(
        line for line in QUERY.read_text(encoding="utf-8").splitlines()
        if not line.startswith("--")
    )
    connection = connect_project_database()
    try:
        connection.start_transaction(
            isolation_level="REPEATABLE READ", consistent_snapshot=True, readonly=True
        )
        with connection.cursor() as cursor:
            cursor.execute("SELECT VERSION()")
            server_version = cursor.fetchone()[0]
            cursor.execute(
                "SELECT COUNT(*) FROM information_schema.statistics "
                "WHERE table_schema=DATABASE() AND table_name='trade_flows' "
                "AND index_name='p11_fact_pcp'"
            )
            has_index = cursor.fetchone()[0] > 0
            if has_index != (label == "candidate"):
                raise ValueError("The optional fact index does not match the requested stage.")
            for _ in range(2):
                cursor.execute(sql, PARAMS)
                cursor.fetchall()
            samples = []
            rows = []
            for _ in range(7):
                started = perf_counter()
                cursor.execute(sql, PARAMS)
                rows = cursor.fetchall()
                samples.append(round((perf_counter() - started) * 1000, 3))
            cursor.execute("EXPLAIN ANALYZE " + sql, PARAMS)
            plan = "\n".join(str(value) for row in cursor.fetchall() for value in row)
        result = {
            "stage": label,
            "database": "isolated Phase 13 restored copy",
            "server_version": server_version,
            "query": QUERY.relative_to(ROOT).as_posix(),
            "parameters": PARAMS,
            "returned_rows": len(rows),
            "result_sha256": hashlib.sha256(
                json.dumps(rows, default=str, separators=(",", ":")).encode()
            ).hexdigest(),
            "warmups": 2,
            "samples_ms": samples,
            "median_ms": round(median(samples), 3),
            "explain_analyze": plan,
        }
        if len(rows) != 84:
            raise ValueError("The representative fact query did not return 84 months.")
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(f"{label}: {len(rows)} rows, median {result['median_ms']} ms, "
              f"hash {result['result_sha256'][:12]}")
        return result
    finally:
        if connection.in_transaction:
            connection.rollback()
        connection.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("label", choices=("baseline", "candidate"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run(args.label, args.output)


if __name__ == "__main__":
    main()
