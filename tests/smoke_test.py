import os
from pathlib import Path

import requests
import mysql.connector
from dotenv import load_dotenv


def main():
    print("PASS: Required Python packages imported.")

    load_dotenv(Path(__file__).resolve().parents[1] / ".env")

    required = [
        "MYSQL_HOST", "MYSQL_PORT", "MYSQL_DATABASE",
        "MYSQL_USER", "MYSQL_PASSWORD",
    ]
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise SystemExit(f"FAIL: Missing settings: {', '.join(missing)}")

    if os.environ["MYSQL_PASSWORD"] == "your-actual-project-password":
        raise SystemExit("FAIL: Replace the password placeholder in .env.")

    try:
        port = int(os.environ["MYSQL_PORT"])
    except ValueError:
        raise SystemExit("FAIL: MYSQL_PORT must be a number.")

    settings = {
        "host": os.environ["MYSQL_HOST"],
        "port": port,
        "database": os.environ["MYSQL_DATABASE"],
        "user": os.environ["MYSQL_USER"],
        "password": os.environ["MYSQL_PASSWORD"],
        "connection_timeout": 5,
    }

    try:
        with mysql.connector.connect(**settings) as connection:
            with connection.cursor() as cursor:
                cursor.execute("SELECT VERSION(), DATABASE()")
                version, database = cursor.fetchone()
                print(f"PASS: MySQL {version}, database {database}.")
    except mysql.connector.Error as error:
        raise SystemExit(f"FAIL: MySQL error {error.errno}.")

    print("Smoke test passed.")


if __name__ == "__main__":
    main()