"""due_notices: which import-queue emails go out, and only once."""

import string
from datetime import date, datetime

from mn_immunization.workflow.notices import (
    business_days_between,
    due_notices,
    in_working_hours,
)

FRI, MON, TUE, WED = (
    date(2026, 12, 11),
    date(2026, 12, 14),
    date(2026, 12, 15),
    date(2026, 12, 16),
)
FILE = "2026-12-11_0318_new_01-of-02.csv"
PART2 = "2026-12-11_0318_new_02-of-02.csv"
STEM = "2026-12-11_0318_new"


def due(present, today, sent=(), delivered=None, nurses=()):
    delivered = {FILE: 700, PART2: 96} if delivered is None else delivered
    notices = due_notices(
        present,
        delivered,
        set(sent),
        today,
        reminder_days=2,
        escalation_days=5,
        nurses=nurses,
    )
    return [(n.kind, n.key, n.audience) for n in notices], notices


def test_business_days_skip_weekends():
    assert business_days_between(FRI, MON) == 1
    assert business_days_between(FRI, TUE) == 2
    assert business_days_between(FRI, FRI) == 0
    assert business_days_between(FRI, date(2026, 12, 18)) == 5


def test_a_new_delivery_is_announced_once_for_all_its_parts():
    kinds, notices = due([FILE, PART2], FRI)
    assert kinds == [("ready", STEM, "importers")]
    assert "2 files, 796 records" in notices[0].body
    assert due([FILE, PART2], FRI, sent=[("ready", STEM)])[0] == []


def test_a_reminder_after_two_business_days_not_over_the_weekend():
    sent = [("ready", STEM)]
    assert due([FILE], MON, sent)[0] == []
    assert due([FILE], TUE, sent)[0] == [("reminder", FILE, "importers")]
    assert due([FILE], WED, [*sent, ("reminder", FILE)])[0] == []


def test_escalation_after_five_business_days_and_weekly_after():
    sent = {("ready", STEM), ("reminder", FILE)}
    week = date(2026, 12, 18)
    kinds, notices = due([FILE], week, sent)
    assert kinds == [("escalation", f"{FILE}#0", "escalation")]
    assert "reminded" in notices[0].body
    sent.add(("escalation", f"{FILE}#0"))
    assert due([FILE], date(2026, 12, 24), sent)[0] == []
    assert due([FILE], date(2026, 12, 25), sent)[0] == [
        ("escalation", f"{FILE}#1", "escalation")
    ]


def test_a_file_already_old_gets_the_reminder_not_a_ready():
    assert due([FILE], WED)[0] == [("reminder", FILE, "importers")]


def test_cleared_goes_to_the_nurses_once_after_an_announced_delivery():
    kinds, notices = due([], TUE, [("ready", STEM)], nurses=("n@school.test",))
    assert kinds == [("cleared", STEM, "nurses")]
    assert notices[0].also_to == ("n@school.test",)
    assert "as of December 11, 2026" in notices[0].body
    assert due([], TUE, [("ready", STEM), ("cleared", STEM)])[0] == []


def test_an_empty_folder_nobody_was_told_about_says_nothing():
    assert due([], TUE)[0] == []
    assert due([], TUE, delivered={})[0] == []


def test_files_the_pipeline_did_not_make_are_ignored():
    assert due(["notes.csv"], TUE)[0] == []


def test_no_message_carries_anything_but_names_counts_and_dates():
    _, notices = due([FILE], date(2026, 12, 18))
    for notice in notices:
        allowed = set("0123456789 \n,.:;'!-_()#") | set(string.ascii_letters)
        assert set(notice.body) <= allowed


def test_emails_go_only_on_weekday_working_hours():
    assert in_working_hours(datetime(2026, 12, 14, 9, 17))  # Monday
    assert in_working_hours(datetime(2026, 12, 14, 17, 59))
    assert not in_working_hours(datetime(2026, 12, 14, 3, 21))  # delivery tick
    assert not in_working_hours(datetime(2026, 12, 14, 18, 17))
    assert not in_working_hours(datetime(2026, 12, 12, 12, 0))  # Saturday
