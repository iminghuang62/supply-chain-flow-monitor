# Port selection results

Selected the top 15 Census import ports by cumulative `GEN_VAL_MO` from 2019-01 through 2023-12, inclusive.

All 60 months were processed. Each selected port has 60 observed monthly totals. The ranking includes sea, air, and land ports, all commodities, and all countries.

Selected import value: **$8,248,922,708,778**. All-port import value: **$13,967,977,488,832**. Selection coverage: **59.06%**.

| Rank | Port code | Port name | 2019–2023 import value (USD) | Months |
| --- | --- | --- | ---: | ---: |
| 1 | 2704 | LOS ANGELES, CA | $1,287,672,618,025 | 60 |
| 2 | 3901 | CHICAGO, IL | $1,091,825,120,840 | 60 |
| 3 | 1003 | NEWARK, NJ | $1,012,663,682,242 | 60 |
| 4 | 2304 | LAREDO, TX | $787,608,287,854 | 60 |
| 5 | 1012 | JFK INTERNATIONAL AIRPORT, NY | $647,105,175,182 | 60 |
| 6 | 1703 | SAVANNAH, GA | $460,698,176,832 | 60 |
| 7 | 5301 | HOUSTON, TX | $405,086,566,385 | 60 |
| 8 | 2720 | LOS ANGELES INTERNATIONAL AIRPORT, CA | $379,902,602,500 | 60 |
| 9 | 2709 | LONG BEACH, CA | $373,938,239,756 | 60 |
| 10 | 3801 | DETROIT, MI | $358,343,320,925 | 60 |
| 11 | 2002 | NEW ORLEANS, LA | $315,693,664,399 | 60 |
| 12 | 1601 | CHARLESTON, SC | $298,198,960,841 | 60 |
| 13 | 3802 | PORT HURON, MI | $297,017,825,954 | 60 |
| 14 | 1401 | NORFOLK-NEWPORT NEWS, VA | $294,538,800,779 | 60 |
| 15 | 1303 | BALTIMORE, MD | $238,629,666,264 | 60 |

## Evidence and interpretation

- `config/ports.csv`: selected ports with ranks, annual values, and coverage counts.
- `config/selected_ports.json`: the fixed port-code list and selection rule.
- `reports/port_ranking_2019_2023.csv`: every candidate port, including unselected ports.
- `reports/port_selection_evidence.json`: monthly validation and raw-file SHA-256 hashes.
- Raw responses are cached under `data/raw/`; authenticated request URLs are not saved.

`GEN_VAL_MO` measures import value in dollars, not tonnage or container counts. National totals are excluded from candidate ranks. Do not add those totals to individual ports or mix country/commodity detail into the port totals.

Missing port names occurred in 82 source rows. Those values are retained and flagged rather than dropped. See the evidence JSON and monthly CSV for the affected codes and observations.

Selecting ports first fixes the scope for subsequent commodity and country selection, reduces extraction size, and gives both teammates identical inputs. The 2024–2025 outcomes do not influence this selection. Keep the list constant across the full 2019–2025 MVP before modeling.
