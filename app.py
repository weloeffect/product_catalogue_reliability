"""Streamlit interface for the human-approved AI catalogue agent."""

from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import uuid

import pandas as pd
import streamlit as st

from src.normalizer import (
    AgentPlanningError,
    CatalogueImportError,
    OperationExecutionError,
    add_approval_record,
    build_final_report,
    catalogue_to_csv,
    catalogue_to_json,
    execute_agent_plan,
    load_catalogue,
    plan_catalogue_operations,
    plan_to_dict,
    report_to_csv,
    revalidate_catalogue,
)
from src.normalizer.models import AgentPlan, OperationType
from src.normalizer.prices import VALID_CURRENCIES

st.set_page_config(page_title="AI Catalogue Preparation Agent", page_icon="🧹", layout="wide")
st.title("AI Catalogue Preparation Agent")

WORKFLOW_KEYS = (
    "agent_plan", "plan_signature", "approved_plan", "approved_signature",
    "normalization_result", "review_approval_signature", "session_id",
)


def reset_workflow() -> None:
    for key in WORKFLOW_KEYS:
        st.session_state.pop(key, None)


def source_signature(filename: str, data: bytes, instruction: str, default_currency: str) -> str:
    digest = hashlib.sha256(data).hexdigest()
    return hashlib.sha256(f"{filename}:{digest}:{instruction.strip()}:{default_currency}".encode()).hexdigest()


def review_signature(frame: pd.DataFrame) -> str:
    normalized = frame.fillna("").astype(str)
    return hashlib.sha256(pd.util.hash_pandas_object(normalized, index=True).values.tobytes()).hexdigest()


def editable_mapping(plan: AgentPlan, columns: list[str]) -> AgentPlan:
    mapping_operation = plan.operations[0]
    current = mapping_operation.parameters["mapping"]
    options = ["— Not mapped —", *columns]
    st.markdown("**Confirm the proposed column mapping**")
    controls = st.columns(5)
    updated: dict[str, str | None] = {}
    for position, field in enumerate(("name", "price", "currency", "category", "size")):
        selected = current.get(field)
        index = options.index(selected) if selected in options else 0
        value = controls[position].selectbox(field.title(), options, index=index, key=f"agent_mapping_{field}")
        updated[field] = None if value == options[0] else value
    new_parameters = {**mapping_operation.parameters, "mapping": updated}
    new_operation = replace(mapping_operation, parameters=new_parameters)
    return replace(plan, operations=(new_operation, *plan.operations[1:]))


uploaded = st.file_uploader("Upload a catalogue", type=["csv", "xlsx", "xls"], on_change=reset_workflow)
if uploaded is None:
    st.info("Upload a CSV or Excel file to begin. A sample file is available in `sample_data/`.")
    st.stop()

data = uploaded.getvalue()
try:
    source = load_catalogue(data, uploaded.name)
except CatalogueImportError as error:
    st.error(str(error))
    st.stop()

if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())

metrics = st.columns(3)
metrics[0].metric("Source rows", len(source))
metrics[1].metric("Source columns", len(source.columns))
metrics[2].metric("File type", uploaded.name.rsplit(".", 1)[-1].upper())
with st.expander("Source preview", expanded=True):
    st.dataframe(source.head(25), use_container_width=True, hide_index=True)

st.subheader("1. Ask the agent to prepare a plan")
instruction = st.text_area(
    "Instruction",
    placeholder="Example: Group drinks by size, remove products without prices, and flag duplicates.",
)
# Keep the MVP default internal and out of the review UI.
default_currency = "EUR"
current_signature = source_signature(uploaded.name, data, instruction, default_currency)

if st.button("Generate agent plan", type="primary", disabled=not instruction.strip()):
    try:
        for field in ("name", "price", "currency", "category", "size"):
            st.session_state.pop(f"agent_mapping_{field}", None)
        samples = source.head(10).where(pd.notna(source.head(10)), "").to_dict(orient="records")
        with st.spinner("The agent is analysing the catalogue and instruction..."):
            st.session_state.agent_plan = plan_catalogue_operations(instruction, list(source.columns), samples)
        st.session_state.plan_signature = current_signature
        for key in ("approved_plan", "approved_signature", "normalization_result", "review_approval_signature"):
            st.session_state.pop(key, None)
    except AgentPlanningError as error:
        st.error(str(error))

plan = st.session_state.get("agent_plan")
if plan is None:
    st.stop()
if st.session_state.get("plan_signature") != current_signature:
    st.warning("The file or instruction changed. Generate a new plan before continuing.")
    st.stop()

st.subheader("2. Review and approve the proposed plan")
st.write(plan.interpreted_instruction)
summary = st.columns(3)
summary[0].metric("Confidence", f"{plan.confidence:.0%}")
summary[1].metric("Operations", len(plan.operations))
summary[2].metric("Plan version", plan.plan_version)

operation_rows = [{
    "Order": number, "Operation": operation.operation_type.value,
    "Fields": ", ".join(operation.target_fields), "Explanation": operation.explanation,
} for number, operation in enumerate(plan.operations, 1)]
st.dataframe(operation_rows, use_container_width=True, hide_index=True)
if plan.potentially_excluded_rows:
    st.info("Potential exclusions: " + plan.potentially_excluded_rows)
