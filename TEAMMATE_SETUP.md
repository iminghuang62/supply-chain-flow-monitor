# Teammate setup guide — no Git required

Use this guide to match the working Supply Chain Flow Monitor environment on
your own computer. Git and GitHub setup are deferred. You will run your own
Python environment and local MySQL server with your own credentials.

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

The current package snapshot contains:

```text
certifi==2026.10.23
charset-normalizer==3.5.2
idna==3.20
mysql-connector-python==26.10.0
python-dotenv==1.2.4
requests==2.34.2
urllib3==2.8.0
```

These are the project's current versions, not a claim that they are the latest
releases. Coordinate version changes and send an updated requirements file to
everyone before changing the shared baseline.

Your computer username, project-folder path, MySQL administrator password,
project-user password, and Census API key can differ. Each local MySQL server
has its own accounts; identical account names do not mean the passwords must
match. Different valid Census keys authenticate each person's requests.

## 2. Receive a clean project copy

Ask your teammate for the project source files, including:

- `README.md`, `DATA_DICTIONARY.md`, and this guide.
- `requirements.txt` and `.python-version`.
- `config/project.json` and `pipeline/date_range.py` for the shared MVP scope.
- `config/port_selection.json` and `pipeline/rank_ports.py` for port selection;
  include the completed `config/ports.csv` and `config/selected_ports.json`.
- `config/hs2_selection.json` and `pipeline/rank_hs2.py` for HS2 selection;
  include the completed `config/commodities.csv` and `config/selected_hs2.json`.
- `config/country_selection.json` and `pipeline/rank_countries.py`; include
  the completed `config/countries.csv` and `config/selected_countries.json`.
- The exact `config/frozen_scope_v1.json` and `config/frozen_scope_v1.sha256`
  pair, with `pipeline/scope.py`, `pipeline/freeze_scope.py`, and
  `pipeline/extract_mvp.py`.
- `.env.example`, with blank secret values.
- The working `tests/smoke_test.py` and `census_sample_test.py`.
- Project folders and the same small samples under `data/` and `reports/`.
- Any versioned SQL schema or migration files as they are developed.

The sender should select files for sharing and exclude their real `.env`,
`.venv/`, `.git/`, credential files, local database files, caches, and large
extracts. `.gitignore` does not filter files copied into an ordinary ZIP or
shared folder. Review the selected files before sharing them.

Extract the project into your own folder named `supply-chain-flow-monitor`.
Open that folder in your editor. A terminal opened in that folder should show
`README.md`, `requirements.txt`, and the `tests/` directory when you run `ls`
(macOS/Linux) or `Get-ChildItem` (PowerShell).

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

## 9. Confirm that both environments match

Both teammates should run and compare these non-secret outputs:

```bash
python --version
python -m pip check
python -m pip freeze
python -m pipeline.date_range
python -m pipeline.freeze_scope --check
python tests/smoke_test.py
```

Package names and versions should match the shared `requirements.txt`. The
Python and MySQL server versions and selected database should match the table
in step 1. Different computer paths and passwords are expected.

The date-range command must report `2019-01` through `2025-12` inclusive and
`Monthly periods: 84`. It reads the shared `config/project.json` without any
credentials or network access. Send updated configuration to both teammates
if the team agrees to change the MVP scope.

Both teammates must use the same completed selected-port files. The current
selection contains 15 ports covering 59.06% of 2019–2023 all-port import value.
These files contain codes and public ranking evidence, not keys.
See the [port selection method](reports/port_selection_method.md) to reproduce
the 60-month 2019–2023 ranking using your own Census key or the shared raw cache.
Keep this list fixed across all 84 MVP months; it is separate from your local
database credentials.

**HS2** means a two-digit commodity category. Both teammates must use identical
copies of the completed `commodities.csv` and `selected_hs2.json` files. The 20
groups cover 83.23% of 2019–2023 all-commodity value within the frozen ports
and remain fixed for every 2019–2025 month. See the
[HS2 selection method](reports/hs2_selection_method.md). Origin countries are
chosen next within that shared port/commodity scope.

