"""Read-only ULTY integration operations dashboard."""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path

import pandas as pd
import streamlit as st

DEMO_DATA_PATH = Path(__file__).parent / "data" / "ulty_dashboard_demo.json"

st.set_page_config(page_title="ULTY Integration", page_icon="↗", layout="wide")
st.markdown("""
<style>
    .stApp { background: #f5f7f4; color: #17211b; }
    [data-testid="stSidebar"] { background: #17251e; }
    [data-testid="stSidebar"] * { color: #eef5ef !important; }
    [data-testid="stSidebar"] .stButton button {
        background: #2f7d52 !important;
        border: 1px solid #63a57e !important;
        color: #ffffff !important;
        font-weight: 650;
    }
    [data-testid="stSidebar"] .stButton button * { color: #ffffff !important; }
    [data-testid="stSidebar"] .stButton button:hover {
        background: #3a9463 !important;
        border-color: #8bc4a2 !important;
    }
    [data-testid="stSidebar"] .stButton button:focus-visible {
        outline: 3px solid #b7dfc5 !important;
        outline-offset: 2px;
    }
    .block-container { padding-top: 2.2rem; max-width: 1480px; }
    .hero { padding: 1.25rem 1.4rem; background: linear-gradient(120deg,#163f2d,#286947);
            border-radius: 18px; color: white; margin-bottom: 1.2rem; }
    .hero h1 { font-size: 1.65rem; margin: 0 0 .25rem; }
    div[data-testid="stMetric"] { background: white; border: 1px solid #dfe6df;
            padding: 1rem 1.1rem; border-radius: 14px; box-shadow: 0 4px 16px rgba(26,54,39,.04); }
    div[data-testid="stMetric"] [data-testid="stMetricLabel"] p,
    div[data-testid="stMetric"] [data-testid="stMetricValue"],
    div[data-testid="stMetric"] [data-testid="stMetricValue"] * {
        color: #17211b !important;
        opacity: 1 !important;
    }
    div[data-testid="stAlert"] { border-color: #ead889; }
    div[data-testid="stAlert"] *,
    div[data-testid="stAlert"] p { color: #594600 !important; opacity: 1 !important; }
    [data-testid="stCaptionContainer"] *, .stCaptionContainer * { color: #637068 !important; }
    .status { display:inline-block; padding:.3rem .7rem; border-radius:999px; font-size:.78rem;
              font-weight:700; letter-spacing:.06em; }
    .healthy { background:#dff4e6; color:#14622f; }
    .warning { background:#fff0c7; color:#815b00; }
    .error { background:#ffe0dc; color:#9e2f25; }
    .unknown { background:#e8ece9; color:#526159; }
    .small-label { color:#637068; text-transform:uppercase; letter-spacing:.08em; font-size:.72rem; }
</style>
""", unsafe_allow_html=True)


@st.cache_data(show_spinner=False)
def demo_data() -> dict:
    with DEMO_DATA_PATH.open(encoding="utf-8") as handle:
        return json.load(handle)


