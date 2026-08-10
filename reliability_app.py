"""Streamlit dashboard for the ULTY catalogue reliability pipeline."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from src.catalogue_quality.config import PipelineConfig
from src.catalogue_quality.database import CatalogueDatabase
from src.catalogue_quality.pipeline import CataloguePipeline
from src.catalogue_quality.semantic import GeminiSemanticEnricher, SemanticEnrichmentError
from src.catalogue_quality.validation import SchemaError


st.set_page_config(page_title="ULTY Catalogue Reliability", page_icon="✓", layout="wide")
st.markdown(
    """
    <style>
    div[data-testid="stFileUploaderDropzoneInstructions"] span {
        display: none;
    }
    </style>
    """,
    unsafe_allow_html=True,
)
st.title("ULTY Product Catalogue Reliability")

GUIDE_PATH = Path("docs/dashboard_user_guide.md")
GUIDE_TEXT = GUIDE_PATH.read_text(encoding="utf-8") if GUIDE_PATH.exists() else ""
with st.sidebar.expander("Quick help"):
    st.markdown(
        "1. Upload a CSV or load the demo.\n"
        "2. Optionally enable Gemini.\n"
        "3. Inspect anomalies and duplicates.\n"
        "4. Resolve the human-review queue.\n"
        "5. Download the clean catalogue and report."
    )


@st.cache_data(show_spinner=False)
def run_pipeline(payload: bytes, filename: str, enable_llm: bool, model: str) -> object:
    separator = ";" if payload[:4096].count(b";") > payload[:4096].count(b",") else ","
    frame = pd.read_csv(pd.io.common.BytesIO(payload), sep=separator, dtype=str)
    taxonomy_path = Path("data/reference/taxonomy.txt")
    config = PipelineConfig.with_taxonomy_file(taxonomy_path) if taxonomy_path.exists() else PipelineConfig()
    enricher = GeminiSemanticEnricher(config.taxonomy_paths, model=model or None) if enable_llm else None
    return CataloguePipeline(config, semantic_enricher=enricher).run(frame)


uploaded = st.sidebar.file_uploader("Daily product catalogue", type=["csv"])
enable_llm = st.sidebar.toggle("Enable Gemini enrichment", value=False)
gemini_model = st.sidebar.text_input("Gemini model", value="gemini-3.6-flash", disabled=not enable_llm)
if enable_llm:
    st.sidebar.caption("Only selected ambiguous records are sent. The API key is read from GEMINI_API_KEY.")
sample_path = Path("sample_data/store_listing_produit.csv")
use_sample = st.sidebar.button("Load demonstration catalogue", disabled=not sample_path.exists())

if use_sample:
    st.session_state["catalogue_payload"] = sample_path.read_bytes()
    st.session_state["catalogue_name"] = sample_path.name
if uploaded is not None:
    st.session_state["catalogue_payload"] = uploaded.getvalue()
    st.session_state["catalogue_name"] = uploaded.name

if "catalogue_payload" not in st.session_state:
    st.info("Upload a CSV or load the demonstration catalogue to start.")
    if GUIDE_TEXT:
        st.markdown(GUIDE_TEXT)
    st.stop()

try:
    result = run_pipeline(
        st.session_state["catalogue_payload"], st.session_state["catalogue_name"], enable_llm, gemini_model
    )
except (SchemaError, SemanticEnrichmentError, UnicodeDecodeError, pd.errors.ParserError) as error:
    st.error(f"FILE_REJECTED — {error}")
    st.stop()

metrics = result.metrics
metric_columns = st.columns(6)
for column, (label, key) in zip(metric_columns, [
    ("Products", "products_processed"), ("Valid", "valid_products"),
    ("With anomalies", "products_with_anomalies"), ("Auto-resolved", "auto_corrected"),
    ("Duplicate pairs", "duplicate_candidates"), ("Human review", "human_reviews"),
]):
    column.metric(label, metrics[key])

overview, catalogue, validation, corrections, duplicates, review, performance, user_guide = st.tabs([
    "Overview", "Catalogue", "Validation", "Corrections", "Duplicates", "Human review",
    "Performance & cost", "User guide"
])

with overview:
    st.subheader("Processing result")
    statuses = result.clean_catalogue["quality_status"].value_counts().rename_axis("status").reset_index(name="products")
    st.bar_chart(statuses, x="status", y="products")
    with st.expander("Dataset profile"):
        st.json(result.profile)
    if result.warnings:
        st.warning("\n".join(result.warnings))

with catalogue:
    statuses = ["All", *result.clean_catalogue["quality_status"].drop_duplicates().tolist()]
    selected = st.selectbox("Quality status", statuses)
    shown = result.clean_catalogue if selected == "All" else result.clean_catalogue[result.clean_catalogue["quality_status"] == selected]
    st.dataframe(shown, use_container_width=True, hide_index=True)
    st.download_button("Download clean catalogue", result.clean_catalogue.to_csv(index=False).encode("utf-8-sig"), "clean_catalogue.csv", "text/csv")

with validation:
    st.dataframe(result.quality_report, use_container_width=True, hide_index=True)
    st.download_button("Download quality report", result.quality_report.to_csv(index=False).encode("utf-8-sig"), "quality_report.csv", "text/csv")

with corrections:
    changed = result.quality_report[result.quality_report["corrected_value"].astype(str).ne("")]
    st.dataframe(changed, use_container_width=True, hide_index=True)

with duplicates:
    st.dataframe(result.duplicate_candidates, use_container_width=True, hide_index=True)

with review:
    if result.human_review_queue.empty:
        st.success("No products currently require human review.")
    else:
        queue = result.human_review_queue
        product_id = st.selectbox("Product", queue["id_produit"].astype(str).tolist())
        row = queue[queue["id_produit"].astype(str) == product_id].iloc[0]
        st.write("Original and suggested result")
        editable = st.data_editor(pd.DataFrame([row]), use_container_width=True, hide_index=True, key=f"review-{product_id}")
        decision = st.radio("Decision", ["ACCEPT", "KEEP_ORIGINAL", "REJECT_SUGGESTION"], horizontal=True)
        reviewer = st.text_input("Reviewer", value="user")
        if st.button("Save review decision", type="primary"):
            database = CatalogueDatabase(PipelineConfig().database_path)
            original = row.to_dict()
            reviewed = editable.iloc[0].to_dict()
            database.save_review(product_id, decision, original, reviewed, reviewer)
            st.success("Decision saved. Accepted results will be reused on the next run.")
        st.download_button("Download review queue", queue.to_csv(index=False).encode("utf-8-sig"), "human_review_queue.csv", "text/csv")

with performance:
    timing_rows = [{"stage": key.removesuffix("_seconds"), "seconds": value} for key, value in metrics.items() if key.endswith("_seconds")]
    st.dataframe(pd.DataFrame(timing_rows), use_container_width=True, hide_index=True)
    st.metric("LLM calls", metrics["llm_calls"])
    token_columns = st.columns(3)
    token_columns[0].metric("Input tokens", metrics.get("llm_input_tokens", 0))
    token_columns[1].metric("Output tokens", metrics.get("llm_output_tokens", 0))
    token_columns[2].metric("LLM failures", metrics.get("llm_failures", 0))
    if not enable_llm:
        st.caption("Estimated LLM cost is €0.00 while semantic enrichment is disabled.")
    else:
        st.caption("Use these token counts with the pricing tier configured for your Gemini API account.")
    st.code(json.dumps(metrics, indent=2), language="json")

with user_guide:
    if GUIDE_TEXT:
        st.markdown(GUIDE_TEXT)
        st.download_button(
            "Download user guide",
            GUIDE_TEXT.encode("utf-8"),
            "ulty_dashboard_user_guide.md",
            "text/markdown",
        )
    else:
        st.warning("The dashboard user guide is unavailable. Contact the application administrator.")
