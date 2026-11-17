"""Run database regression suites on a new, disposable MySQL server.

No .env or existing MySQL database is used. The test server listens only on
127.0.0.1 at an automatically selected port and is stopped before exit.
"""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time

import mysql.connector


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from pipeline.mysql_runtime import isolated_mysql_socket


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mysqld", default=shutil.which("mysqld"))
    parser.add_argument("--pattern", choices=["test_monthly_mart.py", "test_phase9_storage.py", "test_phase10_queries.py"], default="test_monthly_mart.py")
    args = parser.parse_args()
    if not args.mysqld:
        parser.error("Specify the installed mysqld server binary with --mysqld.")
    binary = Path(args.mysqld).resolve()
    flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    version = subprocess.check_output([str(binary), "--no-defaults", "--version"], text=True, **flags).strip()
    print(version, flush=True)
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    local = ROOT / "database/local"
    local.mkdir(parents=True, exist_ok=True)
    server = None
    with tempfile.TemporaryDirectory(prefix="phase8-tests-", dir=local) as name, isolated_mysql_socket() as mysql_socket:
        folder = Path(name).resolve()
        if not folder.is_relative_to(local.resolve()):
            raise RuntimeError("Disposable server directory is outside database/local.")
        log = folder / "server.log"
        try:
            with log.open("wb") as output:
                subprocess.run([str(binary), "--no-defaults", "--initialize-insecure",
                                f"--basedir={binary.parent.parent}", f"--datadir={folder / 'data'}", f"--socket={mysql_socket}"],
                               stdout=output, stderr=output, check=True, timeout=90, **flags)
                server = subprocess.Popen([
                    str(binary), "--no-defaults", f"--basedir={binary.parent.parent}",
                    f"--datadir={folder / 'data'}", f"--socket={mysql_socket}", "--bind-address=127.0.0.1", f"--port={port}",
                    "--mysqlx=OFF", "--skip-log-bin", "--innodb-buffer-pool-size=32M",
                ], stdout=output, stderr=output, **flags)
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                if server.poll() is not None:
                    raise RuntimeError("Disposable MySQL exited during startup.")
                try:
                    connection = mysql.connector.connect(host="127.0.0.1", port=port,
                                                         user="root", password="", connection_timeout=2)
                    connection.close()
                    break
                except mysql.connector.Error:
                    time.sleep(0.2)
            else:
                raise RuntimeError("Disposable MySQL did not become ready.")
            environment = dict(os.environ, SCFM_MART_ISOLATED="1", SCFM_MART_TEST_PORT=str(port))
            tests = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests",
                                    "-p", args.pattern, "-v"],
                                   cwd=ROOT, env=environment, capture_output=True, text=True, **flags)
            print(tests.stdout + tests.stderr, flush=True)
            phases = {"test_monthly_mart.py": "8.3", "test_phase9_storage.py": "9 storage", "test_phase10_queries.py": "10 queries"}
            result = {"phase": phases[args.pattern], "test_server": "disposable; no project data used",
                      "server_socket":mysql_socket,
                      "server_version": version, "checked_at_utc": datetime.now(timezone.utc).isoformat(),
                      "status": "pass" if tests.returncode == 0 else "fail",
                      "output": tests.stdout + tests.stderr}
            result_paths = {"test_monthly_mart.py": "reports/phase8_3_refresh_test_results.json", "test_phase9_storage.py": "reports/phase9_storage_test_results.json", "test_phase10_queries.py": "reports/phase10_query_test_results.json"}
            result_path = result_paths[args.pattern]
            (ROOT / result_path).write_text(
                json.dumps(result, indent=2) + "\n", encoding="utf-8")
            return tests.returncode
        except (OSError, subprocess.SubprocessError, RuntimeError) as error:
            print(f"Test setup failed: {error}", file=sys.stderr)
            if log.exists():
                print(log.read_text(errors="replace")[-4000:], file=sys.stderr)
            return 1
        finally:
            if server is not None and server.poll() is None:
                try:
                    connection = mysql.connector.connect(host="127.0.0.1", port=port,
                                                         user="root", password="", connection_timeout=2)
                    with connection.cursor() as cursor:
                        cursor.execute("SHUTDOWN")
                    connection.close()
                    server.wait(timeout=20)
                except (mysql.connector.Error, subprocess.TimeoutExpired):
                    server.terminate()
                    server.wait(timeout=20)


if __name__ == "__main__":
    raise SystemExit(main())
