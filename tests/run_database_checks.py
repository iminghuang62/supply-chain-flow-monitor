"""Start a disposable socket-only MySQL server and run schema regressions.

Usage: python tests/run_database_checks.py --mysqld /usr/local/mysql/bin/mysqld
No .env is read. The existing local database is never connected to or changed.
"""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

import mysql.connector

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mysqld", default=shutil.which("mysqld"), help="MySQL 8.4 server binary.")
    args = parser.parse_args()
    if not args.mysqld:
        parser.error("Install MySQL Community Server 8.4 or specify --mysqld.")
    binary = Path(args.mysqld).resolve()
    version = subprocess.check_output([str(binary), "--no-defaults", "--version"], text=True)
    if "Ver 8.4." not in version:
        parser.error("These checks target MySQL 8.4; select the agreed server binary.")
    print(version.strip(), flush=True)
    server = None
    with tempfile.TemporaryDirectory(prefix="scfm-db-tests-") as name:
        root = Path(name)
        socket = root / "mysql.sock"
        log = root / "mysql.log"
        # macOS's normal temporary directory may exceed the Unix socket limit.
        socket_temporary = tempfile.TemporaryDirectory(prefix="scfm-socket-", dir="/tmp")
        socket = Path(socket_temporary.name) / "mysql.sock"
        try:
            with log.open("wb") as output:
                subprocess.run([str(binary), "--no-defaults", "--initialize-insecure",
                                f"--basedir={binary.parent.parent}", f"--datadir={root / 'data'}"],
                               stdout=output, stderr=output, check=True, timeout=60)
                server = subprocess.Popen([
                    str(binary), "--no-defaults", f"--basedir={binary.parent.parent}",
                    f"--datadir={root / 'data'}", f"--socket={socket}", f"--pid-file={root / 'mysql.pid'}",
                    "--skip-networking", "--mysqlx=OFF", "--skip-log-bin",
                    "--innodb-buffer-pool-size=32M", f"--log-error={log}",
                ], stdout=output, stderr=output)
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                if server.poll() is not None:
                    raise RuntimeError("Disposable MySQL server exited during startup.")
                try:
                    connection = mysql.connector.connect(user="root", password="", unix_socket=str(socket), connection_timeout=2)
                    connection.close()
                    break
                except mysql.connector.Error:
                    time.sleep(0.2)
            else:
                raise RuntimeError("Disposable MySQL did not become ready.")
            environment = dict(os.environ, SCFM_TEST_MYSQL_SOCKET=str(socket), SCFM_TEST_MYSQL_ISOLATED="1")
            result = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests",
                                     "-p", "test_database_schema.py", "-v"], cwd=ROOT, env=environment)
            return result.returncode
        except (OSError, subprocess.SubprocessError, RuntimeError) as error:
            print(f"Database test setup failed: {error}", file=sys.stderr)
            if log.exists():
                print(log.read_text(errors="replace")[-6000:], file=sys.stderr)
            return 1
        finally:
            if server is not None and server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait(timeout=5)
            socket_temporary.cleanup()


if __name__ == "__main__":
    raise SystemExit(main())
