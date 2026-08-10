"""Run one store-to-ULTY synchronization cycle."""

from __future__ import annotations

from dataclasses import asdict
import json
import logging
import sys

from dotenv import load_dotenv

from src.ulty_integration.adapters import StoreApi, UltyApi
from src.ulty_integration.config import Settings
from src.ulty_integration.http import ApiError, JsonApiClient
from src.ulty_integration.service import SyncService
from src.ulty_integration.state import SyncState


def main() -> int:
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        settings = Settings.from_env()
        store_client = JsonApiClient(
            settings.store_base_url,
            Settings.auth_headers(settings.store_api_key, settings.store_auth_header),
            settings.timeout_seconds,
            settings.max_retries,
        )
        ulty_client = JsonApiClient(
            settings.ulty_base_url,
            Settings.auth_headers(settings.ulty_api_key, settings.ulty_auth_header),
            settings.timeout_seconds,
            settings.max_retries,
        )
        service = SyncService(
            StoreApi(store_client, settings.products_path, settings.inventory_path),
            UltyApi(ulty_client, settings.ulty_products_path, settings.ulty_stock_path),
            SyncState(settings.state_database),
            clamp_negative_stock=settings.clamp_negative_stock,
            dry_run=settings.dry_run,
        )
        summary = service.run()
        output = asdict(summary)
        output["issue_counts"] = summary.issue_counts()
        print(json.dumps(output, default=str, indent=2))
        return 0 if summary.successful else 1
    except (ValueError, ApiError) as exc:
        logging.error("Synchronization aborted: %s", exc)
        return 2


if __name__ == "__main__":
    sys.exit(main())
