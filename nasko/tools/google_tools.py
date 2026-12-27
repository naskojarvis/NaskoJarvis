"""The Google sign-in used by Gmail and, when set up, by the calendar. Put google_credentials.json in data/ (see README)."""
from __future__ import annotations

from .. import config

SCOPES = ["https://www.googleapis.com/auth/gmail.modify", "https://www.googleapis.com/auth/gmail.send",
          "https://www.googleapis.com/auth/calendar.events"]
_TOKEN = config.DATA_DIR / "google_token.json"


def _creds():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    creds = Credentials.from_authorized_user_file(str(_TOKEN), SCOPES) if _TOKEN.exists() else None
    if creds and not creds.has_scopes(SCOPES):
        creds = None   # token from an older version without the new permissions: sign in again once
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    else:
        if not config.GOOGLE_CREDENTIALS.exists():
            raise RuntimeError(f"Google isn't set up. Save your OAuth file as {config.GOOGLE_CREDENTIALS} (see README).")
        from google_auth_oauthlib.flow import InstalledAppFlow

        creds = InstalledAppFlow.from_client_secrets_file(str(config.GOOGLE_CREDENTIALS), SCOPES).run_local_server(port=0)
    _TOKEN.write_text(creds.to_json())
    return creds


def _svc(name: str, version: str):
    from googleapiclient.discovery import build

    return build(name, version, credentials=_creds(), cache_discovery=False)
