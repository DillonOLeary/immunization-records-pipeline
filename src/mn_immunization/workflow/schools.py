"""The district's schools: whatever the registry lists.

The list is kept in the object store, so a registry that is down does not
change which schools a period covers. It only grows: a school the registry
stops listing stays, and its failures alert, rather than being skipped
without anyone knowing. (Delete the stored list to drop one for good.)
"""

from __future__ import annotations

import json
import logging
from dataclasses import asdict

from mn_immunization.workflow.layout import SCHOOLS
from mn_immunization.workflow.ports import (
    ObjectNotFoundError,
    ObjectStore,
    RegistryOpener,
    School,
)

logger = logging.getLogger(__name__)


def discover_schools(
    objects: ObjectStore, open_registry: RegistryOpener
) -> list[School]:
    """The registry's schools now, plus any stored before. If the registry
    cannot be asked, the stored list; with neither, the error propagates."""
    stored = stored_schools(objects)
    try:
        with open_registry() as registry:
            listed = registry.list_schools()
    except Exception as error:
        if not stored:
            raise
        logger.warning(
            "Could not list the registry's schools (%s); using the %d on file",
            type(error).__name__,
            len(stored),
        )
        return stored
    ids = {school.id for school in listed}
    dropped = [school for school in stored if school.id not in ids]
    if dropped:
        logger.warning(
            "The registry no longer lists: %s", ", ".join(s.name for s in dropped)
        )
    schools = sorted([*listed, *dropped], key=lambda school: school.name)
    if schools != stored:
        text = json.dumps([asdict(school) for school in schools], indent=2)
        objects.write_text(SCHOOLS, text, "application/json")
    return schools


def stored_schools(objects: ObjectStore) -> list[School]:
    """The schools on file; [] if none are."""
    try:
        text = objects.read_text(SCHOOLS)
    except ObjectNotFoundError:
        return []
    return [School(**school) for school in json.loads(text)]
