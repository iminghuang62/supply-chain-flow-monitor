"""Transactional, insert-only Phase 9 persistence with historical conflict guards."""

from contextlib import contextmanager
import csv
from datetime import datetime, timezone
from decimal import Decimal
import io

from analytics.forecast_baseline import money
from analytics.phase9_common import digest
from pipeline.extract_mvp import json_bytes
from pipeline.mysql_connection import mysql_utc


def rows_hash(rows):
    import json
    return digest(json.dumps(rows, default=str, separators=(",", ":")).encode())


@contextmanager
def write_transaction(c):
    if c.in_transaction:
        raise ValueError("Phase 9 writer requires a connection with no active transaction.")
    acquired = False
    lock = None
    try:
        with c.cursor() as cur:
            cur.execute("SELECT DATABASE()")
            database = cur.fetchone()[0]
            if not database:
                raise ValueError("Select the target database before writing.")
            lock = "scfm_phase9_" + digest(database.encode())[:40]
            cur.execute("SELECT GET_LOCK(%s,10)", (lock,))
            acquired = cur.fetchone()[0] == 1
            if not acquired:
                raise ValueError("Another Phase 9 writer is running.")
        c.start_transaction(isolation_level="REPEATABLE READ")
        yield
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        if acquired:
            with c.cursor() as cur:
                cur.execute("SELECT RELEASE_LOCK(%s)", (lock,))
                cur.fetchone()


def check_schema(c, table):
    required = {"flow_forecasts": {
        "forecast_id": ("bigint", None, None), "summary_id": ("bigint", None, None),
        "model_version": ("varchar", None, None), "predicted_value": ("decimal", 24, 2),
        "prediction_lower_bound": ("decimal", 24, 2), "prediction_upper_bound": ("decimal", 24, 2),
        "scored_at": ("datetime", None, None)},
        "flow_anomalies": {"anomaly_id": ("bigint", None, None), "forecast_id": ("bigint", None, None),
        "actual_value_snapshot": ("decimal", 24, 0), "residual": ("decimal", 24, 2),
        "anomaly_score": ("double", None, None), "direction": ("enum", None, None),
        "is_anomaly": ("tinyint", None, None), "scored_at": ("datetime", None, None)}}[table]
    with c.cursor() as cur:
        cur.execute("SELECT engine FROM information_schema.tables WHERE table_schema=DATABASE() AND table_name=%s", (table,))
        if cur.fetchone() != ("InnoDB",):
            raise ValueError(f"{table} must use InnoDB transactions.")
        cur.execute("""SELECT column_name,data_type,numeric_precision,numeric_scale,character_maximum_length
            FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name=%s""", (table,))
        columns = {r[0]: r[1:] for r in cur.fetchall()}
        for column, (kind, precision, scale) in required.items():
            actual = columns.get(column)
            if not actual or actual[0] != kind or (kind == "decimal" and actual[1:3] != (precision, scale)):
                raise ValueError(f"Unexpected storage schema: {table}.{column}")
        if table == "flow_forecasts" and columns["model_version"][3] != 100:
            raise ValueError("Forecast model_version must allow 100 characters.")
        cur.execute("SELECT constraint_name FROM information_schema.table_constraints WHERE table_schema=DATABASE() AND table_name=%s", (table,))
        constraints = {r[0] for r in cur.fetchall()}
        expected = ({"uq_forecast_summary_model", "fk_forecast_summary", "chk_forecast_bound_pair", "chk_forecast_bound_order"}
                    if table == "flow_forecasts" else {"uq_anomaly_forecast", "fk_anomaly_forecast", "chk_anomaly_actual",
                         "chk_anomaly_direction", "chk_anomaly_residual_direction"})
        if not expected <= constraints:
            raise ValueError(f"Required storage constraints missing: {table}")


def expected_mart_from_csv(content):
    rows = list(csv.DictReader(io.StringIO(content.decode("utf-8"))))
    values = {int(r["summary_id"]): int(r["import_value_usd"]) for r in rows}
    if len(rows) != len(values):
        raise ValueError("Duplicate summary IDs in the analysis snapshot.")
    return values


def lock_and_check_mart(c, expected):
    with c.cursor() as cur:
        cur.execute("SELECT summary_id,total_general_import_value FROM port_commodity_monthly ORDER BY summary_id FOR UPDATE")
        actual = dict(cur.fetchall())
    if actual != expected:
        raise ValueError("Mart changed since the analysis snapshot; no writes made. Rebuild analysis evidence before proceeding.")


def forecast_rows(c):
    with c.cursor() as cur:
        cur.execute("""SELECT forecast_id,summary_id,model_version,predicted_value,
            prediction_lower_bound,prediction_upper_bound,scored_at FROM flow_forecasts ORDER BY forecast_id FOR UPDATE""")
        return cur.fetchall()


