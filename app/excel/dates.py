"""Helpers for detecting date columns and inferring seasonal periods."""

from typing import Iterable

import numpy as np
import pandas as pd

from app.logger import logger


SAMPLE_SIZE = 20
MIN_PARSE_RATIO = 0.8
MIN_PERIOD = 2
MAX_PERIOD = 60
MIN_PERIOD_STRENGTH = 0.35


def _sample(values: pd.Series, sample_size: int = SAMPLE_SIZE) -> pd.Series:
    """Return an evenly spaced sample of a series.

    Args:
        values: Series to sample.
        sample_size: Maximum number of values to return.

    Returns:
        A sampled series with at most ``sample_size`` values.
    """
    if len(values) <= sample_size:
        return values
    step = max(1, len(values) // sample_size)
    return values.iloc[::step].head(sample_size)


def _to_datetime(values) -> pd.Series:
    """Parse values as datetimes, tolerating mixed formats.

    Args:
        values: Iterable of values to parse.

    Returns:
        A datetime series; unparseable values become NaT.
    """
    try:
        return pd.to_datetime(values, errors="coerce", format="mixed")
    except (TypeError, ValueError):
        return pd.to_datetime(values, errors="coerce")


def looks_like_datetime(series: pd.Series, min_ratio: float = MIN_PARSE_RATIO) -> bool:
    """Return True when most non-null values in a column parse as dates.

    Only a sample is parsed so the check stays cheap on large sheets.

    Args:
        series: Column to inspect.
        min_ratio: Minimum share of parseable sample values.

    Returns:
        True when the column looks like dates rather than labels.
    """
    if pd.api.types.is_datetime64_any_dtype(series):
        return True
    if pd.api.types.is_numeric_dtype(series):
        return False

    non_null = series.dropna()
    if len(non_null) < 2:
        return False

    sample = _sample(non_null.astype(str))
    try:
        parsed = _to_datetime(sample)
    except Exception as e:
        logger.warning(f"Could not test date column: {e}")
        return False

    ratio = float(parsed.notna().mean())
    return ratio >= min_ratio and int(parsed.nunique()) >= 2


def find_date_columns(df: pd.DataFrame) -> list:
    """Return the labels of columns that look like dates.

    Args:
        df: Table to inspect.

    Returns:
        List of column labels in their original order.
    """
    columns = []
    for index, column in enumerate(df.columns):
        try:
            if looks_like_datetime(df.iloc[:, index]):
                columns.append(column)
        except Exception as e:
            logger.warning(f"Could not check column '{column}' for dates: {e}")
    return columns


def parse_datetime_column(series: pd.Series) -> pd.Series | None:
    """Parse a column into datetimes, returning None when it is not date-like.

    Args:
        series: Column to parse.

    Returns:
        A datetime series, or None when the column is not date-like.
    """
    if not looks_like_datetime(series):
        return None
    return _to_datetime(series)


def infer_period(
    values: Iterable[float],
    min_period: int = MIN_PERIOD,
    max_period: int | None = None,
    min_strength: float = MIN_PERIOD_STRENGTH,
) -> int | None:
    """Infer the dominant seasonal period of a series.

    The series is detrended with a linear fit, then autocorrelation is
    computed. The first local maximum at or above ``min_strength`` is
    returned. Linear trends alone therefore do not produce a period.

    Args:
        values: Numeric series.
        min_period: Smallest period to consider.
        max_period: Largest period to consider; defaults to half the
            series length, capped at 60.
        min_strength: Minimum autocorrelation for a peak to count.

    Returns:
        The inferred period, or None when no clear seasonality is found.
    """
    arr = np.asarray(list(values), dtype=float)
    arr = arr[~np.isnan(arr)]
    size = arr.size

    if size < 8:
        return None

    if max_period is None:
        max_period = min(size // 2, MAX_PERIOD)

    if max_period < min_period:
        return None

    index = np.arange(size, dtype=float)
    slope, intercept = np.polyfit(index, arr, 1)
    detrended = arr - (slope * index + intercept)

    denominator = float(np.dot(detrended, detrended))
    if denominator == 0.0:
        return None

    acf = np.array(
        [
            float(np.dot(detrended[:-lag], detrended[lag:])) / denominator
            for lag in range(1, max_period + 1)
        ]
    )

    best_lag = None
    best_value = 0.0

    for offset in range(min_period - 1, acf.size):
        value = float(acf[offset])
        if value < min_strength:
            continue
        left = float(acf[offset - 1]) if offset > 0 else float("-inf")
        right = float(acf[offset + 1]) if offset + 1 < acf.size else float("-inf")
        if value >= left and value >= right and value > best_value:
            best_value = value
            best_lag = offset + 1

    if best_lag is None:
        return None

    logger.info(
        f"Inferred seasonal period {best_lag} (autocorrelation {best_value:.2f})"
    )
    return best_lag
