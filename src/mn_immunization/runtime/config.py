"""The district's systems, bound to their adapters from Settings.

Only where they are is configured. Which schools there are, their upload
metadata, and their calendars come from AISR and Infinite Campus.
"""

from __future__ import annotations

from collections.abc import Callable

from mn_immunization.adapters.infinite_campus.client import IcSite, ic_opener
from mn_immunization.adapters.miic.client import aisr_opener
from mn_immunization.workflow.ports import District
from mn_immunization.workflow.settings import Settings


def district_from_settings(
    settings: Settings, secret: Callable[[str], str]
) -> District:
    return District(
        open_registry=aisr_opener(
            secret,
            auth_url=settings.aisr_auth_url,
            api_url=settings.aisr_api_url,
            upload_host=settings.aisr_upload_host,
        ),
        open_rosters=ic_opener(
            secret,
            IcSite(
                base_url=settings.ic_base_url,
                app_name=settings.ic_app_name,
                roster_filter=settings.ic_roster_filter,
                exclude_calendars=settings.ic_exclude_calendars,
            ),
        )
        if settings.ic_base_url
        else None,  # rosters are uploaded by hand
    )
