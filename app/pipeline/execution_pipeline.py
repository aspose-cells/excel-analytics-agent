from app.logger import logger
from app.exceptions import PipelineError
from app.registry.tool_registry import TOOL_REGISTRY

from aspose.cells import Workbook
from aspose.cells import BackgroundType
from aspose.pydrawing import Color
from app.excel.formatter import Formatter
from app.excel.renderer import ChartRenderer
from app.excel.comment_writer import CommentWriter
from app.excel.dates import find_date_columns, parse_datetime_column

from app.llm.explanation_generator import NarrativeGenerator
from typing import Any, Dict, List

from pathlib import Path

import math

import pandas as pd


def _cell_value(value):
    """Normalize a profile value for writing to an Excel cell.

    Args:
        value: Any profile value.

    Returns:
        Rounded float, or an empty string for NaN/inf.
    """
    if isinstance(value, float):
        if math.isnan(value) or math.isinf(value):
            return ""
        return round(value, 4)
    return value


def _write_data_quality_sheet(wb, profile: dict) -> None:
    """Write a data quality report to a dedicated worksheet.

    Args:
        wb: The target workbook.
        profile: Result of ``DataQualityAnalysis.profile``.
    """
    existing = wb.worksheets.get("Data Quality")
    if existing:
        wb.worksheets.remove(existing)

    ws = wb.worksheets.add("Data Quality")

    ws.cells.get(0, 0).put_value("Data Quality Report")

    table = profile.get("table", {})
    row = 2
    summary = [
        ("rows", table.get("rows", 0)),
        ("columns", table.get("columns", 0)),
        ("duplicate_rows", table.get("duplicate_rows", 0)),
        ("duplicate_pct", table.get("duplicate_pct", 0.0)),
        ("empty_rows", table.get("empty_rows", 0)),
        ("empty_columns", table.get("empty_columns", 0)),
        ("quality_score", profile.get("quality_score", 0)),
    ]
    for key, value in summary:
        ws.cells.get(row, 0).put_value(key)
        ws.cells.get(row, 1).put_value(_cell_value(value))
        row += 1

    row += 1
    headers = [
        "column", "dtype", "missing", "missing_pct", "unique",
        "constant", "mixed_types", "min", "max", "median", "outliers",
    ]
    for col, header in enumerate(headers):
        ws.cells.get(row, col).put_value(header)

    row += 1
    for name, info in profile.get("columns", {}).items():
        values = [
            name,
            info.get("dtype", ""),
            info.get("missing", 0),
            info.get("missing_pct", 0.0),
            info.get("unique", 0),
            info.get("constant", False),
            info.get("mixed_types", False),
            info.get("min", ""),
            info.get("max", ""),
            info.get("median", ""),
            info.get("outliers", ""),
        ]
        for col, value in enumerate(values):
            ws.cells.get(row, col).put_value(_cell_value(value))
        row += 1

    row += 1
    for col, header in enumerate(["level", "column", "message"]):
        ws.cells.get(row, col).put_value(header)

    row += 1
    for issue in profile.get("issues", []):
        ws.cells.get(row, 0).put_value(issue.get("level", ""))
        ws.cells.get(row, 1).put_value(issue.get("column") or "")
        ws.cells.get(row, 2).put_value(issue.get("message", ""))
        row += 1

    logger.info("Data Quality sheet written")


def _write_row_cluster_labels(ws, result: dict) -> None:
    """Write row cluster labels next to the source data.

    Args:
        ws: Target worksheet.
        result: Output of ``RowClusteringAnalysis.cluster_rows``.
    """
    row_indices = result.get("row_indices") or []
    labels = result.get("labels") or []

    if not row_indices or len(row_indices) != len(labels):
        return

    header_row = ws.cells.min_data_row
    target_column = None
    for column in range(
        ws.cells.min_data_column, ws.cells.max_data_column + 1
    ):
        value = ws.cells.get(header_row, column).value
        if value and str(value) == "Row_Cluster":
            target_column = column
            break

    if target_column is None:
        target_column = ws.cells.max_data_column + 1
        ws.cells.get(header_row, target_column).put_value("Row_Cluster")

    for row_index, label in zip(row_indices, labels):
        ws.cells.get(
            header_row + 1 + int(row_index), target_column
        ).put_value(int(label))

    logger.info(f"Row cluster labels written for {len(labels)} row(s)")


