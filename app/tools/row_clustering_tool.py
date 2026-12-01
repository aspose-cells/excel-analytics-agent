from typing import Any, Dict

import pandas as pd

from app.analysis.row_clustering import RowClusteringAnalysis
from app.exceptions import ToolNotFoundError
from app.logger import logger


def run_row_clustering(
    df: pd.DataFrame,
    features=None,
    k: int | None = None,
) -> Dict[str, Any]:
    """Cluster rows across several numeric features with K-Means.

    Args:
        df: The full table.
        features: Numeric columns used as features.
        k: Number of clusters; chosen automatically when omitted.

    Returns:
        Dict with cluster labels, row indices, sizes and centroids.
    """
    try:
        return RowClusteringAnalysis.cluster_rows(
            df, features=features, k=k
        )
    except Exception as e:
        logger.error(f"Row clustering failed: {e}")
        raise ToolNotFoundError(f"Row clustering failed: {e}") from e


def register() -> Dict[str, Any]:
    """Register the row clustering tool in the tool registry.

    Returns:
        Dict describing the tool's function and input type.
    """
    return {
        "row_clustering": {
            "func": run_row_clustering,
            "input": "dataframe"
        }
    }