def store_forecasts(c, pairs, expected_mart):
    payload = []
    for row in pairs:
        model = row["main"]
        point = money(Decimal(model["predicted_value"]))
        lower = money(Decimal(model["prediction_lower_bound"])) if model["prediction_lower_bound"] is not None else None
        upper = money(Decimal(model["prediction_upper_bound"])) if model["prediction_upper_bound"] is not None else None
        if (lower is None) != (upper is None) or lower is not None and lower > upper:
            raise ValueError("Forecast bounds must be paired and ordered.")
        if not 1 <= len(model["model_version"]) <= 100 or row["summary_id"] not in expected_mart:
            raise ValueError("Forecast version or observed summary link is invalid.")
        if Decimal(row["actual_value_snapshot"]) != expected_mart[row["summary_id"]]:
            raise ValueError("Forecast actual snapshot differs from observed target.")
        payload.append((row["summary_id"], model["model_version"], point, lower, upper))
    if len({p[:2] for p in payload}) != len(payload):
        raise ValueError("Duplicate forecast persistence key.")
    with write_transaction(c):
        check_schema(c, "flow_forecasts")
        lock_and_check_mart(c, expected_mart)
        before = forecast_rows(c)
        existing = {(r[1], r[2]): r for r in before}
        added = []
        for values in payload:
            previous = existing.get(values[:2])
            if previous is not None and previous[1:6] != values:
                raise ValueError("Historical forecast conflicts with this version; preserved without overwrite.")
            if previous is None:
                added.append(values)
        now = mysql_utc(datetime.now(timezone.utc))
        if added:
            with c.cursor() as cur:
                cur.executemany("""INSERT INTO flow_forecasts
                    (summary_id,model_version,predicted_value,prediction_lower_bound,prediction_upper_bound,scored_at)
                    VALUES (%s,%s,%s,%s,%s,%s)""", [(*r, now) for r in added])
        after = forecast_rows(c)
        mapping = {(r[1], r[2]): r for r in after}
        if any(mapping[p[:2]][1:6] != p for p in payload):
            raise ValueError("Stored forecasts differ from the requested rows.")
        return {"requested": len(payload), "inserted": len(added), "unchanged": len(payload) - len(added),
                "schema_check_pass": True, "forecast_ids": [mapping[p[:2]][0] for p in payload],
                "fingerprint_before": rows_hash(before), "fingerprint_after": rows_hash(after)}


def anomaly_rows(c):
    with c.cursor() as cur:
        cur.execute("""SELECT anomaly_id,forecast_id,actual_value_snapshot,residual,anomaly_score,
            direction,is_anomaly,scored_at FROM flow_anomalies ORDER BY anomaly_id FOR UPDATE""")
        return cur.fetchall()


def store_anomalies(c, records, expected_mart, expected_pairs):
    import math
    requested = {(r["summary_id"], r["main"]["model_version"]): r for r in expected_pairs}
    if len({(r["summary_id"], r["model_version"]) for r in records}) != len(records):
        raise ValueError("Duplicate anomaly persistence key.")
    with write_transaction(c):
        check_schema(c, "flow_forecasts")
        check_schema(c, "flow_anomalies")
        lock_and_check_mart(c, expected_mart)
        forecasts = {(r[1], r[2]): r for r in forecast_rows(c)}
        payload = []
        for row in records:
            key = (row["summary_id"], row["model_version"])
            forecast = forecasts.get(key)
            planned = requested.get(key)
            if not forecast or not planned:
                raise ValueError("Anomaly has no matching versioned observed forecast.")
            model = planned["main"]
            bounds = [Decimal(model[k]) if model[k] is not None else None for k in ("prediction_lower_bound", "prediction_upper_bound")]
            if forecast[3:6] != (Decimal(model["predicted_value"]), *bounds):
                raise ValueError("Stored forecast differs from immutable scoring evidence.")
            actual, residual = Decimal(row["actual_value_snapshot"]), Decimal(row["residual"])
            score = float(row["signed_score"])
            direction, flag = row["direction"], bool(row["is_anomaly"])
            if (actual != actual.to_integral_value() or actual < 0 or actual != expected_mart.get(row["summary_id"])
                    or residual != actual - forecast[3] or Decimal(row["predicted_value"]) != forecast[3]
                    or not math.isfinite(score) or abs(residual) >= Decimal(10) ** 22
                    or direction not in ("high", "low", "normal") or flag != (direction != "normal")
                    or direction == "high" and (residual <= 0 or score <= 0)
                    or direction == "low" and (residual >= 0 or score >= 0)):
                raise ValueError("Anomaly actual, residual, direction or score is inconsistent.")
            payload.append((forecast[0], actual, residual, score, direction, int(flag)))
        before = anomaly_rows(c)
        existing = {r[1]: r for r in before}
        added = []
        for values in payload:
            old = existing.get(values[0])
            if old is not None and old[1:7] != values:
                raise ValueError("Historical score conflicts with this actual or scoring policy; preserved. Use a new explicit model specification version to rescore revisions.")
            if old is None:
                added.append(values)
        now = mysql_utc(datetime.now(timezone.utc))
        if added:
            with c.cursor() as cur:
                cur.executemany("""INSERT INTO flow_anomalies
                    (forecast_id,actual_value_snapshot,residual,anomaly_score,direction,is_anomaly,scored_at)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)""", [(*row, now) for row in added])
        after = anomaly_rows(c)
        mapping = {r[1]: r for r in after}
        if any(mapping[p[0]][1:7] != p for p in payload):
            raise ValueError("Stored anomalies differ from their immutable evidence.")
        return {"requested": len(payload), "inserted": len(added), "unchanged": len(payload) - len(added),
                "schema_check_pass": True, "anomaly_ids": [mapping[p[0]][0] for p in payload],
                "fingerprint_before": rows_hash(before), "fingerprint_after": rows_hash(after)}