def _write_groupby_sheet(wb, result: dict) -> None:
    """Write a grouped aggregation report to a dedicated worksheet.

    Args:
        wb: The target workbook.
        result: Output of ``GroupByAnalysis.aggregate``.
    """
    existing = wb.worksheets.get("Group By")
    if existing:
        wb.worksheets.remove(existing)

    ws = wb.worksheets.add("Group By")
    ws.cells.get(0, 0).put_value("Group By Report")

    metrics = [str(metric) for metric in result.get("metrics", [])]
    summary = [
        ("group_by", ", ".join(result.get("group_by", []))),
        ("metrics", ", ".join(metrics)),
        ("aggregation", result.get("agg", "")),
        ("rows_used", result.get("rows_used", 0)),
        ("groups", len(result.get("groups", []))),
        ("truncated", result.get("truncated", False)),
    ]
    row = 2
    for key, value in summary:
        ws.cells.get(row, 0).put_value(key)
        ws.cells.get(row, 1).put_value(_cell_value(value))
        row += 1

    row += 1
    headers = ["group", "count"] + metrics
    for column, header in enumerate(headers):
        ws.cells.get(row, column).put_value(header)

    row += 1
    for record in result.get("groups", []):
        ws.cells.get(row, 0).put_value(str(record.get("group", "")))
        ws.cells.get(row, 1).put_value(int(record.get("count", 0)))
        for offset, metric in enumerate(metrics, start=2):
            value = record.get(metric)
            ws.cells.get(row, offset).put_value(
                "" if value is None else _cell_value(value)
            )
        row += 1

    logger.info("Group By sheet written")


def _write_row_cluster_sheet(wb, result: dict) -> None:
    """Write a row clustering report to a dedicated worksheet.

    Args:
        wb: The target workbook.
        result: Output of ``RowClusteringAnalysis.cluster_rows``.
    """
    existing = wb.worksheets.get("Row Clusters")
    if existing:
        wb.worksheets.remove(existing)

    ws = wb.worksheets.add("Row Clusters")
    ws.cells.get(0, 0).put_value("Row Clustering Report")

    silhouette = result.get("silhouette")
    features = [str(feature) for feature in result.get("features", [])]
    summary = [
        ("clusters", result.get("k", 0)),
        ("features", ", ".join(features)),
        ("rows_used", result.get("rows_used", 0)),
        ("inertia", result.get("inertia", 0.0)),
        ("silhouette", "" if silhouette is None else silhouette),
    ]
    row = 2
    for key, value in summary:
        ws.cells.get(row, 0).put_value(key)
        ws.cells.get(row, 1).put_value(_cell_value(value))
        row += 1

    row += 1
    for column, header in enumerate(["cluster", "rows"]):
        ws.cells.get(row, column).put_value(header)

    row += 1
    for cluster, size in (result.get("cluster_sizes") or {}).items():
        ws.cells.get(row, 0).put_value(str(cluster))
        ws.cells.get(row, 1).put_value(int(size))
        row += 1

    row += 1
    for column, header in enumerate(["cluster"] + features):
        ws.cells.get(row, column).put_value(header)

    row += 1
    for cluster, values in (result.get("centroids") or {}).items():
        ws.cells.get(row, 0).put_value(str(cluster))
        for offset, feature in enumerate(features, start=1):
            ws.cells.get(row, offset).put_value(
                _cell_value(values.get(feature, ""))
            )
        row += 1

    logger.info("Row Clusters sheet written")


def _worksheet_to_dataframe(ws) -> pd.DataFrame:
    """Convert an Aspose worksheet to a pandas DataFrame.

    Args:
        ws: An aspose.cells Worksheet object.

    Returns:
        DataFrame with the first row used as column headers.
    """
    cells_obj = ws.cells
    first_row = cells_obj.min_data_row
    first_col = cells_obj.min_data_column
    last_row = cells_obj.max_data_row
    last_col = cells_obj.max_data_column

    data = []
    for r in range(first_row, last_row + 1):
        row = []
        for c in range(first_col, last_col + 1):
            row.append(cells_obj.get(r, c).value)
        data.append(row)

    return pd.DataFrame(data[1:], columns=data[0])


