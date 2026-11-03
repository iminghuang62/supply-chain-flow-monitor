"""Load the shared MVP scope and generate inclusive monthly periods."""

import json
from datetime import date
from pathlib import Path


DEFAULT_CONFIG = Path(__file__).resolve().parents[1] / "config" / "project.json"


def _parse_month(value: object, field: str) -> date:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a month in YYYY-MM format.")

    try:
        parsed = date.fromisoformat(f"{value}-01")
    except ValueError:
        raise ValueError(f"{field} must be a valid month in YYYY-MM format.") from None

    if value != f"{parsed.year:04d}-{parsed.month:02d}":
        raise ValueError(f"{field} must use YYYY-MM format.")
    return parsed


def month_range(start_month: str, end_month: str) -> list[str]:
    """Return inclusive YYYY-MM periods from validated date bounds."""
    start = _parse_month(start_month, "start_month")
    end = _parse_month(end_month, "end_month")
    if start > end:
        raise ValueError("start_month must be on or before end_month.")

    first = start.year * 12 + start.month - 1
    last = end.year * 12 + end.month - 1
    return [
        f"{index // 12:04d}-{index % 12 + 1:02d}"
        for index in range(first, last + 1)
    ]


def get_mvp_months(config_path: str | Path = DEFAULT_CONFIG) -> list[str]:
    """Return every configured month, including both start and end months."""
    settings = json.loads(Path(config_path).read_text(encoding="utf-8"))
    if not isinstance(settings, dict):
        raise ValueError("Project configuration must be a JSON object.")
    return month_range(settings.get("start_month"), settings.get("end_month"))


def main() -> None:
    months = get_mvp_months()
    print(f"MVP date range: {months[0]} through {months[-1]} (inclusive)")
    print(f"Monthly periods: {len(months)}")


if __name__ == "__main__":
    main()
