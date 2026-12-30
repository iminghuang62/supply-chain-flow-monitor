# Teammate setup guide

Clone the shared GitHub repository to get the code, then use this guide to
configure your own Python environment and MySQL account. The complete data
archive and database dump are distributed separately; use the
[Phase 13 clean setup runbook](reports/phase13_integration_runbook.md) for the
final snapshot restore and verification. Keep your own credentials in a local,
ignored `.env` file.

## 1. Agree on the project baseline

| Component or setting | Shared baseline |
| --- | --- |
| Python | 3.13.7, standard build |
| MySQL Community Server | 8.4.11 |
| Python packages | Exact versions in the shared `requirements.txt` |
| MySQL host | `127.0.0.1` |
| MySQL port | `3306` |
| Database | `supplychain` |
| Application account | `scfm_app` |
| Application privileges | `SELECT`, `INSERT`, `UPDATE` on `supplychain.*` |
| MVP date range | January 2019 through December 2025, inclusive (84 months) |
| Port selection | Top 15 ports by 2019–2023 cumulative `GEN_VAL_MO`, all port types |
| HS2 selection | Top 20 broad product groups by 2019–2023 value within those ports |
| Country selection | Exactly 15 origin countries/areas maximizing 2019–2023 value within those ports and groups |
| Frozen modeling/extraction scope | Shared `config/frozen_scope_v1.json` and matching checksum |

Install the exact package versions in `requirements.txt`. Coordinate any
version change through a reviewed Git commit so both teammates use the same
dependency file.

Your computer username, project-folder path, MySQL administrator password,
project-user password, and Census API key can differ. Each local MySQL server
has its own accounts; identical account names do not mean the passwords must
match. Different valid Census keys authenticate each person's requests.

## 2. Clone the project

```bash
git clone https://github.com/iminghuang62/supply-chain-flow-monitor.git
cd supply-chain-flow-monitor
```

Use the default `master` branch for the finished project. It includes the
schema, pipeline, dashboard, tests, reports, and small reviewed samples. The
large Census extracts, MySQL dump, and private `.env` are not stored in GitHub.
Obtain the matching data and database handoff through the course Drive folder
linked in the final report, and verify its checksums before restoring. Do not
copy another teammate's credentials. Run commands below from the repository
root. For the complete final database, follow the Phase 13 runbook linked above.

## 3. Check Python and install it if needed