Both teammates must also use identical copies of the completed `countries.csv`
and `selected_countries.json` files. The fixed list contains exactly 15 Census
country/area codes and covers **80.40% of 2019–2023 import value within the
selected ports and HS2 groups**. Coverage is measured against that scope's
all-country value, and can differ by individual series. See the
[country selection method](reports/country_selection_method.md). December YTD
values are used only for efficient selection and checked against the saved
monthly totals. The monthly extractor is available; its full historical run
is still pending.

Scope v1 is now frozen across all 84 months. Copy both frozen files from your
teammate without editing or reformatting the JSON. Do not create your own v1
independently. `python -m pipeline.freeze_scope --check` must show v1, 84 months,
15 ports, 20 HS2 groups, 15 countries, and the same SHA-256 hash on both computers.
This requires no API key, MySQL connection, or Git setup.

Full extraction and future modeling code must call
`pipeline.scope.load_frozen_scope()` and record its version and hash in run
metadata. The loader returns immutable membership and dates. Keep members fixed
when data are missing; investigate the observation rather than substituting a
different member. Scope changes require a reviewed new version and revalidation.

Use the shared [Census data dictionary](DATA_DICTIONARY.md) for definitions and
units. General import value is stored in USD; vessel, air, and containerized
vessel weights are separate kg measures. Containerized-vessel weight overlaps
vessel weight. Keep monthly and YTD measures distinct and preserve missing
values separately from reported zeros.

The monthly extractor requests all four core measures, including `CNT_WGT_MO`;
the original archived sample does not contain it. Do not add a zero-filled container-weight column
to those historical fixtures. The dictionary marks optional endpoint fields
that have not been collected, and proposes the future fact-column names.

Send your teammate only the Python version, package-version list, and smoke-test
result. Do not include `.env` contents or the generated-password output. If a
package list ever contains a private URL or token, redact it before sharing.

Complete this checklist:

- [ ] Python reports 3.13.7 inside the project `.venv`.
- [ ] All packages were installed from the shared requirements file.
- [ ] Use the verified [public/free resource baseline](reports/public_free_resources.md): public Census data, MySQL Community, and the shared open-source Python packages.
- [ ] `pip check` reports no broken requirements.
- [ ] MySQL Server reports 8.4.11 Community edition.
- [ ] The `supplychain` database and local project account exist.
- [ ] The account has only the agreed project privileges.
- [ ] A private `.env` contains your own working MySQL password.
- [ ] The shared smoke test passes against `supplychain`.
- [ ] The shared date-range check reports January 2019 through December 2025 and 84 months.
- [ ] Both teammates use identical copies of the completed selected-port files.
- [ ] Both teammates use identical copies of the completed selected-HS2 files.
- [ ] Both teammates use identical copies of the completed selected-country files.
- [ ] The frozen v1 scope verifies and both teammates report the same checksum.
- [ ] Both teammates use the shared measure definitions, units, and aggregation rules.
- [ ] A personal Census key is configured before running live extraction.
- [ ] The extraction preview reports 1,260 batches, at most 300 rows each, and no API access.

Git is not needed for any of these checks. Until you set it up, send dated
updates to the shared source files and requirements file whenever the team
changes the project baseline.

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

For extraction, first preview the shared scope without credentials:

```bash
python -m pipeline.extract_mvp
```

To check just one live month–port batch with all selected HS2 groups/countries:

```bash
python -m pipeline.extract_mvp --execute --limit 1
```

The runner loads your own `.env` automatically for a download. It uses identical
frozen member lists on both computers; passwords and Census keys stay personal.
The first live batch was verified with 259 in-scope records. This is a pilot,
not a completed historical dataset. Read the [monthly extraction instructions](README.md#extract-only-the-frozen-mvp)
before explicitly starting the complete run with `python -m pipeline.extract_mvp --execute`.
Matching validated raw caches are reused. No-data results stay explicit;
unobserved combinations are not filled with zeros. Do not use the older
65-country sample as frozen-scope model input.

The optional `python census_sample_test.py` command uses the same safeguards
for one January 2025 port–HS2 sample, restricted to the 15 selected countries.
