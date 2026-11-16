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

The Streamlit entry point, filters, and views belong to steps 12.2-12.6.
Live trend and model views require Phase 8 monthly summaries and Phase 9
forecast/anomaly results in the local MySQL copy.
