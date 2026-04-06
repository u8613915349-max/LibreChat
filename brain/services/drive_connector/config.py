from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_SCOPES = (
    "https://www.googleapis.com/auth/drive.readonly",
    "https://www.googleapis.com/auth/spreadsheets.readonly",
)


@dataclass(frozen=True)
class DriveConnectorConfig:
    client_id: str
    client_secret: str
    redirect_uri: str
    allowed_folder_id: str
    token_path: Path
    scopes: tuple[str, ...]
    folder_label: str


def load_drive_connector_config() -> DriveConnectorConfig | None:
    client_id = os.getenv("GOOGLE_DRIVE_CLIENT_ID", "").strip()
    client_secret = os.getenv("GOOGLE_DRIVE_CLIENT_SECRET", "").strip()
    redirect_uri = os.getenv("GOOGLE_DRIVE_REDIRECT_URI", "").strip()
    allowed_folder_id = os.getenv("GOOGLE_DRIVE_ALLOWED_FOLDER_ID", "").strip()

    if not client_id or not client_secret or not redirect_uri or not allowed_folder_id:
        return None

    scopes_raw = os.getenv("GOOGLE_DRIVE_SCOPES", "").strip()
    scopes = tuple(scope.strip() for scope in scopes_raw.split(",") if scope.strip()) or DEFAULT_SCOPES

    token_path = Path(
        os.getenv("GOOGLE_DRIVE_TOKEN_PATH", "/app/data/drive_connector/tokens.json").strip()
    )
    folder_label = os.getenv("GOOGLE_DRIVE_ALLOWED_FOLDER_LABEL", "").strip() or allowed_folder_id

    return DriveConnectorConfig(
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=redirect_uri,
        allowed_folder_id=allowed_folder_id,
        token_path=token_path,
        scopes=scopes,
        folder_label=folder_label,
    )
