"""The district, bound to its adapters from Settings.

Only what AISR and Infinite Campus cannot say for themselves is configured:
where they are, and which IC calendar is which AISR school. Each school's
name in logs is its calendar code; its upload metadata is read from AISR
when its roster goes out.
"""

from __future__ import annotations

from collections.abc import Callable

from mn_immunization.adapters.infinite_campus.client import IcSite, ic_opener
from mn_immunization.adapters.miic.client import aisr_opener
from mn_immunization.workflow.ports import District, School
from mn_immunization.workflow.settings import Settings


def district_from_settings(
    settings: Settings, secret: Callable[[str], str]
) -> District:
    return District(
        schools=tuple(
            School(id=school_id, name=calendar or school_id)
            for school_id, calendar in settings.schools
        ),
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
            ),
            dict(settings.schools),
        )
        if settings.ic_base_url
        else None,  # rosters are uploaded by hand
    )
