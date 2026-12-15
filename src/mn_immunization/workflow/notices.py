"""Notices: which emails the import queue calls for now. Pure: no I/O.

Delivered files wait in the import folder until someone imports them into
Infinite Campus and deletes them. From the files still there, what was
delivered, and what was already sent, this decides who hears what:

- `ready`: a delivery is waiting (to the importers);
- `reminder`: the oldest file has waited `reminder_days` business days
  (to the importers);
- `escalation`: it has waited `escalation_days`, and again every five
  business days after (to whoever the district escalates to);
- `cleared`: the folder is empty after an announced delivery (to the
  nurses), saying what Infinite Campus should now include.

Messages describe the records, never the person; carry file names, counts,
and dates, never PHI; and each goes once, keyed by the file it is about.
Business days are Monday to Friday (holidays are not known here), and
emails go only in working hours, so nothing lands at 3 AM or on a
weekend; anything due waits for the next tick inside them.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta

IMPORTERS = "importers"
ESCALATION = "escalation"
NURSES = "nurses"

SIGNATURE = "\n\nThis is an automated message from the immunization records pipeline."
ESCALATION_REPEAT_DAYS = 5


@dataclass(frozen=True)
class Notice:
    kind: str  # ready | reminder | escalation | cleared
    key: str  # what it is about: a delivery's stem or a file name
    audience: str  # a role; the notifier knows its addresses
    subject: str
    body: str
    also_to: tuple[str, ...] = ()  # addresses beyond the role's (nurses)


@dataclass(frozen=True)
class Waiting:
    name: str
    delivered: date
    rows: int  # 0 when the ledger does not say


def delivered_on(file_name: str) -> date | None:
    """Delivered files are named `YYYY-MM-DD_...`; None for anything else
    (files the pipeline did not make, which no notice is about)."""
    try:
        return datetime.strptime(file_name[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def stem(file_name: str) -> str:
    """One delivery's name: `2026-12-13_0318_new` for each of its parts."""
    return file_name.rsplit("_", 1)[0] if "-of-" in file_name else file_name


WORKING_HOURS = range(8, 18)  # 8:00 to 17:59, district time


def in_working_hours(local_now: datetime) -> bool:
    return local_now.weekday() < 5 and local_now.hour in WORKING_HOURS


def business_days_between(start: date, end: date) -> int:
    """Weekdays after `start`, up to and including `end`."""
    days, day = 0, start
    while day < end:
        day += timedelta(days=1)
        days += day.weekday() < 5
    return days


def due_notices(
    present: Iterable[str],
    delivered: Mapping[str, int],
    sent: set[tuple[str, str]],
    today: date,
    *,
    reminder_days: int,
    escalation_days: int,
    nurses: tuple[str, ...] = (),
) -> list[Notice]:
    """The notices to send now. `present` is what is in the folder,
    `delivered` each delivered file's row count (oldest first), `sent`
    the (kind, key) pairs already sent, `today` the district's date."""
    waiting = sorted(
        (
            Waiting(name, day, delivered.get(name, 0))
            for name in present
            if (day := delivered_on(name)) is not None
        ),
        key=lambda file: (file.delivered, file.name),
    )
    if not waiting:
        return _cleared(delivered, sent, nurses)

    notices = []
    oldest = waiting[0]
    age = business_days_between(oldest.delivered, today)
    if age >= escalation_days:
        round_ = (age - escalation_days) // ESCALATION_REPEAT_DAYS
        key = f"{oldest.name}#{round_}"
        if ("escalation", key) not in sent:
            notices.append(_escalation(key, waiting, today, sent))
    if age >= reminder_days and ("reminder", oldest.name) not in sent:
        notices.append(_reminder(oldest.name, waiting, today))
    for delivery in sorted({stem(file.name) for file in waiting}):
        files = [file for file in waiting if stem(file.name) == delivery]
        fresh = business_days_between(files[0].delivered, today) < reminder_days
        if fresh and ("ready", delivery) not in sent:
            notices.append(_ready(delivery, waiting))
    return notices


