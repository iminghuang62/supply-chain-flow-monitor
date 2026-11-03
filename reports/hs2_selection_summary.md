# HS2 selection results

HS2 means a two-digit Harmonized System commodity category. For example, 84 covers machinery and mechanical appliances, and 85 covers electrical machinery and equipment.

Selected 20 groups by cumulative monthly general import value from 2019-01 through 2023-12, within the 15 frozen ports and across all countries.

Selected value: **$6,865,285,646,084**. All-commodity value within selected ports: **$8,248,922,708,778**. Coverage: **83.23%**. The top 15 alone cover 77.10%.

All **900 port-month totals** reconcile exactly to the saved all-commodity baseline. Validated **86,691 port–HS2–month rows** across **97 candidate groups**.

| Rank | HS2 | Description | 2019–2023 import value (USD) | Cumulative coverage |
| --- | --- | --- | ---: | ---: |
| 1 | 84 | NUCLEAR REACTORS, BOILERS, MACHINERY AND MECHANICAL APPLIANCES; PARTS THEREOF | $1,307,479,595,492 | 15.85% |
| 2 | 85 | ELECTRICAL MACHINERY AND EQUIPMENT AND PARTS THEREOF; SOUND RECORDERS AND REPRODUCERS, TELEVISION RECORDERS AND REPRODUCERS, PARTS AND ACCESSORIES | $1,169,097,558,064 | 30.02% |
| 3 | 87 | VEHICLES, OTHER THAN RAILWAY OR TRAMWAY ROLLING STOCK, AND PARTS AND ACCESSORIES THEREOF | $843,436,674,156 | 40.25% |
| 4 | 30 | PHARMACEUTICAL PRODUCTS | $510,002,087,655 | 46.43% |
| 5 | 27 | MINERAL FUELS, MINERAL OILS AND PRODUCTS OF THEIR DISTILLATION; BITUMINOUS SUBSTANCES; MINERAL WAXES | $373,461,457,050 | 50.96% |
| 6 | 71 | NATURAL OR CULTURED PEARLS, PRECIOUS OR SEMIPRECIOUS STONES, PRECIOUS METALS; PRECIOUS METAL CLAD METALS, ARTICLES THEREOF; IMITATION JEWELRY; COIN | $356,372,183,602 | 55.28% |
| 7 | 90 | OPTICAL, PHOTOGRAPHIC, CINEMATOGRAPHIC, MEASURING, CHECKING, PRECISION, MEDICAL OR SURGICAL INSTRUMENTS AND APPARATUS; PARTS AND ACCESSORIES THEREOF | $255,365,119,005 | 58.37% |
| 8 | 98 | SPECIAL CLASSIFICATION PROVISIONS, NESOI | $247,590,043,752 | 61.38% |
| 9 | 39 | PLASTICS AND ARTICLES THEREOF | $234,948,964,431 | 64.22% |
| 10 | 94 | FURNITURE;BEDDING,MATTRESSES,SUPPORTS,CUSHIONS,STUFFED FURNISH;LUMINAIRES,LIGHTING FITTINGS,NESOI;ILLUMINATED SIGNS,NAME-PLATES ETC;PREFAB BUILDINGS | $234,644,596,869 | 67.07% |
| 11 | 29 | ORGANIC CHEMICALS | $202,388,822,712 | 69.52% |
| 12 | 61 | ARTICLES OF APPAREL AND CLOTHING ACCESSORIES, KNITTED OR CROCHETED | $168,373,903,594 | 71.56% |
| 13 | 73 | ARTICLES OF IRON OR STEEL | $161,633,686,523 | 73.52% |
| 14 | 95 | TOYS, GAMES AND SPORTS EQUIPMENT; PARTS AND ACCESSORIES THEREOF | $155,811,955,065 | 75.41% |
| 15 | 62 | ARTICLES OF APPAREL AND CLOTHING ACCESSORIES, NOT KNITTED OR CROCHETED | $138,980,387,070 | 77.10% |
| 16 | 40 | RUBBER AND ARTICLES THEREOF | $127,305,918,402 | 78.64% |
| 17 | 64 | FOOTWEAR, GAITERS AND THE LIKE; PARTS OF SUCH ARTICLES | $114,946,834,749 | 80.03% |
| 18 | 22 | BEVERAGES, SPIRITS AND VINEGAR | $89,077,701,240 | 81.11% |
| 19 | 72 | IRON AND STEEL | $88,104,981,232 | 82.18% |
| 20 | 76 | ALUMINUM AND ARTICLES THEREOF | $86,263,175,421 | 83.23% |

HS2 98 is the source's **Special classification provisions, NESOI** category. It remains included under the predeclared rule that all valid two-digit groups are eligible; retain that label when interpreting results.

## Why select categories now

The fixed HS2 list bounds extraction and modeling, gives both teammates the same categories, and defines the scope for selecting origin countries next. Only 2019–2023 influences this decision; keep the list constant for all 2019–2025 MVP months.

The predeclared 20-group limit is within the requested 15–20 range. Coverage uses all-commodity value at the selected ports as its denominator, which differs from the nationwide denominator used for port selection.

The source omits 609 combinations relative to the full port–HS2–month grid. They were not zero-filled. Every port-month's returned HS2 values still reconcile to its all-commodity total; review individual series completeness before modeling.

## Files to share

- `config/commodities.csv`: selected groups, annual values, coverage, and observation counts.
- `config/selected_hs2.json`: fixed codes, port scope, and selection rule.
- `reports/hs2_ranking_2019_2023.csv`: all candidate groups.
- `reports/hs2_selection_evidence.json`: reconciliation and source-file hashes.

Authenticated request URLs and API keys are not stored in these files.

Sources: [Census variable definitions](https://api.census.gov/data/timeseries/intltrade/imports/porths/variables.html) and [trade API guide](https://www.census.gov/foreign-trade/reference/guides/Guide_to_International_Trade_Datasets.pdf).
