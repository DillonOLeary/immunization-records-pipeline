"""The composition root: the one place adapters are constructed.

Everything district-specific and everything that touches GCP, Drive, or
AISR is wired here from Settings; the workflow receives the result as ports
(`workflow.services.Services`) and never names an implementation.
`tests/test_architecture.py` holds the line.
"""

from __future__ import annotations

from datetime import UTC, datetime

from mn_immunization.adapters.drive.delivery import GoogleDriveDelivery
from mn_immunization.adapters.gcs.ledger import GcsRunLedger
from mn_immunization.adapters.gcs.secrets import secret_reader
from mn_immunization.adapters.gcs.storage import GcsObjectStore, get_storage_client
from mn_immunization.adapters.gmail.notifier import GmailNotifier
from mn_immunization.runtime.config import district_from_settings
from mn_immunization.workflow.services import Clock, Services
from mn_immunization.workflow.settings import Settings

SYSTEM_CLOCK = Clock(now=lambda: datetime.now(UTC))


def build_services(settings: Settings, clock: Clock = SYSTEM_CLOCK) -> Services:
    """Production wiring for one district: its bucket, its secrets, its
    Drive folder, AISR, and IC. Nothing connects until it is used."""
    bucket = get_storage_client().bucket(settings.data_bucket)
    secret = secret_reader(settings.gcp_project)
    folder = settings.drive_folder_id
    return Services(
        settings=settings,
        clock=clock,
        new_ledger=lambda run_id: GcsRunLedger(bucket, run_id, now=clock.now),
        objects=GcsObjectStore(bucket),
        delivery=GoogleDriveDelivery(folder, secret) if folder else None,
        district=district_from_settings(settings, secret),
        # The Drive folder's account sends; who to is a secret, read per send.
        notifier=GmailNotifier(secret) if folder else None,
    )
