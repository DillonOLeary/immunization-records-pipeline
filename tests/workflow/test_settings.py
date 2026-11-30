"""Settings.from_env: every environment variable, parsed once, loudly."""

from dataclasses import replace
from zoneinfo import ZoneInfo

import pytest

from mn_immunization.workflow.settings import Settings, SettingsError

CHICAGO = ZoneInfo("America/Chicago")
BASE = {
    "DATA_BUCKET": "b",
    "DISTRICT_TIME_ZONE": "America/Chicago",
    "SCHOOLS": "2542,887",
    "AISR_AUTH_URL": "https://auth.test",
    "AISR_API_URL": "https://api.test",
    "AISR_UPLOAD_HOST": "s3.test",
}
IC = {
    "SCHOOLS": "2542=FHMS, 887=GEMS",
    "IC_BASE_URL": "https://ic.test/campus",
    "IC_APP_NAME": "app",
    "IC_ROSTER_FILTER": "MIIC",
}
REQUIRED = Settings(
    data_bucket="b",
    time_zone=CHICAGO,
    schools=(("2542", ""), ("887", "")),
    aisr_auth_url="https://auth.test",
    aisr_api_url="https://api.test",
    aisr_upload_host="s3.test",
)


def test_defaults_need_only_the_required_variables():
    settings = Settings.from_env(BASE)
    assert settings == REQUIRED
    assert settings.brake_fraction == 0.2
    assert settings.drive_folder_id is None


def test_every_variable_is_read():
    env = {
        **BASE,
        "GCP_PROJECT": "p",
        "GOOGLE_DRIVE_FOLDER_ID": "f",
        "POLL_DEADLINE_SECONDS": "600",
        "DIFF_SANITY_FRACTION": "0.5",
        "QUERY_PERIOD_FORMAT": "%G-W%V",
        "IMPORT_REMINDER_DAYS": "3",
        "DELIVERY_FILE_ROWS": "500",
    }
    assert Settings.from_env(env) == replace(
        REQUIRED,
        gcp_project="p",
        drive_folder_id="f",
        poll_deadline_seconds=600,
        brake_fraction=0.5,
        query_period_format="%G-W%V",
        import_reminder_days=3,
        delivery_file_rows=500,
    )


def test_infinite_campus_needs_a_calendar_per_school():
    settings = Settings.from_env({**BASE, **IC})
    assert settings.schools == (("2542", "FHMS"), ("887", "GEMS"))
    assert settings.ic_base_url == "https://ic.test/campus"
    assert (settings.ic_app_name, settings.ic_roster_filter) == ("app", "MIIC")


def test_the_brake_can_be_turned_off():
    env = {**BASE, "DIFF_SANITY_FRACTION": "off"}
    assert Settings.from_env(env).brake_fraction is None


def test_empty_optional_values_mean_unset():
    env = {**BASE, "GOOGLE_DRIVE_FOLDER_ID": "", "GCP_PROJECT": ""}
    settings = Settings.from_env(env)
    assert (settings.drive_folder_id, settings.gcp_project) == (None, None)


@pytest.mark.parametrize(
    ("env", "variable"),
    [
        ({**BASE, "DATA_BUCKET": ""}, "DATA_BUCKET"),
        ({**BASE, "DISTRICT_TIME_ZONE": ""}, "DISTRICT_TIME_ZONE"),
        ({**BASE, "SCHOOLS": ""}, "SCHOOLS"),
        ({**BASE, "SCHOOLS": "2542,"}, "SCHOOLS"),
        ({**BASE, "SCHOOLS": "FHMS=2542"}, "SCHOOLS"),
        ({**BASE, "SCHOOLS": "2542,2542"}, "SCHOOLS"),
        ({**BASE, **IC, "SCHOOLS": "2542=FHMS,887"}, "SCHOOLS"),
        ({**BASE, **IC, "SCHOOLS": "2542=FHMS,887=FHMS"}, "SCHOOLS"),
        ({**BASE, **IC, "IC_APP_NAME": ""}, "IC_APP_NAME"),
        ({**BASE, **IC, "IC_ROSTER_FILTER": ""}, "IC_ROSTER_FILTER"),
        ({**BASE, "AISR_AUTH_URL": ""}, "AISR_AUTH_URL"),
        ({**BASE, "AISR_API_URL": ""}, "AISR_API_URL"),
        ({**BASE, "AISR_UPLOAD_HOST": ""}, "AISR_UPLOAD_HOST"),
        ({**BASE, "DISTRICT_TIME_ZONE": "Mars/Olympus_Mons"}, "DISTRICT_TIME_ZONE"),
        (
            {**BASE, "POLL_DEADLINE_SECONDS": "soon"},
            "POLL_DEADLINE_SECONDS",
        ),
        (
            {**BASE, "DELIVERY_FILE_ROWS": "0"},
            "DELIVERY_FILE_ROWS",
        ),
        ({**BASE, "DIFF_SANITY_FRACTION": "lots"}, "DIFF_SANITY_FRACTION"),
        ({**BASE, "DIFF_SANITY_FRACTION": "-1"}, "DIFF_SANITY_FRACTION"),
    ],
)
def test_bad_values_fail_naming_the_variable(env, variable):
    with pytest.raises(SettingsError) as caught:
        Settings.from_env(env)
    assert caught.value.variable == variable
