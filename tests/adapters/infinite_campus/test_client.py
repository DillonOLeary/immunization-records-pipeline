"""The Infinite Campus roster export, against the fake IC.

The fake mirrors what made the real flow tricky (the XSRF form field,
the device confirmation page, calendar names with a school-year prefix,
the form-POST export), so these exercise the same requests production
makes.
"""

import pytest
from minnesota_immunization_mock.sample_data import roster_csv

from mn_immunization.adapters.infinite_campus.client import (
    IcError,
    IcLoginError,
    IcSite,
    ic_opener,
    ic_session,
)
from mn_immunization.records.roster import RosterFormatError, merge_rosters, roster_rows
from mn_immunization.workflow.ports import School

FHMS = School("2542", "Friendly Hills", "052")
GEMS = School("2543", "Garlough", "817")
PILOT_KNOB = School("2544", "Pilot Knob", "820")


def site(mock_aisr, roster_filter="MIIC Oct 2023", exclude=("VPK-PK",)) -> IcSite:
    return IcSite(
        base_url=mock_aisr.ic_url,
        app_name="wstpaul",
        roster_filter=roster_filter,
        exclude_calendars=exclude,
    )


def session(mock_aisr, password="ic_password", **kwargs):
    return ic_session(site(mock_aisr, **kwargs), "ic_user", password)


def test_a_school_roster_comes_back_in_the_miic_layout(mock_aisr):
    with session(mock_aisr) as ic:
        roster = ic.export_roster(FHMS)

    assert roster == roster_csv("2542")
    assert roster_rows(roster) == 3
    assert mock_aisr.ic.exports == ["26-27FHMS"]


def test_the_device_is_never_registered(mock_aisr):
    # Trusting a device is the account owner's decision; every login
    # continues past the confirmation page for this session only.
    with session(mock_aisr) as ic:
        ic.export_roster(GEMS)

    assert mock_aisr.ic.devices_registered == 0


def test_an_excluded_calendar_stays_out_of_its_schools_roster(mock_aisr):
    # VPK-PK excludes only 26-27VPK-PK, not 26-27PK beside it.
    with session(mock_aisr) as ic:
        ic.export_roster(PILOT_KNOB)

    assert mock_aisr.ic.exports == ["26-27PK"]


def test_by_default_every_active_calendar_is_included(mock_aisr):
    with session(mock_aisr, exclude=()) as ic:
        roster = ic.export_roster(PILOT_KNOB)
        ic.export_roster(FHMS)  # 25-26FHMS is not active

    assert mock_aisr.ic.exports == ["26-27PK", "26-27VPK-PK", "26-27FHMS"]
    assert roster_rows(roster) > roster_rows(roster_csv("2544"))


def test_an_exclusion_that_matches_nothing_is_an_error(mock_aisr):
    with pytest.raises(IcError), session(mock_aisr, exclude=("VPK",)):
        pass


def test_merged_rosters_keep_each_student_once():
    merged = merge_rosters(["a|b\n1|x\n2|y\n", "a|b\n2|y\n3|z\n"])
    assert merged == "a|b\n1|x\n2|y\n3|z\n"
    with pytest.raises(RosterFormatError):
        merge_rosters(["a|b\n1|x\n", "a|c\n1|x\n"])


def test_wrong_credentials_fail_at_login(mock_aisr):
    with pytest.raises(IcLoginError), session(mock_aisr, password="wrong"):
        pass


def test_a_school_without_a_calendar_or_a_missing_filter_is_an_error(mock_aisr):
    with session(mock_aisr) as ic, pytest.raises(IcError) as caught:
        ic.export_roster(School("9999", "Nowhere", "000"))
    assert str(caught.value) == "school 9999: no calendar for its state number"

    with session(mock_aisr, roster_filter="Gone") as ic, pytest.raises(IcError):
        ic.export_roster(FHMS)


def test_a_failed_export_carries_the_status_never_the_body(mock_aisr):
    mock_aisr.ic.faults.export_status["26-27GEMS"] = 500

    with session(mock_aisr) as ic, pytest.raises(IcError) as caught:
        ic.export_roster(GEMS)

    assert caught.value.status_code == 500
    assert str(caught.value) == "HTTP 500 exporting the roster for school 2543"


def test_the_opener_reads_credentials_once(mock_aisr):
    reads = []

    def secret(name):
        reads.append(name)
        return {
            "infinite-campus-username": "ic_user",
            "infinite-campus-password": "ic_password",
        }[name]

    opener = ic_opener(secret, site(mock_aisr))
    for _ in range(2):
        with opener():
            pass

    assert reads == ["infinite-campus-username", "infinite-campus-password"]
