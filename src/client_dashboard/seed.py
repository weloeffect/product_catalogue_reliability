"""Idempotent realistic fixtures for the dashboard demonstration."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from .models import ActionHistory, Blocker, ClientIntegration, StageStatus


def _timestamp(days_ago: int) -> datetime:
    return datetime.combine(date.today() - timedelta(days=days_ago), time(9), tzinfo=timezone.utc)


def seed_dashboard(session_factory: sessionmaker) -> int:
    """Create fixtures once and return the number of integrations in the database."""
    with session_factory() as session:
        existing = session.scalar(select(func.count()).select_from(ClientIntegration)) or 0
        if existing:
            return existing

        today = date.today()
        fixtures = [
            ClientIntegration(
                client_name="Bistro Lumière", marketplace="Uber Eats", owner="Camille Martin",
                planned_go_live=today + timedelta(days=18),
                catalogue_status=StageStatus.pending.value, validation_status=StageStatus.pending.value,
                api_status=StageStatus.pending.value, testing_status=StageStatus.pending.value,
                created_at=_timestamp(2), updated_at=_timestamp(2),
                actions=[ActionHistory(action="Integration created", details="Kick-off scheduled", actor="Camille Martin", created_at=_timestamp(2))],
            ),
            ClientIntegration(
                client_name="Green Bowl", marketplace="Deliveroo", owner="Nadia Laurent",
                planned_go_live=today + timedelta(days=9),
                catalogue_status=StageStatus.complete.value, validation_status=StageStatus.in_progress.value,
                api_status=StageStatus.pending.value, testing_status=StageStatus.pending.value,
                created_at=_timestamp(14), updated_at=_timestamp(1),
                actions=[
                    ActionHistory(action="Catalogue received", details="312 products imported", actor="Nadia Laurent", created_at=_timestamp(8)),
                    ActionHistory(action="Validation started", details="Category mapping under review", actor="Data team", created_at=_timestamp(1)),
                ],
            ),
            ClientIntegration(
                client_name="Casa Napoli", marketplace="Just Eat", owner="Lucas Bernard",
                planned_go_live=today - timedelta(days=3),
                catalogue_status=StageStatus.complete.value, validation_status=StageStatus.complete.value,
                api_status=StageStatus.failed.value, testing_status=StageStatus.pending.value,
                created_at=_timestamp(30), updated_at=_timestamp(1),
                blockers=[Blocker(description="Marketplace API credentials are rejected", severity="critical", active=True, created_at=_timestamp(4))],
                actions=[ActionHistory(action="API connection failed", details="401 returned by marketplace sandbox", actor="Lucas Bernard", created_at=_timestamp(4))],
            ),
            ClientIntegration(
                client_name="Tokyo Bento", marketplace="Uber Eats", owner="Sarah Dubois",
                planned_go_live=today - timedelta(days=12),
                catalogue_status=StageStatus.complete.value, validation_status=StageStatus.complete.value,
                api_status=StageStatus.complete.value, testing_status=StageStatus.complete.value,
                created_at=_timestamp(45), updated_at=_timestamp(14),
                actions=[ActionHistory(action="Integration went live", details="Production synchronization enabled", actor="Sarah Dubois", created_at=_timestamp(14))],
            ),
            ClientIntegration(
                client_name="Burger Station", marketplace="Glovo", owner="Camille Martin",
                planned_go_live=today + timedelta(days=2),
                catalogue_status=StageStatus.complete.value, validation_status=StageStatus.complete.value,
                api_status=StageStatus.in_progress.value, testing_status=StageStatus.complete.value,
                created_at=_timestamp(21), updated_at=_timestamp(1),
                actions=[ActionHistory(action="End-to-end tests passed", details="Order flow validated in sandbox", actor="QA team", created_at=_timestamp(1))],
            ),
            ClientIntegration(
                client_name="Le Petit Marché", marketplace="Deliveroo", owner="Nadia Laurent",
                planned_go_live=today - timedelta(days=1),
                catalogue_status=StageStatus.complete.value, validation_status=StageStatus.in_progress.value,
                api_status=StageStatus.complete.value, testing_status=StageStatus.in_progress.value,
                created_at=_timestamp(25), updated_at=_timestamp(2),
                blockers=[Blocker(description="Missing VAT rates for 24 catalogue items", severity="high", active=True, created_at=_timestamp(3))],
                actions=[ActionHistory(action="Data issue escalated", details="Client asked to provide VAT mapping", actor="Nadia Laurent", created_at=_timestamp(3))],
            ),
            ClientIntegration(
                client_name="Taco Libre", marketplace="Just Eat", owner="Lucas Bernard",
                planned_go_live=today + timedelta(days=30),
                catalogue_status=StageStatus.complete.value, validation_status=StageStatus.complete.value,
                api_status=StageStatus.in_progress.value, testing_status=StageStatus.pending.value,
                created_at=_timestamp(12), updated_at=_timestamp(2),
                blockers=[Blocker(description="Old image format was replaced", severity="medium", active=False, created_at=_timestamp(10), resolved_at=_timestamp(7))],
                actions=[ActionHistory(action="Blocker resolved", details="Catalogue images converted to JPEG", actor="Lucas Bernard", created_at=_timestamp(7))],
            ),
            ClientIntegration(
                client_name="Nordic Coffee", marketplace="Glovo", owner="Sarah Dubois",
                planned_go_live=today + timedelta(days=14),
                catalogue_status=StageStatus.complete.value, validation_status=StageStatus.complete.value,
                api_status=StageStatus.complete.value, testing_status=StageStatus.in_progress.value,
                created_at=_timestamp(18), updated_at=_timestamp(1),
                actions=[ActionHistory(action="Testing started", details="First sandbox order received", actor="Sarah Dubois", created_at=_timestamp(1))],
            ),
        ]
        session.add_all(fixtures)
        session.commit()
        return len(fixtures)

