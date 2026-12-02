import numpy as np
import pandas as pd

from app.excel.dates import find_date_columns, infer_period, looks_like_datetime


def test_iso_date_strings_are_detected():
    series = pd.Series(["2024-01-01", "2024-02-01", "2024-03-01"])

    assert looks_like_datetime(series) is True


def test_category_labels_are_not_dates():
    series = pd.Series(["north", "south", "west", "north"])

    assert looks_like_datetime(series) is False


def test_numeric_columns_are_not_treated_as_dates():
    assert looks_like_datetime(pd.Series([2024, 2025, 2026])) is False


def test_find_date_columns_returns_only_dates():
    df = pd.DataFrame({
        "Date": ["2024-01-01", "2024-02-01"],
        "Region": ["north", "south"],
        "Sales": [1.0, 2.0],
    })

    assert find_date_columns(df) == ["Date"]


def test_infer_period_finds_repeating_cycle():
    values = [10.0, 20.0, 30.0, 40.0] * 6

    assert infer_period(values) == 4


def test_infer_period_finds_monthly_cycle():
    values = [float(np.sin(2 * np.pi * index / 12)) for index in range(48)]

    assert infer_period(values) == 12


def test_infer_period_returns_none_for_pure_trend():
    values = [float(index) for index in range(40)]

    assert infer_period(values) is None


def test_infer_period_returns_none_for_short_series():
    assert infer_period([1.0, 2.0, 3.0]) is None
