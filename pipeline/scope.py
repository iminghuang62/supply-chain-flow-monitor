"""Shared, immutable scope loader for extraction, forecasting, and anomalies."""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from pipeline.date_range import month_range


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCOPE = ROOT / "config" / "frozen_scope_v1.json"
SOURCE_FILES = (
    "config/project.json", "config/selected_ports.json",
    "config/selected_hs2.json", "config/selected_countries.json",
)
SCOPE_FIELDS = (
    "schema_version", "scope_version", "frozen", "start_month", "end_month",
    "selection_start_month", "selection_end_month", "ports", "hs2_codes", "country_codes",
)


@dataclass(frozen=True)
class FrozenScope:
    scope_version: str
    start_month: str
    end_month: str
    selection_start_month: str
    selection_end_month: str
    ports: tuple[str, ...]
    hs2_codes: tuple[str, ...]
    country_codes: tuple[str, ...]
    months: tuple[str, ...]
    sha256: str

    @property
    def logical_combination_count(self) -> int:
        """Possible month-port-HS2-country keys, not an observed row count."""
        return len(self.months) * len(self.ports) * len(self.hs2_codes) * len(self.country_codes)

    def validate_membership(self, *, period: str, port_code: str, hs2_code: str, country_code: str) -> None:
        """Reject a raw trade-flow key outside this fixed study population."""
        if period not in self.months or port_code not in self.ports or hs2_code not in self.hs2_codes or country_code not in self.country_codes:
            raise ValueError("Trade-flow key is outside the frozen scope.")


def validate_manifest(data: object) -> None:
    if not isinstance(data, dict):
        raise ValueError("Frozen scope must be a JSON object.")
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1 or data.get("frozen") is not True:
        raise ValueError("Expected a frozen scope with schema_version 1.")
    version = data.get("scope_version")
    if not isinstance(version, str) or not re.fullmatch(r"v[1-9][0-9]*", version):
        raise ValueError("Scope version must be v1, v2, or another positive version.")
    months = month_range(data.get("start_month"), data.get("end_month"))
    selection_months = month_range(data.get("selection_start_month"), data.get("selection_end_month"))
    if selection_months[0] < months[0] or selection_months[-1] > months[-1]:
        raise ValueError("Selection period must be contained in the MVP period.")
    for field, width, minimum, maximum in (
        ("ports", 4, 10, 15), ("hs2_codes", 2, 15, 20), ("country_codes", 4, 15, 15),
    ):
        values = data.get(field)
        if not isinstance(values, list) or not minimum <= len(values) <= maximum:
            raise ValueError(f"Invalid frozen member count for {field}.")
        if not all(isinstance(v, str) and len(v) == width and v.isascii() and v.isdigit() for v in values):
            raise ValueError(f"Frozen {field} must contain {width}-digit strings.")
        if len(set(values)) != len(values):
            raise ValueError(f"Duplicate members in frozen {field}.")
    sources = data.get("source_files")
    if not isinstance(sources, dict) or set(sources) != set(SOURCE_FILES):
        raise ValueError("Frozen scope must record all four public source files.")
    if not all(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) for value in sources.values()):
        raise ValueError("Invalid source-file SHA-256 in frozen scope.")


def load_frozen_scope(scope_path: str | Path = DEFAULT_SCOPE, checksum_path: str | Path | None = None,
                      *, expected_sha256: str | None = None) -> FrozenScope:
    """Verify the saved bytes and return immutable members, without API/DB access.

    Only the snapshot and checksum are needed at runtime. Current selection
    files are checked separately by ``python -m pipeline.freeze_scope --check``.
    """
    path = Path(scope_path)
    checksum = Path(checksum_path) if checksum_path is not None else path.with_suffix(".sha256")
    if not path.is_file() or not checksum.is_file():
        raise ValueError("Frozen snapshot/checksum pair is incomplete. Run or review the freeze step.")
    content = path.read_bytes()
    expected = checksum.read_text(encoding="utf-8").strip()
    actual = hashlib.sha256(content).hexdigest()
    if not re.fullmatch(r"[0-9a-f]{64}", expected) or actual != expected:
        raise ValueError("Frozen scope checksum mismatch. Stop and review; do not regenerate v1's checksum.")
    if expected_sha256 is not None and actual != expected_sha256:
        raise ValueError("Frozen scope does not match the scope recorded for this run or model.")
    data = json.loads(content)
    validate_manifest(data)
    return FrozenScope(
        scope_version=data["scope_version"], start_month=data["start_month"], end_month=data["end_month"],
        selection_start_month=data["selection_start_month"], selection_end_month=data["selection_end_month"],
        ports=tuple(data["ports"]), hs2_codes=tuple(data["hs2_codes"]), country_codes=tuple(data["country_codes"]),
        months=tuple(month_range(data["start_month"], data["end_month"])), sha256=actual,
    )
