"""Read/query layer and deterministic dashboard calculations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload, sessionmaker

from .models import ClientIntegration, IntegrationView, OverallStatus, StageStatus


@dataclass(frozen=True)
class IntegrationFilters:
    clients: tuple[str, ...] = ()
    marketplaces: tuple[str, ...] = ()
    owners: tuple[str, ...] = ()
    statuses: tuple[str, ...] = ()
    overdue_only: bool = False


def calculate_progress(integration: ClientIntegration) -> int:
    completed = sum(value == StageStatus.complete.value for value in integration.stage_values)
    return round(completed / len(integration.stage_values) * 100)


def derive_overall_status(integration: ClientIntegration) -> OverallStatus:
    active_blocker = any(blocker.active for blocker in integration.blockers)
    if active_blocker or StageStatus.failed.value in integration.stage_values:
        return OverallStatus.blocked
    if all(value == StageStatus.complete.value for value in integration.stage_values):
        return OverallStatus.live
    if integration.testing_status == StageStatus.complete.value:
        return OverallStatus.ready
    if any(value != StageStatus.pending.value for value in integration.stage_values):
        return OverallStatus.in_progress
    return OverallStatus.not_started


def is_overdue(integration: ClientIntegration, overall_status: OverallStatus, today: date | None = None) -> bool:
    return integration.planned_go_live < (today or date.today()) and overall_status != OverallStatus.live


class IntegrationRepository:
    def __init__(self, session_factory: sessionmaker):
        self.session_factory = session_factory

    def list_integrations(
        self, filters: IntegrationFilters | None = None, *, today: date | None = None
    ) -> list[IntegrationView]:
        filters = filters or IntegrationFilters()
        with self.session_factory() as session:
            integrations = session.scalars(
                select(ClientIntegration)
                .options(selectinload(ClientIntegration.blockers), selectinload(ClientIntegration.actions))
                .order_by(ClientIntegration.planned_go_live, ClientIntegration.client_name)
            ).all()
            views = [self._to_view(item, today=today) for item in integrations]
        return [view for view in views if self._matches(view, filters)]

    def get_integration(self, integration_id: int, *, today: date | None = None) -> IntegrationView | None:
        with self.session_factory() as session:
            integration = session.scalar(
                select(ClientIntegration)
                .where(ClientIntegration.id == integration_id)
                .options(selectinload(ClientIntegration.blockers), selectinload(ClientIntegration.actions))
            )
            return self._to_view(integration, today=today) if integration else None

    @staticmethod
    def _to_view(integration: ClientIntegration, *, today: date | None = None) -> IntegrationView:
        status = derive_overall_status(integration)
        blockers = tuple(blocker for blocker in integration.blockers if blocker.active)
        return IntegrationView(
            integration=integration,
            progress=calculate_progress(integration),
            overall_status=status,
            overdue=is_overdue(integration, status, today=today),
            active_blockers=blockers,
        )

    @staticmethod
    def _matches(view: IntegrationView, filters: IntegrationFilters) -> bool:
        item = view.integration
        return (
            (not filters.clients or item.client_name in filters.clients)
            and (not filters.marketplaces or item.marketplace in filters.marketplaces)
            and (not filters.owners or item.owner in filters.owners)
            and (not filters.statuses or view.overall_status.value in filters.statuses)
            and (not filters.overdue_only or view.overdue)
        )

