"""Settings: every environment variable the pipeline reads, parsed once.

`Settings.from_env` is called by the job entrypoint and nowhere else; the
pipeline receives the result. A missing or malformed value fails at
startup with the variable's name, before any run begins, instead of
deep inside a cycle (or, worse, after a roster went out).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class SettingsError(ValueError):
    """An environment variable is missing or malformed. Carries the
    variable's name and what is wrong with it, never its value."""

    def __init__(self, variable: str, problem: str):
        super().__init__(f"{variable} {problem}")
        self.variable = variable
        self.problem = problem


def _int(env: Mapping[str, str], name: str, default: int, minimum: int = 0) -> int:
    raw = env.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise SettingsError(name, "must be an integer") from None
    if value < minimum:
        raise SettingsError(name, f"must be at least {minimum}")
    return value


def _brake(env: Mapping[str, str]) -> float | None:
    raw = env.get("DIFF_SANITY_FRACTION", "0.2")
    if raw == "off":
        return None
    try:
        value = float(raw)
    except ValueError:
        raise SettingsError(
            "DIFF_SANITY_FRACTION", "must be a number or 'off'"
        ) from None
    if value <= 0:
        raise SettingsError("DIFF_SANITY_FRACTION", "must be positive (or 'off')")
    return value


def _zone(env: Mapping[str, str]) -> ZoneInfo:
    name = env.get("DISTRICT_TIME_ZONE")
    if not name:
        # No code default: the zone decides which month's rosters go out.
        raise SettingsError("DISTRICT_TIME_ZONE", "is not set")
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise SettingsError("DISTRICT_TIME_ZONE", "is not a known time zone") from None


def _required(env: Mapping[str, str], name: str) -> str:
    # No code defaults for the registry's addresses: nothing can reach
    # MIIC (and email every nurse) that wasn't told to.
    value = env.get(name)
    if not value:
        raise SettingsError(name, "is not set")
    return value


def _names(env: Mapping[str, str], name: str) -> tuple[str, ...]:
    """A comma-separated list; empty or unset is none."""
    items = (item.strip() for item in env.get(name, "").split(","))
    return tuple(item for item in items if item)


@dataclass(frozen=True)
class Settings:
    data_bucket: str  # DATA_BUCKET: the district's one bucket
    time_zone: ZoneInfo  # DISTRICT_TIME_ZONE: periods and dates are local
    gcp_project: str | None = None  # GCP_PROJECT; None: from ADC
    drive_folder_id: str | None = None  # GOOGLE_DRIVE_FOLDER_ID; None: no delivery
    # POLL_DEADLINE_SECONDS: how long after a period opens ticks wait for
    # every school's results before going ahead with the ones staged.
    poll_deadline_seconds: int = 72000
    brake_fraction: float | None = 0.2  # DIFF_SANITY_FRACTION; "off" -> None
    query_period_format: str = "%Y-%m"  # QUERY_PERIOD_FORMAT
    import_reminder_days: int = 7  # IMPORT_REMINDER_DAYS
    delivery_file_rows: int = 25000  # DELIVERY_FILE_ROWS: rows per Drive file
    # Business days a delivered file waits before a reminder to the
    # importers, and before an escalation (NOTIFY_*_DAYS).
    notify_reminder_days: int = 2
    notify_escalation_days: int = 5
    aisr_auth_url: str = ""  # AISR_AUTH_URL: AISR's login (Keycloak)
    aisr_api_url: str = ""  # AISR_API_URL
    aisr_upload_host: str = ""  # AISR_UPLOAD_HOST: MDH's ingest bucket
    ic_base_url: str = ""  # IC_BASE_URL; empty: rosters are uploaded by hand
    ic_app_name: str = ""  # IC_APP_NAME: the district's IC login app
    ic_roster_filter: str = ""  # IC_ROSTER_FILTER: the saved ad hoc filter
    # IC_EXCLUDE_CALENDARS: codes (no school year) whose students stay out
    ic_exclude_calendars: tuple[str, ...] = ()

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> Settings:
        bucket = env.get("DATA_BUCKET")
        if not bucket:
            raise SettingsError("DATA_BUCKET", "is not set")
        ic = bool(env.get("IC_BASE_URL"))
        return cls(
            data_bucket=bucket,
            time_zone=_zone(env),
            gcp_project=env.get("GCP_PROJECT") or None,
            drive_folder_id=env.get("GOOGLE_DRIVE_FOLDER_ID") or None,
            poll_deadline_seconds=_int(env, "POLL_DEADLINE_SECONDS", 72000),
            brake_fraction=_brake(env),
            query_period_format=env.get("QUERY_PERIOD_FORMAT") or "%Y-%m",
            import_reminder_days=_int(env, "IMPORT_REMINDER_DAYS", 7),
            delivery_file_rows=_int(env, "DELIVERY_FILE_ROWS", 25000, minimum=1),
            notify_reminder_days=_int(env, "NOTIFY_REMINDER_DAYS", 2, minimum=1),
            notify_escalation_days=_int(env, "NOTIFY_ESCALATION_DAYS", 5, minimum=1),
            aisr_auth_url=_required(env, "AISR_AUTH_URL"),
            aisr_api_url=_required(env, "AISR_API_URL"),
            aisr_upload_host=_required(env, "AISR_UPLOAD_HOST"),
            ic_base_url=env.get("IC_BASE_URL", ""),
            ic_app_name=_required(env, "IC_APP_NAME") if ic else "",
            ic_roster_filter=_required(env, "IC_ROSTER_FILTER") if ic else "",
            ic_exclude_calendars=_names(env, "IC_EXCLUDE_CALENDARS"),
        )
