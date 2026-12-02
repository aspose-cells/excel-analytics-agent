import aspose.cells as cells
import pandas as pd
import pytest

from app.analysis.row_clustering import RowClusteringAnalysis
from app.exceptions import AnalysisError
from app.pipeline.execution_pipeline import ExecutionPipeline


def _frame():
    return pd.DataFrame({
        "A": [0, 1, 0, 1, 10, 11, 10, 11, 20, 21, 20, 21],
        "B": [0, 1, 1, 0, 10, 11, 11, 10, 20, 21, 21, 20],
        "Label": list("abcdefghijkl"),
    })


def test_row_clustering_groups_rows():
    result = RowClusteringAnalysis.cluster_rows(
        _frame(), features=["A", "B"], k=3
    )

    assert result["k"] == 3
    assert result["rows_used"] == 12
    assert len(result["labels"]) == 12
    assert len(set(result["labels"])) == 3
    assert sum(result["cluster_sizes"].values()) == 12
    assert set(result["centroids"]) == {"0", "1", "2"}


def test_row_clustering_auto_selects_k():
    result = RowClusteringAnalysis.cluster_rows(
        _frame(), features=["A", "B"]
    )

    assert 2 <= result["k"] <= 4


def test_row_clustering_drops_incomplete_rows():
    frame = _frame()
    frame.loc[0, "A"] = None

    result = RowClusteringAnalysis.cluster_rows(
        frame, features=["A", "B"], k=2
    )

    assert result["rows_used"] == 11
    assert 0 not in result["row_indices"]


def test_row_clustering_requires_two_features():
    with pytest.raises(AnalysisError):
        RowClusteringAnalysis.cluster_rows(_frame(), features=["A"], k=2)


def _build_workbook(tmp_path, frame):
    wb = cells.Workbook()
    ws = wb.worksheets[0]

    for column, header in enumerate(frame.columns):
        ws.cells.get(0, column).put_value(header)

    for row, values in enumerate(frame.itertuples(index=False), start=1):
        for column, value in enumerate(values):
            ws.cells.get(row, column).put_value(value)

    path = tmp_path / "rows_input.xlsx"
    wb.save(str(path))
    return str(path)


def test_pipeline_writes_row_cluster_column(tmp_path):
    input_path = _build_workbook(tmp_path, _frame())
    output_path = tmp_path / "rows_output.xlsx"

    result = ExecutionPipeline().execute(
        input_path,
        {
            "tools": ["row_clustering"],
            "columns": {"row_clustering": ["A", "B"]},
            "row_clustering": {"k": 3},
        },
        output_path=str(output_path),
    )

    clustering = result["analysis_results"]["row_clustering"]

    assert clustering["k"] == 3
    assert clustering["features"] == ["A", "B"]

    workbook = cells.Workbook(str(output_path))
    ws = workbook.worksheets[0]
    header_row = ws.cells.min_data_row
    first_column = ws.cells.min_data_column
    last_column = ws.cells.max_data_column

    headers = [
        ws.cells.get(header_row, column).value
        for column in range(first_column, last_column + 1)
    ]
    assert "Row_Cluster" in headers

    cluster_column = first_column + headers.index("Row_Cluster")
    labels = [
        ws.cells.get(header_row + offset, cluster_column).value
        for offset in range(1, 13)
    ]
    assert all(label is not None for label in labels)

    sheet_names = [sheet.name for sheet in workbook.worksheets]
    assert "Row Clusters" in sheet_names
