# Database

Put versioned MySQL schema definitions and migrations here. Keep local server
files in `local/` and database dumps in `dumps/`; both paths are ignored.

The user's working local server was confirmed as MySQL 8.4.11 by the smoke
test. A client version can differ from the connected server. Verify your own
local project connection with:

```bash
mysql --protocol=TCP -h 127.0.0.1 -u scfm_app -p supplychain -e 'SELECT VERSION();'
```

The local project account and driver have been set up, but project table DDL
and migrations are not implemented yet. Use an administrator or an appropriate
migration account for schema changes.

## Measure contract for upcoming tables

Follow [the shared data dictionary](../DATA_DICTIONARY.md) for source units and
proposed fact names:

| Proposed monthly column | Unit | Proposed exact type |
| --- | --- | --- |
| `general_import_value_usd` | USD | `DECIMAL(20,0)` |
| `vessel_shipping_weight_kg` | kg | `DECIMAL(20,0)` |
| `air_shipping_weight_kg` | kg | `DECIMAL(20,0)` |
| `containerized_vessel_shipping_weight_kg` | kg | `DECIMAL(20,0)` |

Keep missing values as `NULL` or reject/flag them under an explicit rule, and
validate nonnegativity. Store mode-specific weights separately; do not add
containerized-vessel weight to vessel weight. Aggregate each measure
independently across the frozen countries in the port-HS2-month mart.
Review numeric precision for aggregate destination columns. These are schema
instructions; no tables are created by this documentation update.
