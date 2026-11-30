"""The Drive sign-in script: secrets reach Secret Manager on stdin, and
nowhere else."""

import importlib.util
import subprocess
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "infra/scripts/setup_google_drive_oauth.py"
spec = importlib.util.spec_from_file_location("drive_oauth", PATH)
assert spec and spec.loader
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)

VALUES = {name: f"value-of-{name}" for name in script.SECRETS}


@pytest.fixture
def gcloud(monkeypatch):
    """Records every gcloud call; `failing` names what makes one fail."""
    calls, failing = [], set()

    def run(command, input, **kwargs):
        calls.append((command, input))
        code = int(any(word in failing for word in command))
        return subprocess.CompletedProcess(command, code, "", "")

    monkeypatch.setattr(script.subprocess, "run", run)
    monkeypatch.setattr(script, "sign_in", lambda path: dict(VALUES))
    return calls, failing


def main():
    return script.main(["credentials.json", "--project", "p"])


def test_each_secret_is_stored_from_stdin_and_never_shown(gcloud, capsys):
    calls, _ = gcloud

    assert main() == 0

    stored = {c[c.index("add") + 1]: text for c, text in calls if "add" in c}
    assert stored == VALUES
    shown = capsys.readouterr().out + str([c for c, _ in calls])
    assert not any(value in shown for value in VALUES.values())


def test_unreachable_secrets_stop_it_before_the_sign_in(gcloud, monkeypatch):
    _, failing = gcloud
    failing.add("describe")
    monkeypatch.setattr(script, "sign_in", lambda path: pytest.fail("signed in"))

    assert main() == 1


def test_a_sign_in_without_a_refresh_token_stores_nothing(gcloud, monkeypatch):
    calls, _ = gcloud
    partial = {**VALUES, "drive-refresh-token": None}
    monkeypatch.setattr(script, "sign_in", lambda path: partial)

    assert main() == 1
    assert not [c for c, _ in calls if "add" in c]


def test_a_failed_store_or_sign_in_exits_1_without_the_error_text(
    gcloud, monkeypatch, capsys
):
    _, failing = gcloud
    failing.add("drive-client-secret")
    monkeypatch.setattr(script, "missing_secrets", lambda project: [])
    assert main() == 1

    def refuse(path):
        raise ValueError("value-of-drive-refresh-token")

    monkeypatch.setattr(script, "sign_in", refuse)
    assert main() == 1
    assert "value-of" not in capsys.readouterr().out
