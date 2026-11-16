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

"All" port or HS2 choices bind SQL NULL. The options come
from actual trade facts; the model-version list comes from stored forecasts.
The filter-choice cache expires after 60 seconds; a later app rerun reads
new choices from MySQL.
An empty model-version list is expected until Phase 9 results are present in
the local MySQL copy.

Phase 12.3 adds the Q1 monthly trend. Choose one port and HS2 group to see
monthly general import value (USD), MoM and YoY changes, and separate vessel,
air, and containerized vessel shipping weights (kg). The trend reads the
`port_commodity_monthly` mart; if it is empty, run the Phase 8 mart refresh
against your local database first. The app fetches up to 12 months before the
display start so the first visible month can have a correct YoY comparison.
MoM and YoY compare only exact calendar predecessors; missing or zero bases
show N/A. A zero current value with a positive base gives -100%. Missing
weights stay blank, distinct from reported zero, and the weight measures are
never summed. Missing months are not displayed as zero-valued records.

Phase 12.4 adds two bounded, read-only model views. Select a model version to
show Q6 flagged anomalies for one anomaly month and Q7 actual-versus-forecast
differences for the inclusive start/end range. Port and HS2 remain optional;
"All" binds SQL NULL. Each view returns at most 20 rows. The Q6 table keeps
the historical scored actual snapshot separate from the current mart actual,
and labels revisions. The Q7 table identifies whether its actual came from a
scored snapshot or the live mart for an unscored forecast. A stored zero
snapshot is not replaced by the current actual. Signed anomaly scores are
unitless training-error measures, while predictions, actuals, residuals, and
differences are USD. If the local database has no Phase 9 rows, the app shows
an empty state rather than fabricated model results.

Phase 12.5 replaces the five-row Q2 preview with a country-dependency table
of up to 20 HS2 groups. It uses the selected port, HS2 and inclusive months,
independently of model results. Each row shows the leading observed origin
country, its import value and percentage of that HS2's USD total, the total
USD value, observed-country count, and number of countries tied for first.
The denominator covers the frozen selected countries in the selected ports and
months, not all US imports. Observed zero-value countries remain counted;
zero-total groups have undefined shares and are omitted by Q2. The table uses
the approved saved SQL in `queries/02_country_dependency.sql`; Q5 port
diversification remains an optional later view.
