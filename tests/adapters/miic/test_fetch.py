"""AisrClient.fetch_latest_records: download and parse, at the AISR edge.

The source owns its file format. A school's results come back parsed,
with the raw file's hash and size for the ledger; a file the parser
rejects (what a MIIC format change looks like) raises, and the error
names a line and a field, never a value.
"""

import pytest
from minnesota_immunization_mock.sample_data import expected_ic_rows

from mn_immunization.adapters.miic.actions import AISRActionFailedError
from mn_immunization.adapters.miic.client import aisr_opener
from mn_immunization.adapters.miic.parsing import AisrParseError
from mn_immunization.records.ic_format import render_csv
from mn_immunization.workflow.ports import RosterNotSentError, School

SECRETS = {"miic-username": "test_user", "miic-password": "test_password"}


def open_registry(mock_aisr):
    return aisr_opener(
        SECRETS.__getitem__, mock_aisr.auth_url, mock_aisr.base_url, "mock-s3-host"
    )()


def test_fetch_returns_parsed_records_and_the_raw_file_shape(mock_aisr):
    with open_registry(mock_aisr) as source:
        fetched = source.fetch_latest_records("2542")

    assert render_csv(fetched.records).splitlines() == expected_ic_rows("2542")
    assert len(fetched.content_hash) == 64
    assert fetched.byte_size > 0


def test_a_changed_format_raises_a_parse_error(mock_aisr):
    mock_aisr.faults.malformed_results.add("2542")

    with open_registry(mock_aisr) as source, pytest.raises(AisrParseError):
        source.fetch_latest_records("2542")


def test_no_results_listed_raises(mock_aisr):
    mock_aisr.faults.no_results.add("2543")

    with open_registry(mock_aisr) as source, pytest.raises(AISRActionFailedError):
        source.fetch_latest_records("2543")


def test_the_opener_reads_credentials_once_per_run(mock_aisr):
    reads = []

    def secret(name):
        reads.append(name)
        return SECRETS[name]

    opener = aisr_opener(secret, mock_aisr.auth_url, mock_aisr.base_url, "mock-s3-host")
    for _ in range(3):
        with opener():
            pass

    assert reads == ["miic-username", "miic-password"]


def test_a_roster_goes_up_with_the_metadata_aisr_has_now(mock_aisr):
    # The fake refuses (403) metadata that differs from its record, as S3
    # did when a school's contact changed and a copy of it had not.
    mock_aisr.faults.school_fields["2542"] = {"contact": {"email": "new@example.test"}}

    with open_registry(mock_aisr) as registry:
        registry.submit_roster(School("2542", "FHMS"), "rows\n")

    assert mock_aisr.received_uploads == ["2542"]


@pytest.mark.parametrize(
    "fields",
    [
        {"contact": None},
        {"contact": {"email": ""}},
        {"classification": None},
        {"districtId": ""},
        {"id": 9999},
    ],
)
def test_an_incomplete_school_record_sends_nothing(mock_aisr, fields):
    # Caught before anything reaches MDH, as the one failure after which a
    # retry is safe.
    mock_aisr.faults.school_fields["2542"] = fields

    with open_registry(mock_aisr) as registry, pytest.raises(RosterNotSentError):
        registry.submit_roster(School("2542", "FHMS"), "rows\n")

    assert mock_aisr.received_uploads == []


def test_an_unreadable_school_record_sends_nothing(mock_aisr):
    mock_aisr.faults.school_status["2542"] = 403

    with open_registry(mock_aisr) as registry, pytest.raises(RosterNotSentError):
        registry.submit_roster(School("2542", "FHMS"), "rows\n")

    assert mock_aisr.received_uploads == []


def test_schools_are_listed_with_their_state_numbers(mock_aisr):
    mock_aisr.faults.school_fields["2543"] = {"allowBulkQuery": False}
    mock_aisr.faults.school_fields["2544"] = {"mdeSchoolId": "unexpected"}

    with open_registry(mock_aisr) as registry:
        schools = registry.list_schools()

    assert schools == [
        School("2542", "SCHOOL 2542", "052", "nurse@example.test"),
        School("2544", "SCHOOL 2544", "", "nurse@example.test"),  # no calendar
    ]


@pytest.mark.parametrize("schools", [[], ["2542"]])
def test_an_empty_or_unreadable_listing_is_an_error(mock_aisr, schools):
    mock_aisr.app.state.schools = schools
    mock_aisr.faults.school_fields["2542"] = {"name": None}

    with open_registry(mock_aisr) as registry, pytest.raises(AISRActionFailedError):
        registry.list_schools()
