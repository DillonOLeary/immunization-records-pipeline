"""End-to-end harness: the real job entrypoint, end to end, against fakes.

Every test here runs `job.main([...])`, which runs the real cycles, the
real decider and executors, the real AISR adapter (against the in-process
fake AISR), and the real GCS ledger and known-set code over one
shared FakeBucket. Only the edges are swapped, by handing `job.main` a
`build` that composes test services: the bucket, Secret Manager, and Drive.

Two guarantees ride along on every test that uses `world`:

- **No PHI leaves the data path.** Every log record (all loggers, DEBUG
  and up), everything printed, and every ledger object is scanned for
  each value in the fake AISR's CANARY_PHI. The master, diff, and Drive
  files legitimately hold records and are not scanned.
- Nothing reaches real GCP: there is no patching at all; the services
  simply contain no real cloud adapter.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest
from minnesota_immunization_mock.sample_data import CANARY_PHI

import mn_immunization.runtime.job as job
from mn_immunization.workflow import cycles
from mn_immunization.adapters.gcs.ledger import (
    GcsRunLedger,
    read_recent_runs,
    recent_months,
)
from mn_immunization.adapters.gcs.storage import GcsObjectStore
from mn_immunization.runtime.config import district_from_settings
from mn_immunization.workflow.layout import roster_path
from mn_immunization.workflow.services import Clock, Services
from mn_immunization.workflow.settings import Settings
from tests.conftest import MockAisr
from tests.fakes import FakeBucket, FakeDrive, FakeNotifier

BUCKET = "e2e-bucket"
SECRETS = {
    "miic-username": "test_user",
    "miic-password": "test_password",
    "drive-refresh-token": "fake-refresh",
    "drive-client-id": "fake-client",
    "drive-client-secret": "fake-secret",
    "infinite-campus-username": "ic_user",
    "infinite-campus-password": "ic_password",
}


@dataclass
class World:
    bucket: FakeBucket
    drive: FakeDrive
    aisr: MockAisr
    notifier: FakeNotifier
    working_hours: bool = True  # emails go only then; real time is not pinned
    setenv: Callable[[str, str], None]
    printed: list[str] = field(default_factory=list)
    last_run_id: str = ""

    def set_schools(self, school_ids: list[str], ic: bool = False) -> None:
        """The schools AISR lists. Puts a roster per school in the bucket;
        with `ic`, rosters are to be exported from the fake Infinite Campus."""
        for school_id in school_ids:
            self.bucket.write(roster_path(school_id), "roster rows\n")
        self.aisr.app.state.schools = list(school_ids)
        self.setenv("IC_BASE_URL", self.aisr.ic_url if ic else "")

    def run(self, cycle: str, capsys) -> tuple[int, dict]:
        """Run one cycle through the job entrypoint; returns (exit code,
        printed result)."""
        before = self.run_ids()
        code = job.main([cycle, "--trigger", "manual"], build=self.build)
        # The cycle's own run (a delivering one is followed by a notify run).
        (self.last_run_id,) = {
            run_id for run_id in self.run_ids() - before if run_id.startswith(cycle)
        }
        printed = capsys.readouterr().out.strip().splitlines()[-1]
        self.printed.append(printed)
        return code, json.loads(printed)

    def tick(self, capsys) -> int:
        """Run one tick; an idle tick starts no run, so this returns only
        the exit code (the printed result is in `printed`)."""
        before = self.run_ids()
        code = job.main(["tick", "--trigger", "scheduled"], build=self.build)
        if new := self.run_ids() - before:  # an idle tick writes nothing
            self.last_run_id = max(new)
        self.printed.append(capsys.readouterr().out.strip().splitlines()[-1])
        return code

    def build(self, settings: Settings) -> Services:
        """Test composition: the real GCS adapters over the shared fake
        bucket, the fake Drive, and the real settings binding and
        AISR adapter."""
        assert settings.data_bucket == self.bucket.name
        clock = Clock(now=lambda: datetime.now(UTC))
        return Services(
            settings=settings,
            clock=clock,
            new_ledger=lambda run_id: GcsRunLedger(self.bucket, run_id, now=clock.now),
            objects=GcsObjectStore(self.bucket),
            delivery=self.drive if settings.drive_folder_id else None,
            district=district_from_settings(settings, SECRETS.__getitem__),
            notifier=self.notifier if settings.drive_folder_id else None,
        )

    def run_ids(self) -> set[str]:
        """Ids of every run with events (ledger/YYYY/MM/<run_id>/...)."""
        return {
            name.split("/")[3]
            for name in self.bucket.objects
            if name.startswith("ledger/") and not name.startswith("ledger/claims/")
        }

    def latest_run_events(self) -> list[dict]:
        """Events of the run the last `run()` started, in order."""
        runs = read_recent_runs(
            self.bucket, recent_months(datetime.now(), 2), limit=None
        )
        return next(r["events"] for r in runs if r["run_id"] == self.last_run_id)

    def latest_event_types(self) -> list[str]:
        return [event["type"] for event in self.latest_run_events()]


@pytest.fixture
def world(monkeypatch, mock_aisr, caplog):
    """A fresh district with two schools, every edge faked. On teardown,
    asserts no canary PHI reached any log record, printed output, or
    ledger object."""
    caplog.set_level(logging.DEBUG)
    bucket = FakeBucket(BUCKET)
    drive = FakeDrive()

    monkeypatch.setenv("DATA_BUCKET", BUCKET)
    monkeypatch.setenv("DISTRICT_TIME_ZONE", "America/Chicago")
    monkeypatch.setenv("GOOGLE_DRIVE_FOLDER_ID", "e2e-folder")
    # A zero deadline: one staging probe per execution, then go ahead with
    # what is staged (the fake AISR stages at once). Tests of waiting set
    # it back.
    monkeypatch.setenv("POLL_DEADLINE_SECONDS", "0")
    for name in ("DIFF_SANITY_FRACTION", "QUERY_PERIOD_FORMAT", "TRIGGER"):
        monkeypatch.delenv(name, raising=False)

    monkeypatch.setenv("AISR_AUTH_URL", mock_aisr.auth_url)
    monkeypatch.setenv("AISR_API_URL", mock_aisr.base_url)
    monkeypatch.setenv("AISR_UPLOAD_HOST", "mock-s3-host")
    monkeypatch.setenv("IC_APP_NAME", "wstpaul")
    monkeypatch.setenv("IC_ROSTER_FILTER", "MIIC Oct 2023")
    monkeypatch.setenv("IC_EXCLUDE_CALENDARS", "VPK-PK")

    w = World(
        bucket=bucket,
        drive=drive,
        aisr=mock_aisr,
        notifier=FakeNotifier(),
        setenv=monkeypatch.setenv,
    )
    monkeypatch.setattr(cycles, "in_working_hours", lambda now: w.working_hours)
    w.set_schools(["2542", "2543"])
    yield w

    leaks = find_leaks(caplog.text, w.printed, bucket)
    assert not leaks, f"canary PHI leaked: {leaks[:10]}"


def find_leaks(
    log_text: str, printed: list[str], bucket: FakeBucket
) -> list[tuple[str, str]]:
    """(surface, value) for every canary PHI value found in the logs, the
    printed output, or any ledger object."""
    surfaces = {
        "logs": log_text,
        "printed": "\n".join(printed),
        "ledger": "\n".join(
            text for name, text in bucket.objects.items() if name.startswith("ledger/")
        ),
    }
    return sorted(
        (surface, value)
        for surface, text in surfaces.items()
        for value in CANARY_PHI
        if value in text
    )
