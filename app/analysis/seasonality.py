from statsmodels.tsa.seasonal import seasonal_decompose
import pandas as pd
from app.logger import logger
from app.exceptions import AnalysisError
from app.excel.dates import infer_period


class SeasonalityAnalysis:
    """Decompose time series into trend, seasonal, and residual components."""

    @staticmethod
    def analyze(values: list[float], period: int | None = None) -> dict:
        """Decompose the time series using additive seasonal decomposition.

        Args:
            values: List of numeric time series values.
            period: Seasonal period in observations. When omitted, it is
                inferred from autocorrelation and falls back to 4.

        Returns:
            Dict with keys: trend, seasonal, residual (each a list) and
            period (int, the period actually used).

        Raises:
            AnalysisError: If seasonal decomposition fails or there are
                fewer than two full periods of data.
        """
        try:
            series = pd.Series(values)

            if period is None:
                period = infer_period(values)

            if period is None:
                period = 4

            period = int(period)
            if period < 2:
                raise AnalysisError("Seasonal period must be at least 2")

            max_allowed = max(2, len(series) // 2)
            if period > max_allowed:
                logger.warning(
                    f"Inferred period {period} is too long for "
                    f"{len(series)} points; using {max_allowed}"
                )
                period = min(4, max_allowed)

            if len(series) < 2 * period:
                raise AnalysisError(
                    f"Seasonality needs at least {2 * period} points for "
                    f"period {period}"
                )

            result = seasonal_decompose(series, period=period, model='additive')

            return {
                "trend": result.trend.tolist(),
                "seasonal": result.seasonal.tolist(),
                "residual": result.resid.tolist(),
                "period": period,
            }
        except AnalysisError:
            raise
        except Exception as e:
            logger.error("Seasonality analysis failed: %s", e)
            raise AnalysisError(f"Seasonality analysis failed: {e}") from e