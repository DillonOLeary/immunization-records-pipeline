"""Gmail: the workflow's Notifier, sending as the Google account that owns
the Drive folder (the same sign-in, `infra/scripts/setup_google_drive_oauth.py`).

Who each audience is lives in one Secret Manager secret, per district and
never in the repo or Terraform: `notification-recipients`, JSON like
`{"importers": [...], "escalation": [...], "also_cleared": [...]}`. It is
read at every send, so changing it needs no deploy; a missing or empty one
sends nothing. Nurses' addresses come from the registry with the notice.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Callable
from email.message import EmailMessage

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.send"]
RECIPIENTS = "notification-recipients"
EXTRA = {"nurses": "also_cleared"}  # audiences whose addresses come with the notice


class NotifierError(Exception):
    """Sending failed. `status_code` when Gmail answered; never a body."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class GmailNotifier:
    def __init__(self, secret: Callable[[str], str]) -> None:
        self._secret = secret

    def recipients(self, audience: str, also_to: tuple[str, ...]) -> list[str]:
        """The audience's addresses from the secret, plus `also_to`,
        each once. No readable, non-empty secret means notices are off:
        not even `also_to` is emailed (the nurses hear nothing before the
        district is ready)."""
        try:
            configured = json.loads(self._secret(RECIPIENTS) or "{}")
        except Exception:
            configured = {}
        if not isinstance(configured, dict) or not configured:
            return []
        listed = configured.get(EXTRA.get(audience, audience), [])
        if not isinstance(listed, list):
            listed = []
        addresses = [a.strip() for a in [*also_to, *listed] if isinstance(a, str)]
        return list(dict.fromkeys(a for a in addresses if "@" in a))

    def send(
        self, audience: str, subject: str, body: str, also_to: tuple[str, ...] = ()
    ) -> bool:
        to = self.recipients(audience, also_to)
        if not to:
            return False
        message = EmailMessage()
        message["To"] = ", ".join(to)
        message["Subject"] = subject
        message.set_content(body)
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
        try:
            self._service().users().messages().send(
                userId="me", body={"raw": raw}
            ).execute()
        except Exception as error:
            status = getattr(getattr(error, "resp", None), "status", None)
            raise NotifierError(
                f"sending failed ({type(error).__name__})",
                int(status) if status else None,
            ) from None
        return True

    def _service(self):
        credentials = Credentials(
            token=None,  # refreshed automatically
            refresh_token=self._secret("drive-refresh-token"),
            token_uri="https://oauth2.googleapis.com/token",
            client_id=self._secret("drive-client-id"),
            client_secret=self._secret("drive-client-secret"),
            scopes=GMAIL_SCOPES,
        )
        return build("gmail", "v1", credentials=credentials, cache_discovery=False)
