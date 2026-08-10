from __future__ import annotations

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class DashboardSettings:
    database_path: str = "data/ulty_sync.db"
    api_key: str = "dashboard-demo-key"

    @classmethod
    def from_env(cls) -> "DashboardSettings":
        return cls(
            database_path=os.getenv("ULTY_STATE_DATABASE", cls.database_path),
            api_key=os.getenv("ULTY_DASHBOARD_API_KEY", cls.api_key),
        )
