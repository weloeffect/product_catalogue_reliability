from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import sessionmaker
from streamlit.testing.v1 import AppTest

from src.client_dashboard.database import create_dashboard_database
from src.client_dashboard.models import Blocker, ClientIntegration, OverallStatus, StageStatus
from src.client_dashboard.repository import (
    IntegrationFilters, IntegrationRepository, calculate_progress, derive_overall_status, is_overdue,
)
from src.client_dashboard.seed import seed_dashboard


def integration(**overrides):
    values = {
        "client_name": "Test Client", "marketplace": "Test Market", "owner": "Test Owner",
        "planned_go_live": date.today() + timedelta(days=1),
        "catalogue_status": StageStatus.pending.value, "validation_status": StageStatus.pending.value,
        "api_status": StageStatus.pending.value, "testing_status": StageStatus.pending.value,
    }
    values.update(overrides)
    return ClientIntegration(**values)


def test_progress_calculation():
    item = integration(
        catalogue_status=StageStatus.complete.value,
        validation_status=StageStatus.complete.value,
        api_status=StageStatus.in_progress.value,
    )
    assert calculate_progress(item) == 50


def test_status_precedence():
    not_started = integration()
    assert derive_overall_status(not_started) == OverallStatus.not_started

    not_started.api_status = StageStatus.in_progress.value
    assert derive_overall_status(not_started) == OverallStatus.in_progress

    ready = integration(testing_status=StageStatus.complete.value)
    assert derive_overall_status(ready) == OverallStatus.ready

    live = integration(
        catalogue_status="complete", validation_status="complete", api_status="complete", testing_status="complete"
    )
    assert derive_overall_status(live) == OverallStatus.live
    live.blockers.append(Blocker(description="Production issue", severity="critical", active=True))
    assert derive_overall_status(live) == OverallStatus.blocked

    failed = integration(api_status=StageStatus.failed.value)
    assert derive_overall_status(failed) == OverallStatus.blocked


def test_overdue_rules():
    past = integration(planned_go_live=date.today() - timedelta(days=1))
    assert is_overdue(past, OverallStatus.in_progress)
    assert not is_overdue(past, OverallStatus.live)
    today = integration(planned_go_live=date.today())
    assert not is_overdue(today, OverallStatus.in_progress)


def test_seed_is_idempotent_and_repository_filters(tmp_path):
    _, factory = create_dashboard_database(f"sqlite:///{tmp_path / 'dashboard.db'}")
    assert seed_dashboard(factory) == 8
    assert seed_dashboard(factory) == 8
    repo = IntegrationRepository(factory)
    all_views = repo.list_integrations()
    assert len(all_views) == 8
    assert {view.overall_status for view in all_views} >= {
        OverallStatus.not_started, OverallStatus.in_progress, OverallStatus.blocked,
        OverallStatus.ready, OverallStatus.live,
    }

    deliveroo = repo.list_integrations(IntegrationFilters(marketplaces=("Deliveroo",)))
    assert len(deliveroo) == 2
    assert all(view.integration.marketplace == "Deliveroo" for view in deliveroo)

    owner = repo.list_integrations(IntegrationFilters(owners=("Camille Martin",)))
    assert {view.integration.client_name for view in owner} == {"Bistro Lumière", "Burger Station"}

    blocked = repo.list_integrations(IntegrationFilters(statuses=(OverallStatus.blocked.value,)))
    assert {view.integration.client_name for view in blocked} == {"Casa Napoli", "Le Petit Marché"}

    overdue = repo.list_integrations(IntegrationFilters(overdue_only=True))
    assert {view.integration.client_name for view in overdue} == {"Casa Napoli", "Le Petit Marché"}


def test_blockers_history_details_and_empty_results(tmp_path):
    _, factory = create_dashboard_database(f"sqlite:///{tmp_path / 'details.db'}")
    seed_dashboard(factory)
    repo = IntegrationRepository(factory)
    blocked = next(view for view in repo.list_integrations() if view.integration.client_name == "Casa Napoli")
    detail = repo.get_integration(blocked.integration.id)
    assert detail is not None
    assert detail.active_blockers[0].description == "Marketplace API credentials are rejected"
    assert detail.integration.actions[0].action == "API connection failed"
    assert repo.get_integration(999_999) is None
    assert repo.list_integrations(IntegrationFilters(clients=("Unknown",))) == []


def test_streamlit_dashboard_starts(tmp_path, monkeypatch):
    monkeypatch.setenv("CLIENT_DASHBOARD_DATABASE_URL", f"sqlite:///{tmp_path / 'app.db'}")
    app = AppTest.from_file("client_dashboard_app.py")
    app.run(timeout=15)
    assert not app.exception
    assert app.title[0].value == "Client Integration Dashboard"
    assert [metric.label for metric in app.metric[:5]] == [
        "Integrations", "Live", "Blocked", "Overdue", "Average progress"
    ]
