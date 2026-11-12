#!/usr/bin/env bash
# Create the agreed tables only in an EMPTY local supplychain database.
# Run interactively from a terminal: bash database/setup_phase4_empty.sh
# The administrator password is prompted locally, never saved by this script.
set -euo pipefail
cd "$(dirname "$0")/.."
SCFM_MYSQL_BIN="${SCFM_MYSQL_BIN:-/usr/local/mysql/bin/mysql}"
SCFM_ADMIN_USER="${SCFM_ADMIN_USER:-root}"
{
  cat database/phase4_empty_guard.sql
  cat database/Create/*.sql
  cat database/Staging/01_create_stage_trade_flows.sql
} | "$SCFM_MYSQL_BIN" --protocol=TCP -h 127.0.0.1 -u "$SCFM_ADMIN_USER" -p --batch supplychain
