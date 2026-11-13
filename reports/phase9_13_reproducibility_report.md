# Phase 9.13: repeatable commands and evidence package

**PASS:** repeatable commands, versioned code/configuration, inputs and evidence packaged and verified.

- All steps 9.1-9.12 have completed evidence for the relevant scope; 9.6-9.12 identify the same immutable run.
- Calculation checks: 41 passed, zero skipped. Database persistence: seven real-MySQL tests passed on a disposable server.
- [Command guide](../analytics/PHASE9_COMMANDS.md) lists every numbered command. `py -m analytics.run_phase9` executes all 13 in order and stops on an exception; optional inclusive start/end flags support continuation.
- ZIP: `reports/generated/phase9/phase9_analysis_e95570722350ef521ff14cb1_16bbdfb89974.zip` (20,613,097 bytes, 283 files plus checksum inventory).
- SHA-256: `11040af9a8bcca9cdfab61c5f2e2f2c7fdc64cb2f9648b2eadcce2a5f9201bb0`. Every archive member was read back and compared with `PACKAGE_SHA256.json`; ZIP CRC verification passed.
- Explicit public-code/configuration allowlists exclude environment credentials, database directories and SQL dumps. Input snapshots, model/scoring policies, calibration lineage, classified scores, reviews and receipts are included.
- Exact public implementation bytes and environment information are retained under the run directory. A notebook is not needed to reproduce the calculations.

See [the final report](phase9_final_report.md) for all 13 completion entries. Forecast/error/score computations can be reproduced from archived evidence; persistence and country-context checks additionally require the matching restored MySQL database. Changed historical actuals do not silently overwrite saved scores.

Run `e95570722350ef521ff14cb1`. Reproduce packaging with `py -m analytics.package_phase9`.

