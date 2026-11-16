# Dashboard

Phase 12.1 adds `data_access.py`, a small read-only access layer for the seven
saved Phase 10 queries. It reuses `pipeline.mysql_connection`, loads the local
ignored `.env`, binds query parameters, and closes each MySQL connection after
fetching. Streamlit is pinned in the root `requirements.txt`. Never commit
`.env` or `.streamlit/secrets.toml`.

From the project root, with the virtual environment active and MySQL running,
check the connection against Q2, which reads the already-loaded trade facts:

```bash
python - <<'PY'
from dashboard.data_access import run_saved_query

rows = run_saved_query("Q2", {
    "port_code": None,
    "hs2_code": None,
    "start_ym": 201901,
    "end_ym": 202512,
    "row_limit": 5,
})
print("Q2 rows returned:", len(rows))
PY
```

Phase 12.2 adds `app.py` with MySQL-backed port, HS2, observed-month, and
model-version selectors. Start it from the project root:

```bash
python -m streamlit run dashboard/app.py
```

Changing the port, HS2 group, or date range runs a bounded Q2 preview with
those parameters. "All" port or HS2 choices bind SQL NULL. The options come
from actual trade facts; the model-version list comes from stored forecasts.
The filter-choice cache expires after 60 seconds; a later app rerun reads
new choices from MySQL.
An empty model-version list is expected until Phase 9 results are present in
the local MySQL copy. Trend and model views follow in steps 12.3-12.4.
