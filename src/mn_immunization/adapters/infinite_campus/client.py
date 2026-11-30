"""Infinite Campus: the workflow's RosterSource, through the staff web app.

IC offers no API for ad hoc exports (OneRoster is read-only and knows
nothing of the district's roster filter), so this makes the same plain
HTTP requests the Data Export wizard makes:

1. Log in: GET `<app>.jsp` for the XSRF cookie, then POST `verify.jsp`. IC
   then shows a User Device Confirmation page for an unrecognized device;
   it is continued *without* recognizing the device. Each login emails
   the account owner, and trusting a device is a human's decision.
2. Find the district's saved roster filter by name, and each school's
   calendars by its state school number: every active one, less the
   excluded codes ("VPK-PK" excludes "26-27VPK-PK"; the school-year prefix
   rolls over by itself).
3. Export: a form POST to the delimited extract for each calendar,
   pipe-delimited with a header. The filter is built to produce MIIC's
   bulk-query layout.

Read-only: nothing here changes anything in IC. Errors say what was
attempted and carry an HTTP status, never a response body.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from urllib.parse import urljoin
from xml.etree import ElementTree

import requests
from bs4 import BeautifulSoup
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from mn_immunization.records.roster import merge_rosters
from mn_immunization.workflow.ports import RosterSourceOpener, School

logger = logging.getLogger(__name__)

TIMEOUT = (10, 60)
EXPORT_TIMEOUT = (10, 300)
TRANSIENT_STATUSES = frozenset({502, 503, 504})

CALENDARS = "prism?x=calendar.Calendar-schoolCalendar"
FILTERS = (
    "adhoc/filters/filterList.xsl?x=dataWarehouse.WarehouseSettings&filters=1"
    "&base=&mode=dataWizard&type=adHocExport&nodeID=&objRights="
    "&x=user.Outline-getToolRightsSkipCal&toolCode=adhoc.query&ignoreHelpTool=true"
)
EXPORT = (
    "extract/adhocDelimited.xsl?&delimiter=pipe&doubleQuote=delimiter&showHeader=1"
    "&contentType=csv&includeAggregates=&x=adhoc.AdHocFilter-listAdhocData"
    "&filterID={filter_id}&source=live&saveAs=roster.csv"
)


class IcError(Exception):
    """An Infinite Campus request failed. `status_code` is the HTTP status
    when there was a response. The message never includes a body."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class IcLoginError(IcError):
    """Not logged in afterwards: wrong credentials, a changed login flow, or
    an account that cannot see its calendars."""


def _is_transient(error: BaseException) -> bool:
    if isinstance(
        error, (requests.exceptions.Timeout, requests.exceptions.ConnectionError)
    ):
        return True
    return isinstance(error, IcError) and error.status_code in TRANSIENT_STATUSES


# Read-only calls only: a few attempts on timeouts, connection errors, and
# 502/503/504. The login is not retried (each one emails the account owner).
_transient_retry = retry(
    stop=stop_after_attempt(4),
    wait=wait_exponential(multiplier=2, min=4, max=30),
    retry=retry_if_exception(_is_transient),
    reraise=True,
)


@dataclass(frozen=True)
class IcSite:
    """The district's Infinite Campus, from config."""

    base_url: str  # e.g. https://<district>.infinitecampus.org/campus
    app_name: str  # the district's login app, e.g. "wstpaul"
    roster_filter: str  # the saved ad hoc filter that produces MIIC rosters
    exclude_calendars: tuple[str, ...] = ()  # codes, without the school year


@dataclass
class IcClient:
    session: requests.Session
    site: IcSite
    calendars: dict[str, list[str]]  # state school number -> IC calendar ids
    _filter_id: str | None = field(default=None, init=False)

    def export_roster(self, school: School) -> str:
        """The school's roster through the district's filter: MIIC's
        bulk-query layout, pipe-delimited, with a header. All its calendars,
        each student once."""
        calendar_ids = self.calendars.get(school.number, [])
        if not calendar_ids:
            raise IcError(f"school {school.id}: no calendar for its state number")
        return merge_rosters([self._export(school, c) for c in calendar_ids])

    def _export(self, school: School, calendar_id: str) -> str:
        url = urljoin(f"{_base(self.site)}/", EXPORT.format(filter_id=self._filter()))
        response = _post_export(self.session, url, calendar_id)
        if response.status_code != 200:
            raise IcError(
                f"HTTP {response.status_code} exporting the roster for school "
                f"{school.id}",
                response.status_code,
            )
        if "csv" not in response.headers.get("content-type", ""):
            raise IcError(f"no CSV exporting the roster for school {school.id}")
        return response.content.decode("utf-8-sig")

    def _filter(self) -> str:
        if self._filter_id is None:
            page = _get(self.session, f"{_base(self.site)}/{FILTERS}")
            soup = BeautifulSoup(page.text, "html.parser")
            ids = {
                str(tag.get("filterid"))
                for tag in soup.find_all(True)
                if tag.get("filterid")
                and tag.get("filtername") == self.site.roster_filter
            }
            if len(ids) != 1:
                raise IcError(f"roster filter: {len(ids)} matches")
            self._filter_id = ids.pop()
        return self._filter_id


