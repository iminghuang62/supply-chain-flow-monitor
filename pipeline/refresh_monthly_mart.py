"""Phase 8.3: transactionally refresh monthly summaries without replacing IDs.

Run: py -m pipeline.refresh_monthly_mart --verify-rerun
Only the derived monthly mart is written; trade_flows is never modified.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json

import mysql.connector

from pipeline.extract_mvp import atomic_write, json_bytes
from pipeline.mysql_connection import connect_project_database
from pipeline.scope import ROOT


KEYS = ("port_id", "commodity_id", "period_id")
VALUES = (
    "total_general_import_value", "total_vessel_shipping_weight_kg",
    "total_air_shipping_weight_kg", "total_containerized_vessel_shipping_weight_kg",
    "observed_country_count", "vessel_weight_observed_count",
    "air_weight_observed_count", "container_weight_observed_count",
)
AGGREGATION = """SELECT port_id, commodity_id, period_id,
    SUM(general_import_value_usd), SUM(vessel_shipping_weight_kg),
    SUM(air_shipping_weight_kg), SUM(containerized_vessel_shipping_weight_kg),
    COUNT(DISTINCT country_id), COUNT(vessel_shipping_weight_kg),
    COUNT(air_shipping_weight_kg), COUNT(containerized_vessel_shipping_weight_kg)
    FROM trade_flows GROUP BY port_id, commodity_id, period_id
    ORDER BY port_id, commodity_id, period_id"""
SNAPSHOT = ("SELECT summary_id, " + ", ".join((*KEYS, *VALUES, "refreshed_at"))
            + " FROM port_commodity_monthly ORDER BY port_id, commodity_id, period_id")


def fingerprint(rows):
    """Include IDs and refresh timestamps so an unchanged run must be a true no-op."""
    return hashlib.sha256(json.dumps(rows, default=str, separators=(",", ":")).encode()).hexdigest()


def refresh(connection):
    """Own one transaction; commit the complete refresh or roll it all back.

    A database-scoped advisory lock serializes callers of this refresh. Facts
    are read from one repeatable-read snapshot. Groups that disappear entirely
    require investigation; this routine never deletes referenced summaries.
    Call with a dedicated connection that has no active transaction.
    """
    if connection.in_transaction:
        raise ValueError("Refresh requires a connection without an active transaction.")
    lock_name = None
    acquired = False
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT DATABASE()")
            database = cursor.fetchone()[0]
            if not database:
                raise ValueError("Select the target database before refreshing.")
            lock_name = "scfm_mart_" + hashlib.sha256(database.encode()).hexdigest()[:40]
            cursor.execute("SELECT GET_LOCK(%s, 10)", (lock_name,))
            acquired = cursor.fetchone()[0] == 1
            if not acquired:
                raise ValueError("Another monthly refresh is running; retry after it finishes.")
        connection.start_transaction(isolation_level="REPEATABLE READ", consistent_snapshot=True)
        with connection.cursor() as cursor:
            cursor.execute(AGGREGATION)
            expected = {tuple(row[:3]): tuple(row[3:]) for row in cursor.fetchall()}
            cursor.execute(SNAPSHOT + " FOR UPDATE")
            before = cursor.fetchall()
            current = {tuple(row[1:4]): row for row in before}
            if current.keys() - expected.keys():
                raise ValueError("A summary has no remaining facts; investigate before refreshing. No rows deleted.")
            changed = [(*values, current[key][0]) for key, values in expected.items()
                       if key in current and tuple(current[key][4:-1]) != values]
            added = [(*key, *values) for key, values in expected.items() if key not in current]
            if changed:
                cursor.executemany(
                    "UPDATE port_commodity_monthly SET "
                    + ", ".join(f"{column}=%s" for column in VALUES)
                    + ", refreshed_at=UTC_TIMESTAMP(6) WHERE summary_id=%s", changed)
            if added:
                cursor.executemany(
                    "INSERT INTO port_commodity_monthly (" + ", ".join((*KEYS, *VALUES))
                    + ", refreshed_at) VALUES (" + ", ".join(["%s"] * 11)
                    + ", UTC_TIMESTAMP(6))", added)
            cursor.execute(SNAPSHOT)
            after = cursor.fetchall()
            observed = {tuple(row[1:4]): tuple(row[4:-1]) for row in after}
            if observed != expected:
                raise ValueError("Refreshed summaries differ from the source snapshot.")
            if any(current[tuple(row[1:4])][0] != row[0]
                   for row in after if tuple(row[1:4]) in current):
                raise ValueError("An existing summary ID changed.")
            result = {"summary_rows": len(after), "inserted": len(added),
                      "updated": len(changed), "unchanged": len(expected) - len(added) - len(changed),
                      "existing_ids_preserved": True,
                      "fingerprint_before": fingerprint(before), "fingerprint_after": fingerprint(after)}
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise
    finally:
        if acquired:
            with connection.cursor() as cursor:
                cursor.execute("SELECT RELEASE_LOCK(%s)", (lock_name,))
                cursor.fetchone()


def run(*, verify_rerun=False):
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env", override=False)
    connection = connect_project_database()
    try:
        first = refresh(connection)
        result = {"phase": "8.3", "status": "pass",
                  "checked_at_utc": datetime.now(timezone.utc).isoformat(), "refresh": first}
        if verify_rerun:
            repeat = refresh(connection)
            if (repeat["inserted"] or repeat["updated"]
                    or repeat["fingerprint_before"] != first["fingerprint_after"]
                    or repeat["fingerprint_after"] != first["fingerprint_after"]):
                raise ValueError("Rerun was not unchanged; check for concurrent fact changes.")
            result["repeat_check"] = {"pass": True, **repeat}
    finally:
        connection.close()
    atomic_write(ROOT / "reports/phase8_3_refresh_results.json", json_bytes(result))
    print(f"Phase 8.3 PASS: {first['summary_rows']:,} summaries; "
          f"{first['inserted']:,} inserted, {first['updated']:,} updated, "
          f"{first['unchanged']:,} unchanged; existing summary IDs preserved.")
    if verify_rerun:
        print("Unchanged rerun PASS: all IDs, totals, counts and refresh timestamps unchanged.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-rerun", action="store_true")
    args = parser.parse_args()
    try:
        run(verify_rerun=args.verify_rerun)
    except mysql.connector.Error as error:
        # Report a useful code without exposing connection settings or credentials.
        raise SystemExit(f"STOP: Monthly refresh failed (MySQL error {error.errno}).") from None
    except (ValueError, OSError) as error:
        raise SystemExit(f"STOP: {error}") from None


if __name__ == "__main__":
    main()