def _selected_columns(
    plan: Dict[str, Any], tool_name: str, numeric_columns: List[str]
) -> List[str]:
    """Return the numeric columns a tool must run on.

    The plan may restrict a tool to specific columns via a ``columns``
    mapping, e.g. ``{"outlier": ["Sales"]}``. Missing, invalid or
    non-numeric selections fall back to every numeric column so that
    existing plans keep working.

    Args:
        plan: The execution plan.
        tool_name: Name of the tool about to run.
        numeric_columns: All numeric column names in the sheet.

    Returns:
        List of column names to analyze.
    """
    if not isinstance(plan, dict):
        return numeric_columns

    spec = plan.get("columns")
    if not isinstance(spec, dict):
        return numeric_columns

    requested = spec.get(tool_name)
    if requested is None:
        return numeric_columns

    if isinstance(requested, str):
        requested = [requested]

    if not isinstance(requested, (list, tuple)):
        logger.warning(
            f"Ignoring invalid column selection for '{tool_name}': "
            f"{requested!r}"
        )
        return numeric_columns

    selected: List[str] = []
    lookup: Dict[str, Any] = {}
    for column in numeric_columns:
        lookup.setdefault(str(column), column)

    for name in requested:
        name = str(name)
        if name in lookup:
            column = lookup[name]
            if column not in selected:
                selected.append(column)
        else:
            logger.warning(
                f"Column '{name}' requested for tool '{tool_name}' is not a "
                f"numeric column; skipping it"
            )

    if not selected:
        logger.warning(
            f"No valid column for tool '{tool_name}'; falling back to all "
            f"numeric columns"
        )
        return numeric_columns

    logger.info(f"Tool '{tool_name}' restricted to columns: {selected}")
    return selected


def _tool_options(plan: Dict[str, Any], tool_name: str) -> Dict[str, Any]:
    """Return per-tool options stored at the top level of the plan.

    Plans may carry tool-specific settings, for example
    ``{"groupby": {"by": "Region", "agg": "sum"}}`` or
    ``{"row_clustering": {"k": 3}}``.

    Args:
        plan: The execution plan.
        tool_name: Name of the tool.

    Returns:
        The options dict, or an empty dict when none are present.
    """
    if not isinstance(plan, dict):
        return {}
    options = plan.get(tool_name)
    return options if isinstance(options, dict) else {}


def _selected_xy(
    plan: Dict[str, Any],
    tool_name: str,
    numeric_columns: List[str],
    date_columns: List[str] | None = None,
) -> tuple[Any, Any, bool] | None:
    """Return a validated (x, y) column pair for a regression tool.

    The plan may pair two columns via ``xy``, e.g.
    ``{"regression": {"x": "Date", "y": "Sales"}}``. ``y`` must be
    numeric; ``x`` may be numeric or a date-like column. Invalid
    selections return None so the caller can fall back to fitting every
    numeric column against its row index.

    Args:
        plan: The execution plan.
        tool_name: Name of the tool about to run.
        numeric_columns: All numeric column names in the sheet.
        date_columns: Column names that look like dates.

    Returns:
        Tuple of (x_column, y_column, x_is_date), or None when no valid
        pair exists.
    """
    if not isinstance(plan, dict):
        return None

    spec = plan.get("xy")
    if not isinstance(spec, dict):
        return None

    entry = spec.get(tool_name)
    if not isinstance(entry, dict):
        return None

    x_raw = entry.get("x")
    y_raw = entry.get("y")
    if x_raw is None or y_raw is None:
        logger.warning(
            f"Ignoring incomplete xy selection for '{tool_name}': {entry!r}"
        )
        return None

    numeric_lookup: Dict[str, Any] = {}
    for column in numeric_columns:
        numeric_lookup.setdefault(str(column), column)

    date_lookup: Dict[str, Any] = {}
    for column in date_columns or []:
        date_lookup.setdefault(str(column), column)

    y_column = numeric_lookup.get(str(y_raw))
    if y_column is None:
        logger.warning(
            f"Ignoring xy selection for '{tool_name}': y={y_raw!r} must be "
            f"a numeric column"
        )
        return None

    x_column = numeric_lookup.get(str(x_raw))
    x_is_date = False
    if x_column is None:
        x_column = date_lookup.get(str(x_raw))
        x_is_date = x_column is not None

    if x_column is None:
        logger.warning(
            f"Ignoring xy selection for '{tool_name}': x={x_raw!r} must be "
            f"a numeric or date-like column"
        )
        return None

    if not x_is_date and str(x_column) == str(y_column):
        logger.warning(
            f"Ignoring xy selection for '{tool_name}': x and y are the "
            f"same column ('{x_column}')"
        )
        return None

    logger.info(f"Tool '{tool_name}' paired {y_column} against {x_column}")
    return x_column, y_column, x_is_date


