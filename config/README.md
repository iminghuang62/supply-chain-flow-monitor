# Configuration

Keep non-secret settings and example configuration here. Store API keys and
database credentials in the ignored root `.env` file or process environment.
Start with the root `.env.example` template.

`project.json` defines the shared MVP date bounds: January 2019 through
December 2025, inclusive. Month values use `YYYY-MM` format. Both teammates
should use the same copy of this file.

The pipeline's `get_mvp_months()` helper reads these bounds and generates all
84 monthly periods. From the project root, verify the scope with:

```bash
python -m pipeline.date_range
```

`port_selection.json` separately sets the 2019–2023 selection period and a
15-port limit. It ranks all Census ports by import value, including sea, air,
and land ports. This selection period does not shorten the full 2019–2025 MVP.

After a successful `python -m pipeline.rank_ports` run, `ports.csv` contains
the selected ports with ranking evidence and `selected_ports.json` stores
their codes and the selection rule. Share these non-secret settings with your
teammate and keep the same port list across all MVP months.

`hs2_selection.json` sets the next scope step: the top 20 two-digit commodity
groups by 2019–2023 import value within the saved selected ports, across all
countries. Run `python -m pipeline.rank_hs2` to generate `commodities.csv` and
`selected_hs2.json` after source validation. Share the completed files and use
the same groups across every full-MVP month.

The completed 20-group selection covers 83.23% of 2019–2023 import value within
the selected ports. The CSV includes annual values, 900 observed port-months
per selected group, and cumulative coverage; the JSON stores the fixed list.

`country_selection.json` sets the final scope step: exactly 15 origin
countries/areas maximizing 2019–2023 value within the saved ports and HS2 groups.
Run `python -m pipeline.rank_countries` to produce `countries.csv` and
`selected_countries.json` after country-code and source-total validation.
These lists remain fixed across all 84 full-MVP months.

The completed 15-country selection retains $5,520,002,240,731, or 80.40% of
2019–2023 value within the selected ports and HS2 groups. `countries.csv`
contains ranks, annual values, reference codes, and shares. All three selected
lists are now available for the shared full-extraction scope.

## Frozen scope v1

`frozen_scope_v1.json` is the canonical modeling/extraction snapshot, paired
with `frozen_scope_v1.sha256`. It fixes the selected lists for all 84 MVP months
and records the selection period separately. Share these exact files with
your teammate instead of creating separate v1 snapshots on each computer.

```bash
python -m pipeline.freeze_scope --check
```

Use `pipeline.scope.load_frozen_scope()` at runtime. It checks the fingerprint,
validates the schema, and returns immutable tuples. Source membership/date
drift is checked by the command above; runtime loading requires only the
snapshot and checksum, making it suitable for a reproducible dataset/model
package. An optional `expected_sha256` pins a model to its original scope.

Create a reviewed v2 for intentional changes; preserve both v1 files and
record the new scope version and hash in affected datasets and model results.
