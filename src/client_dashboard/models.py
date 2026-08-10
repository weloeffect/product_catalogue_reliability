"""Database and typed view models for client integrations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
from enum import StrEnum

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class StageStatus(StrEnum):
    pending = "pending"
    in_progress = "in_progress"
    complete = "complete"
    failed = "failed"


class OverallStatus(StrEnum):
    blocked = "Blocked"
    live = "Live"
    ready = "Ready for go-live"
    in_progress = "In progress"
    not_started = "Not started"


class ClientIntegration(Base):
    __tablename__ = "client_integrations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    client_name: Mapped[str] = mapped_column(String(200), index=True)
    marketplace: Mapped[str] = mapped_column(String(100), index=True)
    owner: Mapped[str] = mapped_column(String(150), index=True)
    planned_go_live: Mapped[date] = mapped_column(Date)
    catalogue_status: Mapped[str] = mapped_column(String(20), default=StageStatus.pending.value)
    validation_status: Mapped[str] = mapped_column(String(20), default=StageStatus.pending.value)
    api_status: Mapped[str] = mapped_column(String(20), default=StageStatus.pending.value)
    testing_status: Mapped[str] = mapped_column(String(20), default=StageStatus.pending.value)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    blockers: Mapped[list[Blocker]] = relationship(
        back_populates="integration", cascade="all, delete-orphan", order_by="Blocker.created_at"
    )
    actions: Mapped[list[ActionHistory]] = relationship(
        back_populates="integration", cascade="all, delete-orphan", order_by="ActionHistory.created_at"
    )

    @property
    def stage_values(self) -> tuple[str, str, str, str]:
        return (self.catalogue_status, self.validation_status, self.api_status, self.testing_status)


class Blocker(Base):
    __tablename__ = "integration_blockers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    integration_id: Mapped[int] = mapped_column(ForeignKey("client_integrations.id"), index=True)
    description: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(20), default="high")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    integration: Mapped[ClientIntegration] = relationship(back_populates="blockers")


class ActionHistory(Base):
    __tablename__ = "integration_action_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    integration_id: Mapped[int] = mapped_column(ForeignKey("client_integrations.id"), index=True)
    action: Mapped[str] = mapped_column(String(200))
    details: Mapped[str] = mapped_column(Text, default="")
    actor: Mapped[str] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    integration: Mapped[ClientIntegration] = relationship(back_populates="actions")


@dataclass(frozen=True)
class IntegrationView:
    integration: ClientIntegration
    progress: int
    overall_status: OverallStatus
    overdue: bool
    active_blockers: tuple[Blocker, ...]

