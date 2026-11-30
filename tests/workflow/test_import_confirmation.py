"""ImportConfirmed detection: delete-as-ack against the Drive folder.

The Drive protocol is that staff delete a delivered file after importing
it. `record_import_confirmations` reads the ledger for Delivered files,
lists the folder, and records ImportConfirmed for the ones now gone.
Everything is best-effort: a listing failure must never sink the run.
"""

from datetime import UTC, datetime

from mn_immunization.workflow.steps import delivery
from tests.fakes import (
    FakeClock,
    FakeDrive,
    InMemoryRunLedger,
    make_run_context,
)


def delivered_event(file_name: str, run_id: str, seq: int = 1) -> dict:
    return {
        "run_id": run_id,
        "seq": seq,
        "type": "Delivered",
        "at": "2026-07-23T02:15:00",
        "data": {"file_name": file_name, "target": "drive", "remote_id": "x"},
    }


def confirmed_event(file_name: str, run_id: str, seq: int = 2) -> dict:
    return {
        "run_id": run_id,
        "seq": seq,
        "type": "ImportConfirmed",
        "at": "2026-07-24T02:15:00",
        "data": {"file_name": file_name, "how": "deleted from Drive"},
    }


def make_ctx(ledger_payloads: list[dict], tmp_path):
    return make_run_context(tmp_path, ledger=InMemoryRunLedger(history=ledger_payloads))


def stub_folder(ctx, present: set[str]) -> None:
    """The files still sitting in the Drive folder."""
    ctx.delivery.files = dict.fromkeys(present, "")


def test_absent_delivered_file_is_confirmed(tmp_path):
    ctx = make_ctx(
        [delivered_event("2026-07-23_new_vaccinations.csv", "run-a")], tmp_path
    )
    stub_folder(ctx, present=set())  # staff deleted it

    delivery.record_import_confirmations(ctx)

    assert ctx.ledger.event_types() == ["ImportConfirmed"]
    assert ctx.ledger.events[0]["data"] == {
        "file_name": "2026-07-23_new_vaccinations.csv",
        "how": "deleted from Drive",
    }


def test_present_delivered_file_is_not_confirmed(tmp_path):
    name = "2026-07-23_new_vaccinations.csv"
    ctx = make_ctx([delivered_event(name, "run-a")], tmp_path)
    stub_folder(ctx, present={name})  # still awaiting import

    delivery.record_import_confirmations(ctx)

    assert ctx.ledger.event_types() == []


def test_already_confirmed_file_is_not_confirmed_again(tmp_path):
    name = "2026-07-23_new_vaccinations.csv"
    ctx = make_ctx(
        [delivered_event(name, "run-a"), confirmed_event(name, "run-b")], tmp_path
    )
    stub_folder(ctx, present=set())

    delivery.record_import_confirmations(ctx)

    assert ctx.ledger.event_types() == []


def test_overdue_files_are_read_from_the_folder_not_the_ledger(tmp_path, caplog):
    # The ledger is empty: a file delivered months ago has aged out of the
    # recent runs, and must still be reported.
    clock = FakeClock(datetime(2026, 11, 30, 8, 9, tzinfo=UTC)).as_clock()
    ctx = make_run_context(tmp_path, clock=clock)
    stub_folder(
        ctx,
        present={
            "2026-11-23_0323_new_01-of-01.csv",  # 7 days: overdue
            "2026-11-24_0323_new_01-of-01.csv",  # 6 days: not yet
            "2026-08-01_0321_new_01-of-01.csv",
            "notes.csv",  # no date: not a delivery
        },
    )

    with caplog.at_level("WARNING"):
        overdue = delivery.overdue_files(ctx)

    assert list(overdue.items()) == [
        ("2026-08-01_0321_new_01-of-01.csv", 121),
        ("2026-11-23_0323_new_01-of-01.csv", 7),
    ]
    assert any("awaiting import" in r.message for r in caplog.records)


def test_listing_failure_is_swallowed(tmp_path):
    ctx = make_ctx(
        [delivered_event("2026-07-23_new_vaccinations.csv", "run-a")], tmp_path
    )

    ctx.delivery = FakeDrive(list_error=ConnectionError("drive down"))

    delivery.record_import_confirmations(ctx)  # must not raise

    assert ctx.ledger.event_types() == []


def test_no_folder_configured_is_a_noop(tmp_path):
    ctx = make_ctx(
        [delivered_event("2026-07-23_new_vaccinations.csv", "run-a")], tmp_path
    )
    ctx.delivery = None

    delivery.record_import_confirmations(ctx)

    assert ctx.ledger.event_types() == []
