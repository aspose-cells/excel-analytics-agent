import aspose.cells as cells
import pandas as pd
import pytest

from app.analysis.groupby_analysis import GroupByAnalysis
from app.exceptions import AnalysisError
from app.pipeline.execution_pipeline import ExecutionPipeline


def _frame():
    return pd.DataFrame({
        "Region": ["north", "south", "north", "west", "south"],
        "Product": ["A", "A", "B", "B", "A"],
        "Sales": [10.0, 20.0, 30.0, 40.0, 50.0],
        "Qty": [1, 2, 3, 4, 5],
    })


def test_groupby_mean_by_region():
    result = GroupByAnalysis.aggregate(_frame(), by="Region")

    assert result["group_by"] == ["Region"]
    assert result["agg"] == "mean"
    assert result["metrics"] == ["Sales", "Qty"]
    assert result["rows_used"] == 5

    north = next(
        group for group in result["groups"] if group["group"] == "north"
    )
    assert north["Sales"] == pytest.approx(20.0)
    assert north["count"] == 2


def test_groupby_sum_with_selected_metric():
    result = GroupByAnalysis.aggregate(
        _frame(), by="Region", metrics=["Sales"], agg="sum"
    )

    assert result["metrics"] == ["Sales"]
    west = next(
        group for group in result["groups"] if group["group"] == "west"
    )
    assert west["Sales"] == pytest.approx(40.0)


def test_groupby_multiple_keys_produce_composite_groups():
    result = GroupByAnalysis.aggregate(
        _frame(),
        by=["Region", "Product"],
        metrics=["Sales"],
        agg="sum",
    )

    labels = {group["group"] for group in result["groups"]}
    assert "north / A" in labels


def test_groupby_auto_detects_category_column():
    result = GroupByAnalysis.aggregate(_frame(), metrics=["Sales"])

    assert result["group_by"] == ["Region"]


def test_groupby_sorts_by_first_metric():
    result = GroupByAnalysis.aggregate(
        _frame(), by="Region", metrics=["Sales"], agg="sum"
    )

    sales = [group["Sales"] for group in result["groups"]]
    assert sales == sorted(sales, reverse=True)


def test_groupby_rejects_unknown_column():
    with pytest.raises(AnalysisError):
        GroupByAnalysis.aggregate(_frame(), by="Missing")


def test_groupby_rejects_invalid_aggregation():
    with pytest.raises(AnalysisError):
        GroupByAnalysis.aggregate(_frame(), by="Region", agg="median_of")


def _build_workbook(tmp_path):
    frame = _frame()
    wb = cells.Workbook()
    ws = wb.worksheets[0]

    for column, header in enumerate(frame.columns):
        ws.cells.get(0, column).put_value(header)

    for row, values in enumerate(frame.itertuples(index=False), start=1):
        for column, value in enumerate(values):
            ws.cells.get(row, column).put_value(value)

    path = tmp_path / "groupby_input.xlsx"
    wb.save(str(path))
    return str(path)


def test_pipeline_runs_groupby_from_plan(tmp_path):
    input_path = _build_workbook(tmp_path)
    output_path = tmp_path / "groupby_output.xlsx"

    result = ExecutionPipeline().execute(
        input_path,
        {
            "tools": ["groupby"],
            "groupby": {
                "by": "Region",
                "metrics": ["Sales"],
                "agg": "sum",
            },
        },
        output_path=str(output_path),
    )

    groupby = result["analysis_results"]["groupby"]

    assert groupby["group_by"] == ["Region"]
    assert groupby["agg"] == "sum"
    assert groupby["groups"]

    workbook = cells.Workbook(str(output_path))
    sheet_names = [sheet.name for sheet in workbook.worksheets]

    assert "Group By" in sheet_names

    summary_sheet = workbook.worksheets.get("Analysis Summary")
    narrative = str(summary_sheet.cells.get(4, 1).value)

    assert "Grouped by Region" in narrative
