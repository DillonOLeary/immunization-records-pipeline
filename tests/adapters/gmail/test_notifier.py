"""The Gmail adapter against a fake Gmail service: who an email goes to,
and that failures never carry a response body."""

import base64
import email
import json

import pytest

from mn_immunization.adapters.gmail import notifier as gmail

RECIPIENTS = {
    "importers": ["importer@district.test"],
    "escalation": ["owner@example.test"],
    "also_cleared": ["extra@district.test", "n1@district.test"],
}


class Request:
    def __init__(self, sent, body, error=None):
        self.sent, self.body, self.error = sent, body, error

    def execute(self):
        if self.error:
            raise self.error
        self.sent.append(self.body)
        return {"id": "m1"}


def notifier(monkeypatch, recipients=RECIPIENTS, error=None):
    sent: list[dict] = []
    messages = type(
        "Messages",
        (),
        {"send": lambda self, **call: Request(sent, call["body"], error)},
    )()
    users = type("Users", (), {"messages": lambda self: messages})()
    service = type("Service", (), {"users": lambda self: users})()
    monkeypatch.setattr(gmail, "build", lambda *args, **kwargs: service)
    secrets = {
        "drive-refresh-token": "r",
        "drive-client-id": "c",
        "drive-client-secret": "s",
        gmail.RECIPIENTS: json.dumps(recipients) if recipients is not None else "",
    }
    return gmail.GmailNotifier(secrets.__getitem__), sent


def to_of(raw_body: dict) -> str:
    message = email.message_from_bytes(base64.urlsafe_b64decode(raw_body["raw"]))
    return message["To"]


def test_an_audience_goes_to_its_configured_addresses(monkeypatch):
    sender, sent = notifier(monkeypatch)
    assert sender.send("importers", "s", "b") is True
    assert to_of(sent[0]) == "importer@district.test"


def test_nurses_are_the_schools_contacts_plus_the_extras_each_once(monkeypatch):
    sender, sent = notifier(monkeypatch)
    sender.send("nurses", "s", "b", ("n1@district.test", "n2@district.test"))
    assert to_of(sent[0]) == ("n1@district.test, n2@district.test, extra@district.test")


@pytest.mark.parametrize("recipients", [None, {}, {"importers": "not-a-list"}])
def test_no_one_configured_sends_nothing(monkeypatch, recipients):
    sender, sent = notifier(monkeypatch, recipients)
    assert sender.send("importers", "s", "b") is False
    assert sent == []


@pytest.mark.parametrize("recipients", [None, {}])
def test_until_recipients_exist_not_even_the_nurses_are_emailed(
    monkeypatch, recipients
):
    sender, sent = notifier(monkeypatch, recipients)
    assert sender.send("nurses", "s", "b", ("n1@district.test",)) is False
    assert sent == []


def test_a_failure_carries_the_status_never_the_body(monkeypatch):
    class HttpError(Exception):
        resp = type("Resp", (), {"status": 403})()

    sender, _ = notifier(monkeypatch, error=HttpError("secret response body"))
    with pytest.raises(gmail.NotifierError) as caught:
        sender.send("importers", "s", "b")
    assert caught.value.status_code == 403
    assert "secret response body" not in str(caught.value)