Use the standard Python 3.13.7 installer from the
[official release page](https://www.python.org/downloads/release/python-3137/).
Choose the installer appropriate for your operating system. The standard macOS
installer supports Apple Silicon and Intel; Windows users should choose the
installer matching their machine and enable the Python launcher if offered.

On macOS/Linux:

```bash
python3.13 --version
```

On Windows in PowerShell:

```powershell
py -3.13 --version
```

Expected: `Python 3.13.7`. If `python3.13` is unavailable but `python3` reports
that exact version, use `python3` in the creation command below. A different
patch version may work, but record and resolve the difference with the team
before calling the environments an exact match.

The shared `.python-version` records the baseline; it does not install Python
by itself. Do not uninstall other Python versions used by unrelated projects.

## 4. Create your own virtual environment

Run the following from your project folder. Create the environment once; on
later sessions, just reactivate it. Do not copy another person's `.venv`.

macOS/Linux:

```bash
python3.13 -m venv .venv
source .venv/bin/activate
```

Windows PowerShell:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

After activation, run these commands on either platform:

```bash
python -c "import sys; print(sys.executable)"
python --version
python -m pip install -r requirements.txt
python -m pip check
python -c "import requests, mysql.connector, dotenv; print('All imports passed')"
```

The executable path should point inside this project's `.venv`. Expected final
messages are `No broken requirements found.` and `All imports passed`.

If PowerShell blocks activation, you can use the environment directly without
changing execution policy. Replace `python` in subsequent commands with
`.\.venv\Scripts\python.exe`. On macOS/Linux the equivalent is
`.venv/bin/python`. An additional `(base)` prompt is not a problem if the
executable check points to this project's `.venv`.

## 5. Prepare your local MySQL server

If MySQL Server 8.4.11 is already running, keep it and verify the server version
below. Otherwise, install MySQL **Community Server**, selecting the 8.4.11
release for your operating system and processor from the
[Community downloads](https://dev.mysql.com/downloads/mysql/) or
[release archives](https://downloads.mysql.com/archives/community/).
Use the installer's configuration steps to start the server, use port `3306`,
and set your own local administrator password. Keep that password locally.
Workbench is an optional GUI; installing a client alone does not establish that
the server is installed or running.

Connect through a MySQL administrator account, normally `root`:

```bash
mysql -u root -p
```

Enter the administrator password at the prompt. If `mysql` is not found, use
your installation's client path or connect to the local server in Workbench.
For the standard macOS DMG installation, the client is commonly available as
`/usr/local/mysql/bin/mysql`. Do not reinstall an existing server just because
the client is missing from your shell's PATH.

Run this inside the MySQL SQL editor or at the `mysql>` prompt:

```sql
SELECT VERSION(), @@version_comment;
```

Confirm server version `8.4.11` and the Community edition. `mysql --version`
reports the client version, which can differ from the connected server.
If an existing server has a different version, agree on a common version with
the team before changing it; do not remove existing databases to match a setup.

## 6. Create the project database and restricted application user

On a new setup, run this SQL once through the administrator connection:

```sql
CREATE DATABASE supplychain CHARACTER SET utf8mb4;

CREATE USER 'scfm_app'@'127.0.0.1'
  IDENTIFIED BY RANDOM PASSWORD;
```

The second statement returns a generated password. Save it in your local
password manager or directly in your local `.env` as described in step 7.
Do not send the result to your teammate or include it in screenshots.
Reference: [MySQL account creation](https://dev.mysql.com/doc/refman/8.4/en/create-user.html).

Then run:

```sql
GRANT SELECT, INSERT, UPDATE
  ON supplychain.*
  TO 'scfm_app'@'127.0.0.1';

SHOW GRANTS FOR 'scfm_app'@'127.0.0.1';
```

Confirm the data privileges apply only to `supplychain.*`. A separate
`GRANT USAGE ON *.*` entry means no global privileges were granted.
The project account should have no `GRANT OPTION`. Add `DELETE` only when the
pipeline requires it. Use an administrator or separate migration account for
table creation and schema changes. See [MySQL grants](https://dev.mysql.com/doc/refman/8.4/en/grant.html).

If the database or user already exists, inspect the existing setup instead of
dropping it or rerunning account creation. When using the command-line client,
run `EXIT;` to return to your operating-system terminal.

## 7. Create your private `.env`

In your editor, copy `.env.example` to a file named exactly `.env`, beside the
root `README.md`. Preserve an existing `.env` if you already configured one.
Ensure the filename is not `.env.txt` and the file is not inside `tests/`.

Set the non-secret connection settings and fill in the blank secrets locally:

```dotenv
CENSUS_API_KEY=
MYSQL_HOST=127.0.0.1
MYSQL_PORT=3306
MYSQL_DATABASE=supplychain
MYSQL_USER=scfm_app
MYSQL_PASSWORD=
```

Set `MYSQL_PASSWORD` to the generated password for your local `scfm_app` account,
not your MySQL administrator password or your computer login password. You can
single-quote dotenv values; see the [dotenv file-format guidance](https://github.com/theskumar/python-dotenv#file-format)
for values containing quotes or special characters. Do not append backslashes
to the ends of these lines.

Request your own Census key through the
[official signup form](https://api.census.gov/data/key_signup.html), complete any
activation instructions you receive, and enter it only in your local `.env`.
The Census key can remain blank while you complete the local MySQL smoke test.

On macOS/Linux, restrict the local file permissions:

```bash
chmod 600 .env
```

Never share `.env`, passwords, API keys, complete request URLs containing keys,
or screenshots of secret values. Share `.env.example` with blank secret values.
The Python smoke test loads `.env` automatically; you do not need to paste its
contents into Terminal or export its values manually.

## 8. Run the shared smoke test

Use the working `tests/smoke_test.py` supplied with the project. Open Python
files in your editor to edit them; shell commands and terminal prompts do not
belong inside the Python file.

From the project root, with your `.venv` active and MySQL running:

```bash
python -m py_compile tests/smoke_test.py
python tests/smoke_test.py
```

The syntax check produces no output on success. The smoke test should print:

```text
PASS: Required Python packages imported.
PASS: MySQL 8.4.11, database supplychain.
Smoke test passed.
```

It checks imports, required MySQL settings, authentication, and the read-only
query `SELECT VERSION(), DATABASE()`. Compare the reported version and database
with the baseline. It does not test Census authentication, data quality, schema
compatibility, or write privileges. Review `SHOW GRANTS` separately.

No project tables are required for this initial smoke test. As schema scripts
and pipeline code are added, both teammates must also apply the same schema
changes in the same order and use the same small input samples for comparisons.

## 9. Verify the shared scope and final database

From the repository root, compare these non-secret results with your teammate:

```bash
python --version
python -m pip check
python -m pipeline.date_range
python -m pipeline.freeze_scope --check
python tests/smoke_test.py
```

The frozen scope has **84 months, 15 ports, 20 HS2 groups, and 15 origin
countries**. The date-range and scope checks use local configuration; they do
not call the Census API. Different local passwords and API keys are expected.

After restoring the matching handoff through the [Phase 13 runbook](reports/phase13_integration_runbook.md), verify **325,287 trade facts**, **25,200 monthly summaries**, **3,600 forecasts**, and **3,600 anomaly scores** in the restored review database. Use its documented model version for dashboard checks. The code clone alone does not contain these full data tables.

Keep general import value in USD and the vessel, air, and containerized vessel
shipping weights in separate kilograms. Missing weights remain distinct from
reported zero. The [data dictionary](DATA_DICTIONARY.md) records the measures
and units.

Use Git branches and pull requests for code or configuration changes. Transfer
only the ignored large data and database artifacts separately, with checksums.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| `python3.13`, `py`, or `python` is not found | Verify Python installation, reopen Terminal, and use the command matching your OS. |
| `python --version` is wrong | Check `sys.executable`; recreate the project `.venv` with the agreed interpreter if it was created with another version. |
| `ModuleNotFoundError` | Activate the correct `.venv`, then install the shared requirements using `python -m pip`. |
| Smoke-test file not found | Open Terminal in the project root and confirm you received `tests/smoke_test.py`. |
| Python syntax error | Restore the working smoke-test file from your teammate and save it through your editor. |
| Missing settings or password placeholder | Check `.env` location and spelling, fill in the real MySQL settings locally, and save. |
| MySQL `1045` | Check `scfm_app`'s local password, the account host `127.0.0.1`, and its grants. |
| MySQL `1049` | Confirm the local database name is `supplychain` and it exists. |
| MySQL `2002` or `2003` | Start the intended MySQL server and check host and port. |
| Database or user already exists | Inspect it with an administrator; do not drop existing data to repeat setup. |
| Edited `.env` seems to have no effect | `load_dotenv` preserves existing process variables by default. Unset the conflicting variable or open a fresh terminal. |

The project already has a complete approved extraction. To preview its fixed
request scope without credentials or a new download:

```bash
python -m pipeline.extract_mvp
```

If you intentionally need to refresh data from Census, follow the
[pipeline instructions](pipeline/README.md) and use your own API key. The saved
raw/processed archive and MySQL dump are the approved final handoff; do not
re-download them just to set up the dashboard.
