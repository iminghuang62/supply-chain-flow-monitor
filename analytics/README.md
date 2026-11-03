# Analytics

Put reusable metric calculations and analytical transformations here. Keep
source data under `data/` and generated reports under `reports/generated/`.

Use [the Census data dictionary](../DATA_DICTIONARY.md) to label every metric.
General import-value models use USD; weight models identify the transport
mode and kg unit. Keep vessel, air, and containerized-vessel measures separate.
Do not add overlapping containerized-vessel and vessel weights, sum monthly
YTD values, or interpret missing weight as zero. Display conversions and any
derived ratios must retain explicit unit and coverage labels.

## Frozen population before forecasting or anomaly scoring

New modeling modules must use the same verified scope as extraction:

```python
from pipeline.scope import load_frozen_scope

scope = load_frozen_scope()
run_metadata = {
    "scope_version": scope.scope_version,
    "scope_sha256": scope.sha256,
}
```

Use `scope.months`, `scope.ports`, `scope.hs2_codes`, and `scope.country_codes`.
They are immutable tuples, with the same membership for all 84 MVP months.
Filter country-level input before building the port-HS2-month modeling panel.
Do not rerank or replace members in monthly loops, holdout periods, or anomaly
leaderboards. Define any missing-data treatment separately from membership.

Persist the scope version and hash in dataset/model run metadata. After loading
an existing model's metadata, verify its expected fingerprint before forecasting
or scoring:

```python
scope = load_frozen_scope(expected_sha256=run_metadata["scope_sha256"])
```

Keep input preprocessing and any train/evaluation split separate from the
2019–2023 scope-selection period. The frozen MVP window is January 2019 through
December 2025; freezing membership alone does not define a train/test split or
complete the monthly data. No forecast or anomaly implementation exists yet.

For an agreed scope change, create a new version, explicitly load its snapshot,
and rebuild/revalidate affected datasets and models. Preserve prior versions.