for warning in plan.warnings:
    st.warning(warning)
for unsupported in plan.unsupported_requests:
    st.error("Unsupported request: " + unsupported)

adjusted_plan = editable_mapping(plan, source.columns.tolist())
mapping = adjusted_plan.operations[0].parameters["mapping"]
missing = [field for field in ("name", "price", "category") if not mapping.get(field)]
mapped_values = [value for value in mapping.values() if value]
duplicate_mapping = len(mapped_values) != len(set(mapped_values))
if missing:
    st.error("Resolve required mappings: " + ", ".join(missing))
if duplicate_mapping:
    st.error("A source column can only be mapped to one standard field.")

approval_controls = st.columns(2)
if approval_controls[0].button(
    "Approve this plan", type="primary", use_container_width=True,
    disabled=bool(missing or duplicate_mapping),
):
    st.session_state.approved_plan = adjusted_plan
    st.session_state.approved_signature = current_signature
    st.session_state.pop("normalization_result", None)
    st.session_state.pop("review_approval_signature", None)
    st.rerun()
if approval_controls[1].button("Reject and revise", use_container_width=True):
    for key in ("agent_plan", "approved_plan", "normalization_result", "review_approval_signature"):
        st.session_state.pop(key, None)
    for field in ("name", "price", "currency", "category", "size"):
        st.session_state.pop(f"agent_mapping_{field}", None)
    st.rerun()

approved_plan = st.session_state.get("approved_plan")
if approved_plan is None or st.session_state.get("approved_signature") != current_signature:
    st.info("Approve the proposed operations before the catalogue can be changed.")
    st.stop()
st.success("Plan approved. No catalogue data was changed before this approval.")

if "normalization_result" not in st.session_state:
    if st.button("Execute approved plan", type="primary"):
        try:
            result = execute_agent_plan(
                source, approved_plan, st.session_state.session_id, instruction, default_currency,
            )
            context = {"session_id": st.session_state.session_id, "instruction": instruction,
                       "plan_version": approved_plan.plan_version}
            result.report = add_approval_record(result.report, context, "plan")
            st.session_state.normalization_result = result
            st.rerun()
        except OperationExecutionError as error:
            st.error(str(error))
    st.stop()

result = st.session_state.normalization_result
st.subheader("3. Review and correct the result")
st.caption("Edit standardized values directly. Clear Include to omit a row. Excluded rows remain visible and reversible.")
edited = st.data_editor(
    result.catalogue, use_container_width=True, hide_index=True,
    disabled=["source_row", "issues"],
    column_config={
        "include": st.column_config.CheckboxColumn("Include", default=True),
        "price": st.column_config.NumberColumn("Price", min_value=0.0, format="%.2f"),
        "currency": st.column_config.SelectboxColumn("Currency", options=sorted(VALID_CURRENCIES)),
        "issues": st.column_config.TextColumn("Issues", width="large"),
    }, key="catalogue_editor",
)
validated = revalidate_catalogue(edited)
context = {"session_id": st.session_state.session_id, "instruction": instruction,
           "plan_version": approved_plan.plan_version}
final_report = build_final_report(result.catalogue, validated, result.report, context)
included = validated["include"].fillna(False)
blocking = included & validated["issues"].fillna("").ne("")
valid_count = int((included & ~blocking).sum())
excluded_count = int((~included).sum())
error_count = int(blocking.sum())

review_metrics = st.columns(3)
review_metrics[0].metric("Ready to export", valid_count)
review_metrics[1].metric("Excluded", excluded_count)
review_metrics[2].metric("Blocking rows", error_count)
with st.expander(f"Complete change and decision history ({len(final_report)})", expanded=True):
    st.dataframe(final_report, use_container_width=True, hide_index=True)
with st.expander("Approved agent plan JSON"):
    st.code(json.dumps(plan_to_dict(approved_plan), ensure_ascii=False, indent=2), language="json")

st.subheader("4. Approve and export")
current_review_signature = review_signature(validated)
if error_count:
    st.error("Export is blocked. Correct every included row with an issue, or clear Include for that row.")
elif valid_count == 0:
    st.warning("At least one valid included row is required before export.")
elif st.button("Approve reviewed result", type="primary"):
    st.session_state.review_approval_signature = current_review_signature
    st.rerun()

if st.session_state.get("review_approval_signature") != current_review_signature:
    if st.session_state.get("review_approval_signature"):
        st.warning("The reviewed data changed after approval. Approve the result again before export.")
    st.stop()

approved_report = add_approval_record(final_report, context, "result")
st.success("Reviewed result approved. Exports are now enabled.")
downloads = st.columns(3)
downloads[0].download_button("Download clean CSV", catalogue_to_csv(validated),
                             "normalized_catalogue.csv", "text/csv", use_container_width=True)
downloads[1].download_button("Download clean JSON", catalogue_to_json(validated),
                             "normalized_catalogue.json", "application/json", use_container_width=True)
downloads[2].download_button("Download audit report", report_to_csv(approved_report),
                             "normalization_audit.csv", "text/csv", use_container_width=True)