def load(path: str, params: dict | None = None, default=None):
    data = demo_data()
    params = params or {}
    runs = sorted(data["runs"], key=lambda item: item["started_at"], reverse=True)
    mappings = data["mappings"]
    issues = [
        {**issue, "sync_id": run["sync_id"]}
        for run in runs for issue in run.get("issues", [])
    ]

    if path == "/dashboard/summary":
        latest = runs[0] if runs else None
        latest_date = latest["completed_at"][:10] if latest else None
        recent_issues = [issue for issue in issues if issue["created_at"].startswith(latest_date or "")]
        return {
            "status": latest["status"] if latest else "UNKNOWN",
            "latest_run": latest,
            "products": {
                "total": len(mappings),
                "valid": sum(item["mapping_status"] == "VALID" for item in mappings),
                "rejected": sum(item["mapping_status"] != "VALID" for item in mappings),
                "missing_ean": sum(item.get("issue_code") == "missing_ean" for item in mappings),
                "multiple_eans": sum(item.get("issue_code") == "multiple_eans" for item in mappings),
            },
            "issues": {
                "issues_today": len(recent_issues),
                "negative_stock": sum(item["code"] == "negative_stock" for item in recent_issues),
                "mapping_errors": sum(item["code"] == "unknown_product" for item in recent_issues),
                "technical_errors": sum(item["code"] == "destination_error" for item in recent_issues),
            },
        }
    if path == "/dashboard/synchronizations":
        status = params.get("status")
        filtered = [run for run in runs if not status or run["status"] == status]
        return filtered[:int(params.get("limit") or 100)]
    if path.startswith("/dashboard/synchronizations/"):
        sync_id = path.rsplit("/", 1)[-1]
        return next((run for run in runs if run["sync_id"] == sync_id), default or {})
    if path == "/dashboard/mappings":
        query = str(params.get("q") or "").casefold()
        status = params.get("mapping_status")
        filtered = [
            item for item in mappings
            if (not status or item["mapping_status"] == status)
            and (
                not query or query in " ".join(
                    str(item.get(key) or "") for key in ("store_product_id", "ean", "product_name")
                ).casefold()
            )
        ]
        return filtered[:int(params.get("limit") or 500)]
    if path == "/dashboard/products/issues":
        code = params.get("code")
        filtered = [
            item for item in mappings
            if item["mapping_status"] != "VALID" and (not code or item.get("issue_code") == code)
        ]
        return filtered[:int(params.get("limit") or 500)]
    if path == "/dashboard/stock/issues":
        code = params.get("code")
        filtered = [
            item for item in issues
            if item["entity"] == "stock" and (not code or item["code"] == code)
        ]
        return filtered[:int(params.get("limit") or 500)]
    if path == "/dashboard/errors":
        return [item for item in issues if item["code"] == "destination_error"]
    return [] if default is None else default


def time_label(value: str | None) -> str:
    if not value:
        return "Never"
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime("%d %b %Y · %H:%M")
    except ValueError:
        return value


def table(records: list[dict], *, columns: list[str] | None = None) -> None:
    if not records:
        st.info("No records match this view.")
        return
    frame = pd.DataFrame(records)
    if columns:
        frame = frame[[column for column in columns if column in frame.columns]]
    st.dataframe(frame, use_container_width=True, hide_index=True)


st.sidebar.markdown("## ULTY · Ops")
st.sidebar.caption("Integration monitoring")
page = st.sidebar.radio(
    "Navigation", ["Overview", "Product issues", "EAN mappings", "Stock & price", "Synchronizations", "Errors"]
)
if st.sidebar.button("Refresh data", use_container_width=True):
    st.cache_data.clear()
    st.rerun()
st.sidebar.markdown("---")
st.sidebar.caption("Read-only dashboard · No source data can be changed here")

st.markdown(
    f'<div class="hero"><h1>{page}</h1></div>',
    unsafe_allow_html=True,
)

if page == "Overview":
    summary = load("/dashboard/summary", default={})
    status_value = summary.get("status", "UNKNOWN")
    status_class = status_value.lower() if status_value.lower() in {"healthy", "warning", "error"} else "unknown"
    latest = summary.get("latest_run") or {}
    products = summary.get("products") or {}
    issues = summary.get("issues") or {}
    st.markdown(
        f'<span class="small-label">Integration health</span><br><span class="status {status_class}">● {status_value}</span>',
        unsafe_allow_html=True,
    )
    st.caption(f"Last synchronization: {time_label(latest.get('completed_at'))}")

    metric_columns = st.columns(4)
    metric_columns[0].metric("Products observed", products.get("total", 0))
    metric_columns[1].metric("Valid mappings", products.get("valid", 0))
    metric_columns[2].metric("Rejected products", products.get("rejected", 0))
    metric_columns[3].metric("Issues today", issues.get("issues_today", 0))

    st.markdown("### Latest processing result")
    flow_columns = st.columns(4)
    flow_columns[0].metric("Products received", latest.get("products_received", 0))
    flow_columns[1].metric("Products updated", latest.get("products_synced", 0))
    flow_columns[2].metric("Inventory received", latest.get("inventory_received", 0))
    flow_columns[3].metric("Stock updated", latest.get("stock_synced", 0))

    st.markdown("### Attention required")
    alerts = [
        (products.get("missing_ean", 0), "products are missing an EAN"),
        (products.get("multiple_eans", 0), "products have multiple EANs"),
        (issues.get("negative_stock", 0), "negative stock values detected today"),
        (issues.get("mapping_errors", 0), "inventory records have no product mapping"),
        (issues.get("technical_errors", 0), "technical errors recorded today"),
    ]
    visible = [(count, label) for count, label in alerts if count]
    if visible:
        for count, label in visible:
            st.warning(f"{count} {label}")
    else:
        st.success("No active operational warnings in the latest data.")