def _listing(waiting: list[Waiting], today: date | None = None) -> str:
    lines = []
    for file in waiting:
        rows = f", {file.rows} records" if file.rows else ""
        age = (
            f", {business_days_between(file.delivered, today)} business days"
            if today
            else ""
        )
        lines.append(f"  - {file.name}{rows}{age}")
    return "\n".join(lines)


def _count(waiting: list[Waiting]) -> str:
    files = f"{len(waiting)} file{'s' if len(waiting) != 1 else ''}"
    rows = sum(file.rows for file in waiting)
    return f"{files}, {rows} records" if rows else files


IMPORT_STEPS = (
    "Please import each file into Infinite Campus and delete it from the folder "
    "once its import has finished; deleting it is how the system knows it's done."
)


def _ready(delivery: str, waiting: list[Waiting]) -> Notice:
    return Notice(
        kind="ready",
        key=delivery,
        audience=IMPORTERS,
        subject="New immunization records ready to import",
        body=(
            "Hi,\n\nNew immunization records from MIIC are in the Drive import "
            f"folder ({_count(waiting)}):\n\n{_listing(waiting)}\n\n"
            f"{IMPORT_STEPS}\n\nThanks!{SIGNATURE}"
        ),
    )


def _reminder(key: str, waiting: list[Waiting], today: date) -> Notice:
    return Notice(
        kind="reminder",
        key=key,
        audience=IMPORTERS,
        subject="Reminder: immunization records waiting to import",
        body=(
            "Hi,\n\nA quick reminder: these immunization records are still in the "
            f"Drive import folder ({_count(waiting)}):\n\n"
            f"{_listing(waiting, today)}\n\n{IMPORT_STEPS} Nurses see them in "
            f"Infinite Campus once they're imported.\n\nThank you!{SIGNATURE}"
        ),
    )


def _escalation(
    key: str, waiting: list[Waiting], today: date, sent: set[tuple[str, str]]
) -> Notice:
    oldest = waiting[0]
    age = business_days_between(oldest.delivered, today)
    reminded = ("reminder", oldest.name) in sent
    return Notice(
        kind="escalation",
        key=key,
        audience=ESCALATION,
        subject=f"Immunization records waiting {age} business days to import",
        body=(
            f"The import folder has had files waiting since "
            f"{oldest.delivered:%b} {oldest.delivered.day} ({_count(waiting)}):\n\n"
            f"{_listing(waiting, today)}\n\nThe importers were told when each "
            f"arrived{' and reminded' if reminded else ''}. Until these are "
            "imported, nurses don't see these records in Infinite Campus. "
            "Consider checking in with the importer, or with the district's "
            "health services lead.\n\nThis repeats every week until the folder "
            f"is clear.{SIGNATURE}"
        ),
    )


def _cleared(
    delivered: Mapping[str, int], sent: set[tuple[str, str]], nurses: tuple[str, ...]
) -> list[Notice]:
    """Only for a delivery someone was told about: a folder that was
    already empty when notices began says nothing."""
    dated = [name for name in delivered if delivered_on(name) is not None]
    if not dated:
        return []
    newest = max(dated, key=lambda name: (delivered_on(name), name))
    delivery = stem(newest)
    told = {key.split("#", 1)[0] for kind, key in sent if kind != "cleared"}
    announced = delivery in told or any(stem(key) == delivery for key in told)
    if not announced or ("cleared", delivery) in sent:
        return []
    day = delivered_on(newest)
    assert day is not None
    as_of = f"{day:%B} {day.day}, {day.year}"
    return [
        Notice(
            kind="cleared",
            key=delivery,
            audience=NURSES,
            subject="Immunization records in Infinite Campus are up to date",
            body=(
                "Hi,\n\nThe immunization import folder has been cleared, so "
                "Infinite Campus should now include immunization records from "
                f"MIIC as of {as_of}. If a student's record looks out of date, "
                f"reply to this email.{SIGNATURE}"
            ),
            also_to=nurses,
        )
    ]
