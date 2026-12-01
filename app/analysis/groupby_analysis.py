"""Aggregate numeric columns by one or more category columns."""

from typing import Any, Dict, List

import pandas as pd

from app.excel.dates import looks_like_datetime
from app.exceptions import AnalysisError
from app.logger import logger


ALLOWED_AGGREGATIONS = (
    "mean", "sum", "count", "min", "max", "median", "std"
)
MAX_GROUPS = 50
MAX_AUTO_CARDINALITY = 50


def _auto_category_column(df: pd.DataFrame) -> str | None:
    """Pick a likely category column when the plan does not name one.

    Args:
        df: Table to inspect.

    Returns:
        Column label with 2-50 distinct text values, or None.
    """
    best = None
    best_cardinality = 0

    for index, column in enumerate(df.columns):
        series = df.iloc[:, index]
        if pd.api.types.is_numeric_dtype(series):
            continue
        try:
            if looks_like_datetime(series):
                continue
        except Exception:
            continue

        non_null = series.dropna()
        cardinality = int(non_null.nunique())
        if 2 <= cardinality <= MAX_AUTO_CARDINALITY and cardinality > best_cardinality:
            best = column
            best_cardinality = cardinality

    return best


def _normalise_by(df: pd.DataFrame, by) -> List[Any]:
    """Validate and normalise the grouping columns.

    Args:
        df: Table to inspect.
        by: Column name, list of names, or None for auto-detection.

    Returns:
        List of existing column labels.

    Raises:
        AnalysisError: If no usable grouping column is found.
    """
    if isinstance(by, str) or (by is not None and not isinstance(by, (list, tuple))):
        by = [by]

    if not by:
        auto = _auto_category_column(df)
        if auto is None:
            raise AnalysisError(
                "groupby needs a category column; none with 2-50 distinct "
                "values was found"
            )
        logger.info(f"groupby auto-selected category column '{auto}'")
        by = [auto]

    columns: List[Any] = []
    for name in by:
        if name not in df.columns:
            raise AnalysisError(
                f"groupby column '{name}' does not exist in the table"
            )
        columns.append(name)
    return columns


def _resolve_metrics(
    df: pd.DataFrame, metrics, exclude: List[Any]
) -> List[Any]:
    """Return the numeric columns to aggregate.

    Args:
        df: Table to inspect.
        metrics: Requested metric columns, or None for every numeric column.
        exclude: Columns already used for grouping.

    Returns:
        List of numeric column labels.

    Raises:
        AnalysisError: If no numeric metric column is available.
    """
    numeric_columns = [
        column
        for column in df.select_dtypes(include="number").columns
        if column not in exclude
    ]

    if metrics is None:
        if not numeric_columns:
            raise AnalysisError("groupby needs at least one numeric metric column")
        return numeric_columns

    if isinstance(metrics, str):
        metrics = [metrics]

    selected: List[Any] = []
    for name in metrics:
        if name not in df.columns:
            logger.warning(f"groupby metric '{name}' does not exist; skipping")
            continue
        if not pd.api.types.is_numeric_dtype(df[name]):
            logger.warning(f"groupby metric '{name}' is not numeric; skipping")
            continue
        if name not in selected:
            selected.append(name)

    if not selected:
        if not numeric_columns:
            raise AnalysisError("groupby needs at least one numeric metric column")
        logger.warning("No valid groupby metric; using every numeric column")
        return numeric_columns

    return selected


class GroupByAnalysis:
    """Aggregate numeric metrics over groups defined by category columns."""

    @staticmethod
    def aggregate(
        df: pd.DataFrame,
        by=None,
        metrics=None,
        agg: str = "mean",
        max_groups: int = MAX_GROUPS,
    ) -> Dict[str, Any]:
        """Group a table and aggregate its numeric metrics.

        Args:
            df: Full table, including category columns.
            by: Column name or list of names to group by. Multiple names
                produce a composite key (a simple pivot).
            metrics: Numeric columns to aggregate. Defaults to every
                numeric column except the grouping columns.
            agg: Aggregation function: mean, sum, count, min, max,
                median or std.
            max_groups: Maximum number of groups to return.

        Returns:
            Dict with group_by, metrics, agg, rows_used, groups (a list of
            records sorted by the first metric) and truncated (bool).

        Raises:
            AnalysisError: If the request cannot be satisfied.
        """
        try:
            by_columns = _normalise_by(df, by)
            metric_columns = _resolve_metrics(df, metrics, by_columns)

            aggregation = str(agg or "mean").lower()
            if aggregation not in ALLOWED_AGGREGATIONS:
                raise AnalysisError(
                    f"Unsupported aggregation '{agg}'; expected one of "
                    f"{', '.join(ALLOWED_AGGREGATIONS)}"
                )

            working = df.loc[:, list(by_columns) + list(metric_columns)].copy()
            working = working.dropna(subset=list(by_columns))

            for column in metric_columns:
                working[column] = pd.to_numeric(
                    working[column], errors="coerce"
                )

            working = working.dropna(subset=list(metric_columns), how="all")
            if working.empty:
                raise AnalysisError("No rows left to aggregate after cleaning")

            grouped = working.groupby(
                list(by_columns), dropna=True, sort=False
            )
            if aggregation == "count":
                aggregated = grouped[list(metric_columns)].count()
            else:
                aggregated = grouped[list(metric_columns)].agg(aggregation)

            summary = aggregated.reset_index()
            summary["count"] = grouped.size().to_numpy()

            summary = summary.sort_values(
                list(metric_columns)[0],
                ascending=False,
                na_position="last",
                kind="mergesort",
            )

            truncated = len(summary) > max_groups
            summary = summary.head(max_groups)

            groups: List[Dict[str, Any]] = []
            for _, row in summary.iterrows():
                key = " / ".join(str(row[column]) for column in by_columns)
                record: Dict[str, Any] = {
                    "group": key,
                    "count": int(row["count"]),
                }
                for column in metric_columns:
                    value = row[column]
                    record[str(column)] = (
                        None if pd.isna(value) else float(value)
                    )
                groups.append(record)

            logger.info(
                f"groupby '{', '.join(map(str, by_columns))}' produced "
                f"{len(groups)} group(s)"
            )

            return {
                "group_by": [str(column) for column in by_columns],
                "metrics": [str(column) for column in metric_columns],
                "agg": aggregation,
                "rows_used": int(len(working)),
                "groups": groups,
                "truncated": bool(truncated),
            }
        except AnalysisError:
            raise
        except Exception as e:
            logger.error("Group-by analysis failed: %s", e)
            raise AnalysisError(f"Group-by analysis failed: {e}") from e
