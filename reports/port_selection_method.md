# Port selection method

Select **15 ports** by descending cumulative general import value from
**January 2019 through December 2023**, inclusive (60 monthly observations).
The complete MVP remains January 2019 through December 2025 (84 months).

The selection has been completed. See [the actual results](port_selection_summary.md)
and `config/ports.csv`: 15 of 395 ranked ports cover 59.06% of the selection
period's all-port import value. All 60 months reconciled to the national total.

## Why select ports before full extraction

The port list determines which month–port–HS2 combinations the full pipeline
must request. Fixing 15 ports first limits acquisition and storage, gives both
teammates the same scope, and makes repeated runs comparable. The next scope
steps select 15–20 HS2 groups and then exactly 15 origin countries within the
chosen port/commodity scope. Complete all three selections before modeling.

Use only 2019–2023 to choose ports so that later 2024–2025 outcomes do not
influence the choice. This avoids one source of future-data leakage when those
later years are used for evaluation. It does not by itself establish a model's
training and evaluation split.

## Measure, scope, and aggregation

- Endpoint: `https://api.census.gov/data/timeseries/intltrade/imports/porths`.
- Request fields: `PORT,PORT_NAME,GEN_VAL_MO`, one request per month.
- Country and commodity dimensions remain unspecified to retrieve their totals.
- Rank all Census import ports, including airports, seaports, and land crossings.
  There is no seaport-only restriction in this selection rule.
- Score each port using `SUM(GEN_VAL_MO)` across the 60 selection months.
- Use integer dollar values, exclude the national `PORT='-'` total from ranks,
  and break equal-value ties by ascending port code.
- Keep port codes as four-character strings so leading zeros are preserved.

`GEN_VAL_MO` is general import **value in dollars**. A highest-value ranking
is not a ranking by vessel weight, tonnage, TEUs, or number of shipments.
Do not sum monthly year-to-date values (`GEN_VAL_YR`) or mix country totals
with country detail or multiple HS aggregation levels.

The all-port monthly-total query and default total behavior are documented in
the [Census International Trade API guide](https://www.census.gov/foreign-trade/reference/guides/Guide_to_International_Trade_Datasets.pdf).
See also the [endpoint's variable definitions](https://api.census.gov/data/timeseries/intltrade/imports/porths/variables.html).

## Run the selection

1. Activate the project `.venv` and install `requirements.txt`.
2. Put your own valid `CENSUS_API_KEY` in the root `.env`. Do not share it.
3. From the project root, run:

```bash
python -m pipeline.rank_ports
```

Settings live in `config/port_selection.json`. New successful responses are
cached in `data/raw/port_ranking_2019_2023/YYYY-MM.json`. Re-running resumes
from validated cached files, so a network interruption does not discard the
completed months. Once all responses are cached, ranking can run offline
without a key. The cache contains data responses, not request URLs or API keys.

Use `python -m pipeline.rank_ports --refresh` only when deliberately collecting
revised source data. Preserve the previous evidence if comparing revisions.
If the new result would change an existing saved port list, the command stops
before replacing that list. Review and archive the old selection before
changing the project's scope.

## Validation before a selection is saved

The command checks:

- All requested selection months have usable data.
- Each response has the expected columns and month, with no duplicate port-months.
- Values are nonnegative integer dollar amounts; missing values are not zero-filled.
- Any country or commodity codes returned are totals, not detail rows.
- Individual port values reconcile to the national value whenever a national
  total row is returned. The evidence explicitly records months where it is absent.
- Every selected port has all 60 observed monthly totals and positive cumulative value.
- Missing source port names are flagged and their values retained; the latest
  supplied name is used when available. A selected port must have a supplied
  name in at least one month. A missing name is not treated as missing value.
- At least 15 candidate ports exist.

The full ranking includes each candidate's observed-month count and annual
totals. Incomplete lower-ranked ports remain visible for review. If a top-ranked
port has fewer than 60 months, the command saves diagnostic rankings but stops
before writing the selected-port files; investigate the gaps before proceeding.

## Deliverables after a successful run

| File | Purpose |
| --- | --- |
| `config/ports.csv` | Fifteen selected ports with rank, code, name, annual values, cumulative value, and month count |
| `config/selected_ports.json` | Fixed port list, selection rule, and import-value coverage |
| `reports/port_ranking_2019_2023.csv` | All candidate ports, sorted by score |
| `reports/port_selection_evidence.json` | Monthly checks, source-file SHA-256 hashes, row counts, and coverage |
| `reports/port_selection_summary.md` | Readable results and the selected-port table |
| `data/processed/port_monthly_totals_2019_2023.csv` | Normalized source totals at one port per month |
| `data/raw/port_ranking_2019_2023/` | Retained raw responses for reproducibility |

Coverage is the selected ports' total import value divided by all ranked
individual ports' import value over the same selection period. It is separate
from the later coverage calculation for the chosen origin countries.

Share the selected configuration, ranking evidence, and relevant source-code
updates with your teammate. Each teammate supplies their own key. Keep the same
selected ports for every month of the full 2019–2025 MVP.

## Offline verification

```bash
python -m unittest discover -s tests -p 'test_rank_ports.py'
```

These checks use synthetic fixtures in temporary directories. They verify
aggregation, integer precision, duplicate rejection, reconciliation, fixed
selection dates, and offline cache behavior. Fixtures are never written into
the real project results or used as actual ranking evidence.
