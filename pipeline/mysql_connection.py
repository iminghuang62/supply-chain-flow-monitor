"""UTC-safe connections and explicit timestamp conversion for project writers."""

from datetime import datetime, timezone
import os

import mysql.connector


def mysql_utc(value: datetime) -> datetime:
    """Convert an aware timestamp to the naive UTC value stored in DATETIME(6).

    Reject naive inputs: silently assuming their zone could corrupt lineage.
    Source LAST_UPDATE tokens such as '0' are text, not inputs to this helper.
    """
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("A timezone-aware datetime is required.")
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def connect_project_database(*, settings=None, unix_socket=None):
    """Connect with a UTC session and explicit transactions; never print secrets.

    The caller loads its ignored .env if needed. Tests can supply a mapping
    directly; no environment file or connection is accessed during import.
    """
    values = os.environ if settings is None else settings
    required = ("MYSQL_HOST", "MYSQL_DATABASE", "MYSQL_USER", "MYSQL_PASSWORD")
    if any(not values.get(name) for name in required):
        raise ValueError("Required MySQL connection settings are missing.")
    try:
        port = int(values.get("MYSQL_PORT", "3306"))
    except (TypeError, ValueError):
        raise ValueError("MYSQL_PORT must be an integer between 1 and 65535.") from None
    if not 1 <= port <= 65535:
        raise ValueError("MYSQL_PORT must be an integer between 1 and 65535.")
    options = dict(
        host=values["MYSQL_HOST"], port=port, database=values["MYSQL_DATABASE"],
        user=values["MYSQL_USER"], password=values["MYSQL_PASSWORD"],
        time_zone="+00:00", autocommit=False, connection_timeout=10,
    )
    if unix_socket is not None:
        options["unix_socket"] = str(unix_socket)
    return mysql.connector.connect(**options)
