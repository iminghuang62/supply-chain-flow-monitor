"""Calendar-aware monthly changes for one port and one HS2 group."""

from decimal import Decimal


def month_number(period: str) -> int:
    """Convert YYYY-MM to an ordinal month for exact calendar comparisons."""
    year, month = map(int, period.split("-"))
    if not 1 <= month <= 12:
        raise ValueError(f"Invalid month: {period}")
    return year * 12 + month - 1


def month_label(number: int) -> str:
    year, month = divmod(number, 12)
    return f"{year:04d}-{month + 1:02d}"


def history_start_month(display_start: str, earliest_month: str) -> str:
    """Request up to one year of history for the first displayed YoY value."""
    return month_label(max(month_number(earliest_month), month_number(display_start) - 12))


def _change(current: object, prior: object) -> Decimal | None:
    if current is None or prior is None:
        return None
    current_value, prior_value = Decimal(current), Decimal(prior)
    if prior_value == 0:
        return None
    return ((current_value - prior_value) * 100 / prior_value).quantize(Decimal("0.01"))


def prepare_trend_rows(source_rows: list[dict], start_month: str, end_month: str) -> list[dict]:
    """Return observed display months; missing or zero comparison bases stay N/A."""
    start, end = month_number(start_month), month_number(end_month)
    if start > end:
        raise ValueError("Start month must be no later than end month.")
    by_month = {}
    for row in source_rows:
        number = month_number(row["period"])
        if number in by_month:
            raise ValueError(f"Duplicate monthly trend row: {row['period']}")
        by_month[number] = row

    result = []
    for number in sorted(by_month):
        if not start <= number <= end:
            continue
        row = dict(by_month[number])
        current = row["import_value_usd"]
        row["mom_change_pct"] = _change(
            current, by_month[number - 1]["import_value_usd"] if number - 1 in by_month else None
        )
        row["yoy_change_pct"] = _change(
            current, by_month[number - 12]["import_value_usd"] if number - 12 in by_month else None
        )
        result.append(row)
    return result