def _base(site: IcSite) -> str:
    return site.base_url.rstrip("/")


def _xsrf(session: requests.Session) -> str:
    return session.cookies.get("XSRF-TOKEN") or ""


@_transient_retry
def _get(session: requests.Session, url: str) -> requests.Response:
    response = session.get(url, timeout=TIMEOUT)
    if response.status_code != 200:
        raise IcError(
            f"HTTP {response.status_code} loading an IC page", response.status_code
        )
    return response


@_transient_retry
def _post_export(
    session: requests.Session, url: str, calendar_id: str
) -> requests.Response:
    token = _xsrf(session)
    response = session.post(
        url,
        data={
            "adhocBypassScope": "true",
            "calendarID": calendar_id,
            "calendarIDs": calendar_id,
            "X-XSRF-TOKEN": token,
        },
        headers={"X-XSRF-TOKEN": token},
        timeout=EXPORT_TIMEOUT,
    )
    if response.status_code in TRANSIENT_STATUSES:
        raise IcError(f"HTTP {response.status_code} exporting", response.status_code)
    return response


def _login(
    session: requests.Session, site: IcSite, username: str, password: str
) -> None:
    _get(session, f"{_base(site)}/{site.app_name}.jsp")
    response = session.post(
        f"{_base(site)}/verify.jsp",
        data={
            "appName": site.app_name,
            "screen": "",
            "username": username,
            "password": password,
            "useCSRFProtection": "true",
        },
        timeout=TIMEOUT,
    )
    if "deviceauthorization" in response.url.lower():
        _continue_without_recognizing(session, response)


def _continue_without_recognizing(
    session: requests.Session, page: requests.Response
) -> None:
    """Press Continue on User Device Confirmation, leaving "recognize this
    device" unticked: proceed for this session only."""
    soup = BeautifulSoup(page.text, "html.parser")
    form = soup.find("form", id="form")
    if form is None:
        raise IcLoginError("device confirmation page without its form")
    base_tag = soup.find("base")
    base = base_tag.get("href") if base_tag and base_tag.get("href") else page.url
    data = {
        element["name"]: element.get("value", "")
        for element in form.find_all("input")
        if element.get("name") and element.get("type") == "hidden"
    }
    data["X-XSRF-TOKEN"] = _xsrf(session)
    session.post(
        urljoin(str(base), str(form.get("action") or "")), data=data, timeout=TIMEOUT
    )


def _calendars(session: requests.Session, site: IcSite) -> dict[str, list[str]]:
    """State school number -> the ids of its active calendars, less the
    excluded ones. An exclusion that matches nothing raises: a typo must
    not quietly let a calendar's students in."""
    page = _get(session, f"{_base(site)}/{CALENDARS}")
    try:
        schools = ElementTree.fromstring(page.content).findall("SchoolCalendar/School")
    except ElementTree.ParseError:
        schools = []
    if not schools:
        raise IcLoginError("not logged in, or no calendar rights")
    unused = set(site.exclude_calendars)
    calendars: dict[str, list[str]] = {}
    for school in schools:
        for calendar in school.findall("Calendar[@active='true']"):
            code = re.sub(r"^\d{2}-\d{2}", "", calendar.get("name", ""))
            if code in site.exclude_calendars:
                unused.discard(code)
                continue
            ids = calendars.setdefault(school.get("number", ""), [])
            ids.append(calendar.get("calendarID", ""))
    if unused:
        raise IcError(f"excluded calendars not found: {', '.join(sorted(unused))}")
    return calendars


@contextmanager
def ic_session(site: IcSite, username: str, password: str) -> Iterator[IcClient]:
    """Log into Infinite Campus and yield a client. The session simply
    ends; IC expires it."""
    with requests.Session() as session:
        _login(session, site, username, password)
        yield IcClient(
            session=session,
            site=site,
            calendars=_calendars(session, site),
        )


def ic_opener(secret: Callable[[str], str], site: IcSite) -> RosterSourceOpener:
    """A RosterSourceOpener for the district's IC, logging in with the
    credentials from `secret`, read when first needed."""
    credentials: list[str] = []

    def open_rosters():
        if not credentials:
            credentials.extend(
                [secret("infinite-campus-username"), secret("infinite-campus-password")]
            )
        username, password = credentials
        return ic_session(site, username, password)

    return open_rosters