def _default_output_path(file_path: str) -> str:
    """Return a non-destructive default output path for an input file.

    Args:
        file_path: Path to the input workbook.

    Returns:
        Path next to the input, suffixed with ``_analyzed``.
    """
    path = Path(file_path)
    return str(path.with_name(f"{path.stem}_analyzed{path.suffix}"))


class ExecutionPipeline:
    """Pipeline that executes analysis tools against an Excel file."""

    def execute(self, file_path: str, plan: Dict[str, Any],
                output_path: str | None = None) -> Dict[str, Any]:
        """Execute the analysis plan against the given Excel file.

        Args:
            file_path: Path to the input Excel file (read-only).
            plan: Dict containing 'tools' list and optional configuration.
            output_path: Path for the output Excel file. Source data is
                copied here with all results. If None, writes to
                ``<input_stem>_analyzed.xlsx`` next to the input instead
                of overwriting it.

        Returns:
            Dict with row_count, column_count, numeric_columns,
            analysis_results, and summary.

        Raises:
            PipelineError: If the workbook cannot be read, the output
                path equals the input path, or saving fails.
        """
        # =====================================
        # 1. Load workbook & dataframe
        # =====================================

        try:
            wb = Workbook(file_path)
        except Exception as e:
            logger.error(f"Failed to load workbook: {e}")
            raise PipelineError(f"Failed to load workbook: {e}") from e

        ws = wb.worksheets[0]
        df = _worksheet_to_dataframe(ws)

        numeric_df = df.select_dtypes(include=['number'])

        exclude_patterns = ("_Cluster", "_cluster", "_Label", "_label")
        numeric_df = numeric_df.loc[
            :, ~numeric_df.columns.str.endswith(exclude_patterns)
        ]

        numeric_columns: List[str] = numeric_df.columns.tolist()

        date_columns = find_date_columns(df)
        if date_columns:
            logger.info(f"Date-like columns: {date_columns}")

        results: Dict[str, Any] = {}

        # =====================================
        # 3. Execute tools
        # =====================================

        tools = plan.get("tools", [])

        if not isinstance(tools, list):
            tools = [tools]

        # Some tools need more than the generic 3 data points.
        min_points_by_tool = {
            "kde": 10,
            "seasonality": 8,
        }

        for tool_name in tools:

            logger.info(f"Running tool: {tool_name}")

            tool_entry = TOOL_REGISTRY.get(tool_name)

            if not tool_entry:

                logger.error(f"Tool not found: {tool_name}")

                continue

            tool_func = tool_entry["func"]

            tool_input_type = tool_entry["input"]

            try:

                # =====================================
                # SERIES TOOLS
                # =====================================

                if tool_input_type == "series":

                    tool_results: Dict[str, Any] = {}

                    # =====================================
                    # CLUSTERING: build existing column map
                    # =====================================

                    cluster_col_map: Dict[str, int] = {}
                    if tool_name == "clustering":
                        header_row = ws.cells.min_data_row
                        for c in range(ws.cells.min_data_column, ws.cells.max_data_column + 1):
                            cell_val = ws.cells.get(header_row, c).value
                            if cell_val and str(cell_val).lower().endswith(("_cluster", "_label")):
                                cluster_col_map[str(cell_val)] = c

                    # =====================================
                    # HYPOTHESIS: collect all columns for cross-column comparison
                    # =====================================

                    if tool_name == "hypothesis":
                        all_groups: List[List[float]] = []
                        for col in _selected_columns(
                            plan, tool_name, numeric_columns
                        ):
                            values = (
                                numeric_df[col]
                                .dropna()
                                .astype(float)
                                .tolist()
                            )
                            if len(values) >= 3:
                                all_groups.append(values)
                        if len(all_groups) >= 2:
                            results[tool_name] = tool_func(all_groups)
                        continue

                    if tool_name in ("regression", "poly_regression"):
                        pair = _selected_xy(
                            plan, tool_name, numeric_columns, date_columns
                        )
                        if pair is not None:
                            x_col, y_col, x_is_date = pair
                            if x_is_date:
                                parsed_x = parse_datetime_column(
                                    df.loc[:, x_col]
                                )
                                paired = pd.DataFrame({
                                    "x": parsed_x,
                                    "y": numeric_df[y_col],
                                }).dropna()
                                if len(paired) >= 3:
                                    offsets = (
                                        paired["x"] - paired["x"].min()
                                    )
                                    x_values = (
                                        offsets.dt.days.astype(float).tolist()
                                    )
                                    y_values = (
                                        paired["y"].astype(float).tolist()
                                    )
                                else:
                                    x_values = []
                                    y_values = []
                            else:
                                paired = numeric_df[[x_col, y_col]].dropna()
                                x_values = (
                                    paired[x_col].astype(float).tolist()
                                )
                                y_values = (
                                    paired[y_col].astype(float).tolist()
                                )

                            if len(x_values) >= 3 and len(y_values) >= 3:
                                result = tool_func(
                                    y_values, x_values=x_values
                                )
                                result["x_column"] = x_col
                                result["x_is_date"] = bool(x_is_date)
                                tool_results[y_col] = result
                                results[tool_name] = tool_results
                                continue
                            logger.warning(
                                f"Not enough rows for '{tool_name}' with "
                                f"x='{x_col}', y='{y_col}'; falling back "
                                f"to per-column fits"
                            )

                    for col in _selected_columns(
                        plan, tool_name, numeric_columns
                    ):

                        values = (
                            numeric_df[col]
                            .dropna()
                            .astype(float)
                            .tolist()
                        )

                        min_points = min_points_by_tool.get(tool_name, 3)
                        if len(values) < min_points:
                            continue

                        result = tool_func(values)

                        tool_results[col] = result

                        # =====================================
                        # CLUSTERING SPECIAL HANDLING
                        # =====================================

                        if tool_name == "clustering":

                            clusters = result["clusters"]
                            header_row = ws.cells.min_data_row
                            col_name = f"{col}_Cluster"

                            if col_name in cluster_col_map:
                                target_col = cluster_col_map[col_name]
                            else:
                                target_col = ws.cells.max_data_column + 1
                                ws.cells.get(header_row, target_col).put_value(col_name)

                            for idx, cluster_id in enumerate(clusters):

                                excel_row = header_row + idx + 1

                                cell = ws.cells.get(
                                    excel_row,
                                    target_col
                                )

                                cell.put_value(cluster_id)

                                style = wb.create_style()

                                if cluster_id == 0:

                                    style.foreground_color = Color.light_blue

                                elif cluster_id == 1:

                                    style.foreground_color = Color.light_green

                                else:

                                    style.foreground_color = Color.red

                                style.pattern = BackgroundType.SOLID

                                cell.set_style(style)

                    results[tool_name] = tool_results

                # =====================================
                # DATAFRAME TOOLS
                # =====================================

                elif tool_input_type == "dataframe":

                    # Data profiling needs the full table (including
                    # text columns), not just the numeric projection.
                    if tool_name == "data_profile":
                        results[tool_name] = tool_func(df)
                    elif tool_name == "groupby":
                        options = _tool_options(plan, tool_name)
                        results[tool_name] = tool_func(
                            df,
                            by=options.get("by"),
                            metrics=options.get("metrics"),
                            agg=options.get("agg", "mean"),
                        )
                    elif tool_name == "row_clustering":
                        options = _tool_options(plan, tool_name)
                        features = _selected_columns(
                            plan, tool_name, numeric_columns
                        )
                        result = tool_func(
                            df,
                            features=features,
                            k=options.get("k"),
                        )
                        results[tool_name] = result
                        _write_row_cluster_labels(ws, result)
                    else:
                        # Correlation and PCA can be restricted to the
                        # columns named in the plan.
                        selected = _selected_columns(
                            plan, tool_name, numeric_columns
                        )
                        results[tool_name] = tool_func(
                            numeric_df[selected]
                        )

                # =====================================
                # UNKNOWN
                # =====================================

                else:

                    logger.error(
                        f"Unsupported tool type: "
                        f"{tool_input_type}"
                    )

            except Exception as e:

                logger.error(f"Tool execution failed for {tool_name}: {e}")
                results[tool_name] = {
                    "error": str(e)
                }

        first_row = ws.cells.min_data_row
        first_col = ws.cells.min_data_column
        row_count = ws.cells.max_data_row - first_row + 1

        # =====================================
        # 4. Generate Summary
        # =====================================

        try:
            summary = NarrativeGenerator.generate(results)
        except Exception as e:
            logger.error(f"Failed to generate summary: {e}")
            summary = ""

        # =====================================
        # 5. Highlight anomalies
        # =====================================

        try:
            Formatter.apply_highlights(
                ws,
                results,
                first_row,
                first_col
            )
        except Exception as e:
            logger.error(f"Failed to apply highlights: {e}")

        # =====================================
        # 6. Generate charts
        # =====================================

        try:
            ChartRenderer.add_line_chart(
                ws, first_row, first_col, row_count
            )
        except Exception as e:
            logger.error(f"Failed to add charts: {e}")

        # =====================================
        # 6b. Render polynomial fit curves (matplotlib)
        # =====================================

        poly_results = results.get("poly_regression")
        if isinstance(poly_results, dict) and poly_results:
            try:
                ChartRenderer.add_poly_fit_chart(
                    ws, poly_results, df
                )
            except Exception as e:
                logger.error(f"Failed to add poly fit chart: {e}")

        # =====================================
        # 6c. Render KDE density charts (matplotlib)
        # =====================================

        kde_results = results.get("kde")
        if isinstance(kde_results, dict) and kde_results:
            try:
                ChartRenderer.add_kde_chart(
                    ws, kde_results, numeric_df
                )
            except Exception as e:
                logger.error(f"Failed to add KDE chart: {e}")

        # =====================================
        # 7. Add comments
        # =====================================

        try:
            CommentWriter.add_comments(
                ws,
                results
            )
        except Exception as e:
            logger.error(f"Failed to add comments: {e}")

        # =====================================
        # 8. Write meta-data to a separate sheet
        # =====================================

        try:
            existing = wb.worksheets.get("Analysis Summary")
            if existing:
                wb.worksheets.remove(existing)
            meta_sheet = wb.worksheets.add("Analysis Summary")
            meta = [
                ("row_count", str(len(df))),
                ("column_count", str(len(df.columns))),
                ("numeric_columns", str(numeric_columns)),
                ("analysis_results", str(results)),
                ("summary", str(summary)),
            ]
            for i, (k, v) in enumerate(meta):
                meta_sheet.cells.get(i, 0).put_value(k)
                meta_sheet.cells.get(i, 1).put_value(v)
        except Exception as e:
            logger.error(f"Failed to write meta-data sheet: {e}")

        # =====================================
        # 8b. Write data quality report sheet
        # =====================================

        profile_results = results.get("data_profile")
        if isinstance(profile_results, dict) and "table" in profile_results:
            try:
                _write_data_quality_sheet(wb, profile_results)
            except Exception as e:
                logger.error(f"Failed to write data quality sheet: {e}")

        groupby_results = results.get("groupby")
        if isinstance(groupby_results, dict) and "groups" in groupby_results:
            try:
                _write_groupby_sheet(wb, groupby_results)
            except Exception as e:
                logger.error(f"Failed to write group-by sheet: {e}")

        row_cluster_results = results.get("row_clustering")
        if (
            isinstance(row_cluster_results, dict)
            and "labels" in row_cluster_results
        ):
            try:
                _write_row_cluster_sheet(wb, row_cluster_results)
            except Exception as e:
                logger.error(f"Failed to write row cluster sheet: {e}")

        # =====================================
        # 9. Save workbook to output path
        # =====================================

        save_path = output_path or _default_output_path(file_path)

        if Path(save_path).resolve() == Path(file_path).resolve():
            raise PipelineError(
                "Refusing to overwrite the input workbook; "
                "choose a different output_path"
            )

        try:
            wb.save(save_path)
        except Exception as e:
            logger.error(f"Failed to save workbook: {e}")
            raise PipelineError(f"Failed to save workbook: {e}") from e

        # =====================================
        # 9. Final result
        # =====================================

        final_result: Dict[str, Any] = {

            "row_count": len(df),

            "column_count": len(df.columns),

            "numeric_columns": numeric_columns,

            "analysis_results": results,

            "summary": summary
        }

        return final_result
