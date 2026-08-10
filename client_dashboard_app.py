"""Read-only Streamlit dashboard for tracking client integrations."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.client_dashboard.database import create_dashboard_database
from src.client_dashboard.models import OverallStatus
from src.client_dashboard.repository import IntegrationFilters, IntegrationRepository
from src.client_dashboard.seed import seed_dashboard

st.set_page_config(page_title="Client Integration Dashboard", page_icon="📊", layout="wide")


@st.cache_resource
def repository() -> IntegrationRepository:
    _, session_factory = create_dashboard_database()
    seed_dashboard(session_factory)
    return IntegrationRepository(session_factory)


repo = repository()
all_views = repo.list_integrations()

st.title("Client Integration Dashboard")
st.caption("Operational view of marketplace onboarding progress, blockers, and planned launches")

with st.sidebar:
    st.header("Filters")
    clients = st.multiselect("Client", sorted({v.integration.client_name for v in all_views}))
    marketplaces = st.multiselect("Marketplace", sorted({v.integration.marketplace for v in all_views}))
    owners = st.multiselect("Responsible person", sorted({v.integration.owner for v in all_views}))
    statuses = st.multiselect("Status", [status.value for status in OverallStatus])
    overdue_only = st.checkbox("Overdue only")

views = repo.list_integrations(IntegrationFilters(
    clients=tuple(clients), marketplaces=tuple(marketplaces), owners=tuple(owners),
    statuses=tuple(statuses), overdue_only=overdue_only,
))

total = len(views)
live = sum(view.overall_status == OverallStatus.live for view in views)
blocked = sum(bool(view.active_blockers) or view.overall_status == OverallStatus.blocked for view in views)
overdue = sum(view.overdue for view in views)
average_progress = round(sum(view.progress for view in views) / total) if total else 0

kpis = st.columns(5)
kpis[0].metric("Integrations", total)
kpis[1].metric("Live", live)
kpis[2].metric("Blocked", blocked)
kpis[3].metric("Overdue", overdue)
kpis[4].metric("Average progress", f"{average_progress}%")

overview_tab, blockers_tab, overdue_tab, details_tab = st.tabs(
    ["Overview", "Active blockers", "Overdue", "Integration details"]
)


def overview_rows(selected_views):
    return [{
        "Client": view.integration.client_name,
        "Marketplace": view.integration.marketplace,
        "Progress": view.progress,
        "Status": view.overall_status.value,
        "Planned go-live": view.integration.planned_go_live,
        "Overdue": "Yes" if view.overdue else "No",
        "Blockers": len(view.active_blockers),
        "Responsible": view.integration.owner,
    } for view in selected_views]


with overview_tab:
    st.subheader("Integration portfolio")
    rows = overview_rows(views)
    if rows:
        st.dataframe(
            pd.DataFrame(rows), width="stretch", hide_index=True,
            column_config={"Progress": st.column_config.ProgressColumn("Progress", min_value=0, max_value=100, format="%d%%")},
        )
    else:
        st.info("No integrations match the selected filters.")

with blockers_tab:
    st.subheader("Active blocking issues")
    blocker_rows = [{
        "Client": view.integration.client_name,
        "Marketplace": view.integration.marketplace,
        "Severity": blocker.severity.title(),
        "Issue": blocker.description,
        "Owner": view.integration.owner,
        "Reported": blocker.created_at.date(),
    } for view in views for blocker in view.active_blockers]
    if blocker_rows:
        st.dataframe(pd.DataFrame(blocker_rows), width="stretch", hide_index=True)
    else:
        st.success("No active blockers for the selected integrations.")

with overdue_tab:
    st.subheader("Integrations past their planned go-live date")
    overdue_rows = overview_rows([view for view in views if view.overdue])
    if overdue_rows:
        st.dataframe(pd.DataFrame(overdue_rows), width="stretch", hide_index=True)
    else:
        st.success("No overdue integrations for the selected filters.")

with details_tab:
    st.subheader("Integration details")
    if views:
        selected_id = st.selectbox(
            "Select an integration", [view.integration.id for view in views],
            format_func=lambda integration_id: next(
                view.integration.client_name for view in views if view.integration.id == integration_id
            ),
        )
        selected = repo.get_integration(selected_id)
        if selected:
            item = selected.integration
            st.markdown(f"### {item.client_name} · {item.marketplace}")
            facts = st.columns(4)
            facts[0].metric("Status", selected.overall_status.value)
            facts[1].metric("Progress", f"{selected.progress}%")
            facts[2].metric("Planned go-live", item.planned_go_live.isoformat())
            facts[3].metric("Owner", item.owner)

            st.markdown("#### Stage progress")
            stages = pd.DataFrame([
                {"Stage": "Catalogue received", "Status": item.catalogue_status.replace("_", " ").title()},
                {"Stage": "Data validation", "Status": item.validation_status.replace("_", " ").title()},
                {"Stage": "API connection", "Status": item.api_status.replace("_", " ").title()},
                {"Stage": "Testing", "Status": item.testing_status.replace("_", " ").title()},
            ])
            st.dataframe(stages, width="stretch", hide_index=True)

            st.markdown("#### Blockers")
            if item.blockers:
                st.dataframe(pd.DataFrame([{
                    "Status": "Active" if blocker.active else "Resolved",
                    "Severity": blocker.severity.title(), "Issue": blocker.description,
                    "Created": blocker.created_at.date(),
                } for blocker in item.blockers]), width="stretch", hide_index=True)
            else:
                st.caption("No blockers recorded.")

            st.markdown("#### Action history")
            if item.actions:
                st.dataframe(pd.DataFrame([{
                    "Date": action.created_at.date(), "Action": action.action,
                    "Details": action.details, "Actor": action.actor,
                } for action in reversed(item.actions)]), width="stretch", hide_index=True)
            else:
                st.caption("No actions recorded.")
    else:
        st.info("No integration is available for the selected filters.")
