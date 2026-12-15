#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["google-auth-oauthlib"]
# ///
"""Sign in to the Google account that owns the Drive folder, and store the
three drive-* secrets in the district's Secret Manager.

    uv run infra/scripts/setup_google_drive_oauth.py credentials.json --project <project>

Run it after Terraform has created the secrets (empty), and again to change
accounts. `credentials.json` is an OAuth 2.0 Client ID (Desktop app) from
the GCP console; delete it afterwards. Values go to gcloud on stdin: they
are never printed, and never in a command line or shell history.
"""

from __future__ import annotations

import argparse
import subprocess
import sys

SCOPES = [
    "https://www.googleapis.com/auth/drive.file",  # its own files in the folder
    "https://www.googleapis.com/auth/gmail.send",  # import-queue emails
]
SLOTS = ("drive-client-id", "drive-client-secret", "drive-refresh-token")
"""Secret Manager names. Names only: values are never printed."""


def gcloud(*args: str, value: str | None = None) -> bool:
    """Run gcloud quietly, with `value` on stdin. True if it succeeded."""
    done = subprocess.run(
        ["gcloud", *args, "--quiet"], input=value or "", text=True, capture_output=True
    )
    return done.returncode == 0


def unreachable_slots(project: str) -> list[str]:
    return [
        name
        for name in SLOTS
        if not gcloud("secrets", "describe", name, "--project", project)
    ]


def sign_in(credentials_file: str) -> dict[str, str | None]:
    """The browser sign-in; returns each secret's value."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    flow = InstalledAppFlow.from_client_secrets_file(credentials_file, SCOPES)
    # `consent`: without it Google omits the refresh token for an account
    # that has signed in before.
    creds = flow.run_local_server(port=8080, prompt="consent select_account")
    return {
        "drive-client-id": creds.client_id,
        "drive-client-secret": creds.client_secret,
        "drive-refresh-token": creds.refresh_token,
    }


def store(values: dict[str, str | None], project: str) -> int:
    """Add a version of each secret; returns an exit code. Nothing is
    stored unless every value is present."""
    empty = [name for name in SLOTS if not values.get(name)]
    if empty:
        print(f"Google returned no {', '.join(empty)}; nothing was stored.")
        return 1
    for name in SLOTS:
        if not gcloud(
            "secrets", "versions", "add", name,
            "--project", project, "--data-file=-",
            value=values[name],
        ):  # fmt: skip
            print(f"Could not store {name}. Rerun this: the three go together.")
            return 1
        print(f"Stored {name}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Store the Drive secrets.")
    parser.add_argument("credentials_file")
    parser.add_argument("--project", required=True, help="the district's GCP project")
    args = parser.parse_args(argv)

    # Before the browser opens: a sign-in that can't be stored is wasted.
    unreachable = unreachable_slots(args.project)
    if unreachable:
        print(
            f"Can't reach {', '.join(unreachable)} in {args.project}: apply Terraform "
            "first, and check your gcloud login."
        )
        return 1
    try:
        values = sign_in(args.credentials_file)
    except Exception as error:
        print(
            f"Sign-in failed ({type(error).__name__}). Is the credentials file an "
            "OAuth client, and port 8080 free?"
        )
        return 1
    code = store(values, args.project)
    if code == 0:
        print(f"Done. Delete {args.credentials_file}, then run the canary.")
    return code


if __name__ == "__main__":
    sys.exit(main())
