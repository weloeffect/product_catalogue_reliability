import pandas as pd

from src.normalizer.agent import validate_agent_plan
from src.normalizer.exports import add_approval_record, build_final_report
from src.normalizer.operations import execute_agent_plan


def operation_plan():
    empty = {"mapping": None, "field": None, "direction": None, "fields": [], "source_field": None}
    payload = {
        "interpreted_instruction": "Prepare drinks by size.",
        "operations": [
            {"operation_id": "map", "operation_type": "map_columns", "target_fields": ["name", "price", "category", "size"],
             "parameters": {**empty, "mapping": {"name": "Product", "price": "Price", "currency": None, "category": "Category", "size": None}},
             "explanation": "Map columns", "source_instruction_ref": "prepare"},
            {"operation_id": "extract", "operation_type": "extract_size", "target_fields": ["size"],
             "parameters": {**empty, "source_field": "name"}, "explanation": "Extract sizes", "source_instruction_ref": "size"},
            {"operation_id": "prices", "operation_type": "exclude_invalid_price", "target_fields": ["price"],
             "parameters": empty, "explanation": "Exclude invalid prices", "source_instruction_ref": "price"},
            {"operation_id": "duplicates", "operation_type": "detect_duplicates", "target_fields": ["name", "category", "size"],
             "parameters": {**empty, "fields": ["name", "category", "size"]}, "explanation": "Detect duplicates", "source_instruction_ref": "duplicates"},
            {"operation_id": "sort", "operation_type": "sort_rows", "target_fields": ["size"],
             "parameters": {**empty, "field": "size", "direction": "asc"}, "explanation": "Group sizes", "source_instruction_ref": "group"},
        ],
        "fields_affected": ["name", "price", "category", "size"], "potentially_excluded_rows": "Invalid prices and duplicates",
        "confidence": 0.9, "warnings": [], "unsupported_requests": [], "plan_version": "1.0",
    }
    return validate_agent_plan(payload, ["Product", "Price", "Category"])


def test_executes_size_extraction_exclusion_duplicates_sort_and_audit():
    source = pd.DataFrame({
        "Product": ["Cola 500ml", "Water 250 ml", "Cola 500ml", "Juice 1L"],
        "Price": ["2,50 EUR", "1.00", "2,50 EUR", None],
        "Category": ["Drinks", "Drinks", "Drinks", "Drinks"],
    })
    result = execute_agent_plan(source, operation_plan(), "session-1", "Prepare drinks by size")
    by_source = result.catalogue.set_index("source_row")
    assert by_source.loc[2, "size"] == "500 ml"
    assert by_source.loc[3, "size"] == "250 ml"
    assert bool(by_source.loc[4, "include"]) is False
    assert bool(by_source.loc[5, "include"]) is False
    assert "size_extracted" in result.report["issue_type"].tolist()
    assert "invalid_price_excluded" in result.report["issue_type"].tolist()
    assert "duplicate" in result.report["issue_type"].tolist()
    assert set(result.report["session_id"]) == {"session-1"}
    assert result.report.loc[result.report["issue_type"] == "size_extracted", "original_value"].eq("").all()


def test_user_edit_and_both_approvals_are_audited():
    source = pd.DataFrame({"Product": ["Water 1L"], "Price": ["2"], "Category": ["Drinks"]})
    result = execute_agent_plan(source, operation_plan(), "session-2", "Prepare drinks by size")
    reviewed = result.catalogue.copy()
    reviewed.loc[0, "name"] = "Still Water 1 L"
    context = {"session_id": "session-2", "instruction": "Prepare drinks by size", "plan_version": "1.0"}
    report = add_approval_record(result.report, context, "plan")
    report = build_final_report(result.catalogue, reviewed, report, context)
    report = add_approval_record(report, context, "result")
    assert "user_correction" in report["issue_type"].tolist()
    assert {"plan_approved", "result_approved"}.issubset(set(report["issue_type"]))
    assert set(report.loc[report["operation_type"] == "approval", "change_origin"]) == {"approved"}
