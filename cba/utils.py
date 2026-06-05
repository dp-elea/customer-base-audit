"""
Utility functions for Customer-Base Audit pipeline.
"""

from datetime import datetime
from typing import Tuple
import pandas as pd


def parse_period(period_str: str, grain: str) -> str:
    """
    Parse a period string into a date that can be used with DATE_TRUNC.

    Args:
        period_str: Period string (e.g., "2024-Q4", "2024-12", "2024")
        grain: Period grain ("quarter", "month", "year")

    Returns:
        ISO date string suitable for SQL DATE_TRUNC

    Examples:
        parse_period("2024-Q4", "quarter") -> "2024-10-01"
        parse_period("2024-12", "month") -> "2024-12-01"
        parse_period("2024", "year") -> "2024-01-01"
    """
    period_str = period_str.strip()

    if grain == "quarter":
        # Parse "2024-Q4" or "2024Q4"
        if '-Q' in period_str or 'Q' in period_str:
            year_str, q_str = period_str.replace('-', '').split('Q')
            year = int(year_str)
            quarter = int(q_str)
            month = (quarter - 1) * 3 + 1
            return f"{year:04d}-{month:02d}-01"
        else:
            raise ValueError(f"Invalid quarter format: {period_str}. Expected format: '2024-Q4'")

    elif grain == "month":
        # Parse "2024-12" or "2024-12-01"
        if len(period_str) == 7:  # "2024-12"
            return f"{period_str}-01"
        elif len(period_str) == 10:  # "2024-12-01"
            return period_str
        else:
            raise ValueError(f"Invalid month format: {period_str}. Expected format: '2024-12'")

    elif grain == "year":
        # Parse "2024"
        if len(period_str) == 4:
            return f"{period_str}-01-01"
        else:
            raise ValueError(f"Invalid year format: {period_str}. Expected format: '2024'")

    else:
        raise ValueError(f"Unsupported grain: {grain}")


def format_period(date_val, grain: str) -> str:
    """
    Format a date value as a period string.

    Args:
        date_val: Date value (string, datetime, or pandas Timestamp)
        grain: Period grain ("quarter", "month", "year")

    Returns:
        Formatted period string
    """
    if isinstance(date_val, str):
        date_val = pd.to_datetime(date_val)

    if grain == "quarter":
        year = date_val.year
        quarter = (date_val.month - 1) // 3 + 1
        return f"{year}-Q{quarter}"
    elif grain == "month":
        return date_val.strftime("%Y-%m")
    elif grain == "year":
        return str(date_val.year)
    else:
        return str(date_val.date())


def is_sequential_periods(prior: str, current: str, grain: str) -> bool:
    """
    Check if two periods are consecutive (vs year-over-year comparison).

    Args:
        prior: Prior period string
        current: Current period string
        grain: Period grain

    Returns:
        True if periods are consecutive, False if they're year-over-year
    """
    prior_date = pd.to_datetime(parse_period(prior, grain))
    current_date = pd.to_datetime(parse_period(current, grain))

    if grain == "quarter":
        diff_quarters = (current_date.year - prior_date.year) * 4 + \
                       ((current_date.month - 1) // 3 - (prior_date.month - 1) // 3)
        return diff_quarters == 1
    elif grain == "month":
        diff_months = (current_date.year - prior_date.year) * 12 + \
                     (current_date.month - prior_date.month)
        return diff_months == 1
    elif grain == "year":
        return current_date.year - prior_date.year == 1

    return False
