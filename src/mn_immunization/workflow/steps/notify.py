"""Notify: send the emails the import queue calls for (`notices.py`
decides which), and record each in the ledger so it goes once.

Best-effort throughout: a folder that can't be listed or an email that
can't be sent is logged by class and tried again next time; it never
fails a run. A notice whose audience has no addresses is not sent and not
recorded, so it goes out once recipients are configured.
"""

from __future__ import annotations

import logging
from datetime import date

from mn_immunization.workflow.history import History
from mn_immunization.workflow.notices import Notice, due_notices
from mn_immunization.workflow.ports import Delivery, Notifier, School
from mn_immunization.workflow.settings import Settings

logger = logging.getLogger(__name__)


def notices_due(
    delivery: Delivery,
    history: History,
    schools: list[School],
    settings: Settings,
    today: date,
) -> list[Notice]:
    """Read-only: what the folder and the ledger call for now."""
    nurses = tuple(dict.fromkeys(s.contact for s in schools if s.contact))
    return due_notices(
        delivery.list_filenames(),
        history.delivered_rows(),
        history.notices_sent(),
        today,
        reminder_days=settings.notify_reminder_days,
        escalation_days=settings.notify_escalation_days,
        nurses=nurses,
    )


def send(notifier: Notifier, notice: Notice) -> bool:
    """Send one notice; True if it went. The caller records it."""
    try:
        went = notifier.send(
            notice.audience, notice.subject, notice.body, notice.also_to
        )
    except Exception as error:
        logger.warning(
            "Could not send the %s notice (%s); trying again next time",
            notice.kind,
            type(error).__name__,
        )
        return False
    if not went:
        logger.info(
            "No %s configured; the %s notice was not sent",
            notice.audience,
            notice.kind,
        )
        return False
    logger.info("Sent the %s notice to the %s", notice.kind, notice.audience)
    return True