elif page == "Product issues":
    left, right = st.columns([2, 1])
    code = left.selectbox(
        "Issue type", ["All", "missing_ean", "multiple_eans", "invalid_ean", "duplicate_ean", "invalid_product", "draft_product"]
    )
    limit = right.number_input("Maximum rows", 10, 1000, 250, 10)
    records = load("/dashboard/products/issues", {"code": None if code == "All" else code, "limit": limit})
    table(records, columns=["store_product_id", "product_name", "product_status", "ean", "issue_code", "updated_at"])
    if records:
        selected = st.selectbox(
            "Inspect product", records, format_func=lambda item: f"{item.get('product_name') or 'Unnamed'} · {item['store_product_id']}"
        )
        st.json(selected)

elif page == "EAN mappings":
    search_col, status_col = st.columns([2, 1])
    query = search_col.text_input("Search EAN, external ID, or product name")
    mapping_status = status_col.selectbox("Mapping status", ["All", "VALID", "REJECTED"])
    records = load(
        "/dashboard/mappings",
        {"q": query or None, "mapping_status": None if mapping_status == "All" else mapping_status},
    )
    table(records, columns=["store_product_id", "ean", "product_name", "product_status", "mapping_status", "issue_code", "updated_at"])

elif page == "Stock & price":
    issue_type = st.selectbox("Stock issue", ["All", "negative_stock", "unknown_product", "invalid_inventory", "destination_error"])
    records = load("/dashboard/stock/issues", {"code": None if issue_type == "All" else issue_type})
    table(records, columns=["created_at", "product_name", "entity_id", "ean", "code", "source_value", "transformed_value", "message"])
    st.caption("Price validation issues appear in Product issues because price is supplied by the product feed.")

elif page == "Synchronizations":
    status_filter = st.selectbox("Run status", ["All", "HEALTHY", "WARNING", "ERROR"])
    runs = load("/dashboard/synchronizations", {"status": None if status_filter == "All" else status_filter})
    table(runs, columns=["sync_id", "started_at", "status", "duration_seconds", "products_received", "products_synced", "products_skipped", "inventory_received", "stock_synced", "stock_skipped"])
    if runs:
        selected_id = st.selectbox("Synchronization detail", [run["sync_id"] for run in runs])
        detail = load(f"/dashboard/synchronizations/{selected_id}", default={})
        columns = st.columns(4)
        columns[0].metric("Status", detail.get("status", "—"))
        columns[1].metric("Duration", f"{detail.get('duration_seconds', 0):.2f}s")
        columns[2].metric("Products rejected", detail.get("products_skipped", 0))
        columns[3].metric("Stock rejected", detail.get("stock_skipped", 0))
        st.markdown("#### Issues in this run")
        table(detail.get("issues", []), columns=["created_at", "entity", "entity_id", "ean", "code", "message"])

elif page == "Errors":
    errors = load("/dashboard/errors")
    table(errors, columns=["created_at", "sync_id", "entity", "entity_id", "ean", "code", "message"])
    if not errors:
        st.success("No technical integration errors have been recorded.")
