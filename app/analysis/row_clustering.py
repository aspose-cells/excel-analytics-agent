"""Cluster rows (observations) across several numeric features."""

from typing import Any, Dict, List

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.metrics import silhouette_score
from sklearn.preprocessing import StandardScaler

from app.exceptions import AnalysisError
from app.logger import logger


DEFAULT_K = 3
MIN_K = 2
MAX_K = 10
AUTO_K_CANDIDATES = (2, 3, 4)
RANDOM_STATE = 42


def _resolve_features(df: pd.DataFrame, features) -> List[Any]:
    """Validate the feature columns used for clustering.

    Args:
        df: Full table.
        features: Requested numeric column names, or None for all numeric.

    Returns:
        List of at least two numeric column labels.

    Raises:
        AnalysisError: If fewer than two usable numeric features exist.
    """
    if features is None:
        candidates = list(df.select_dtypes(include="number").columns)
    else:
        if isinstance(features, str):
            features = [features]
        candidates = []
        for name in features:
            if name not in df.columns:
                logger.warning(
                    f"row_clustering feature '{name}' does not exist; skipping"
                )
                continue
            if not pd.api.types.is_numeric_dtype(df[name]):
                logger.warning(
                    f"row_clustering feature '{name}' is not numeric; skipping"
                )
                continue
            candidates.append(name)

    if len(candidates) < 2:
        raise AnalysisError(
            "Row clustering needs at least 2 numeric feature columns"
        )
    return candidates


def _choose_k(matrix: np.ndarray) -> int:
    """Choose a cluster count using silhouette scores when possible.

    Args:
        matrix: Scaled feature matrix.

    Returns:
        A cluster count between 2 and 10.
    """
    size = matrix.shape[0]
    upper = min(MAX_K, size - 1)
    if upper < MIN_K:
        return MIN_K

    candidates = [k for k in AUTO_K_CANDIDATES if MIN_K <= k <= upper]
    if not candidates:
        return MIN_K

    best_k = candidates[0]
    best_score = -1.0

    for k in candidates:
        if size <= k:
            continue
        try:
            labels = KMeans(
                n_clusters=k, n_init=10, random_state=RANDOM_STATE
            ).fit_predict(matrix)
            if len(set(labels)) < 2:
                continue
            score = float(silhouette_score(matrix, labels))
        except Exception as e:
            logger.warning(f"Could not evaluate k={k}: {e}")
            continue
        if score > best_score:
            best_score = score
            best_k = k

    return best_k


class RowClusteringAnalysis:
    """K-Means clustering of rows over multiple numeric features."""

    @staticmethod
    def cluster_rows(
        df: pd.DataFrame,
        features=None,
        k: int | None = None,
    ) -> Dict[str, Any]:
        """Group rows by similarity across several numeric columns.

        Args:
            df: Full table.
            features: Numeric columns used as clustering features. Defaults
                to every numeric column.
            k: Number of clusters. When omitted, 2-4 clusters are compared
                with the silhouette score and the best one is used.

        Returns:
            Dict with k, features, rows_used, labels, row_indices,
            cluster_sizes, centroids, inertia and silhouette.

        Raises:
            AnalysisError: If there are too few rows or features.
        """
        try:
            feature_columns = _resolve_features(df, features)

            data = df.loc[:, feature_columns].apply(
                pd.to_numeric, errors="coerce"
            )
            mask = data.notna().all(axis=1).to_numpy()
            row_indices = [int(index) for index in np.flatnonzero(mask)]
            data = data.loc[mask]

            if len(data) < 3:
                raise AnalysisError(
                    "Row clustering needs at least 3 complete rows"
                )

            matrix = StandardScaler().fit_transform(data.to_numpy(dtype=float))

            if k is None:
                clusters = _choose_k(matrix)
            else:
                try:
                    clusters = int(k)
                except (TypeError, ValueError):
                    raise AnalysisError(f"Invalid cluster count: {k!r}")
                clusters = max(MIN_K, min(clusters, MAX_K, len(data) - 1))

            model = KMeans(
                n_clusters=clusters,
                n_init=10,
                random_state=RANDOM_STATE,
            )
            labels = model.fit_predict(matrix)

            centroids_frame = data.groupby(labels).mean()
            centroids: Dict[str, Dict[str, float]] = {}
            for cluster_id, row in centroids_frame.iterrows():
                centroids[str(int(cluster_id))] = {
                    str(column): float(row[column])
                    for column in centroids_frame.columns
                }

            sizes = {
                str(int(cluster_id)): int(count)
                for cluster_id, count in pd.Series(labels)
                .value_counts()
                .sort_index()
                .items()
            }

            silhouette = None
            if 1 < len(set(labels)) < len(labels):
                try:
                    silhouette = float(silhouette_score(matrix, labels))
                except Exception as e:
                    logger.warning(f"Could not compute silhouette: {e}")

            logger.info(
                f"Row clustering used {len(data)} rows, "
                f"{len(feature_columns)} feature(s), k={clusters}"
            )

            return {
                "k": int(clusters),
                "features": [str(column) for column in feature_columns],
                "rows_used": int(len(data)),
                "labels": [int(label) for label in labels],
                "row_indices": row_indices,
                "cluster_sizes": sizes,
                "centroids": centroids,
                "inertia": float(model.inertia_),
                "silhouette": silhouette,
            }
        except AnalysisError:
            raise
        except Exception as e:
            logger.error("Row clustering failed: %s", e)
            raise AnalysisError(f"Row clustering failed: {e}") from e
