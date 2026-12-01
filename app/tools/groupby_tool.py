from typing import Any, Dict

import pandas as pd

from app.analysis.groupby_analysis import GroupByAnalysis
from app.exceptions import ToolNotFoundError
from app.logger import logger


def run_groupby(
    df: pd.DataFrame,
    by=None,
    metrics=None,
    agg: str = "mean",
) -> Dict[str, Any]:
    """Aggregate numeric columns by one or more category columns.

    Args:
        df: The full table, including text/category columns.
        by: Column name or names to group by.
        metrics: Numeric columns to aggregate.
        agg: Aggregation function name.

    Returns:
        Dict with the grouped records and metadata.
    """
    try:
        return GroupByAnalysis.aggregate(
            df, by=by, metrics=metrics, agg=agg
        )
    except Exception as e:
        logger.error(f"Group-by analysis failed: {e}")
        raise ToolNotFoundError(f"Group-by analysis failed: {e}") from e


def register() -> Dict[str, Any]:
    """Register the group-by tool in the tool registry.

    Returns:
        Dict describing the tool's function and input type.
    """
    return {
        "groupby": {
            "func": run_groupby,
            "input": "dataframe"
        }
    }
