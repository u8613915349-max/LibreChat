from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
from datetime import datetime
from io import BytesIO
import os
from typing import Any
from urllib.parse import urlencode, quote

import httpx
from openpyxl import load_workbook
from openpyxl.utils.cell import range_boundaries

from .config import DriveConnectorConfig, load_drive_connector_config
from .token_store import DriveTokenStore

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_DRIVE_BASE_URL = "https://www.googleapis.com/drive/v3"
GOOGLE_SHEETS_BASE_URL = "https://sheets.googleapis.com/v4/spreadsheets"

GOOGLE_SHEET_MIME = "application/vnd.google-apps.spreadsheet"
EXCEL_MIME_TYPES = {
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-excel",
    "application/vnd.ms-excel.sheet.macroEnabled.12",
}
FOLDER_MIME = "application/vnd.google-apps.folder"


class DriveConnectorError(RuntimeError):
    pass


class DriveConnectorNotConfigured(DriveConnectorError):
    pass


class DriveConnectorNotAuthenticated(DriveConnectorError):
    pass


def _base64url_encode(payload: bytes) -> str:
    return base64.urlsafe_b64encode(payload).decode("utf-8").rstrip("=")


def _base64url_decode(payload: str) -> bytes:
    padding = "=" * (-len(payload) % 4)
    return base64.urlsafe_b64decode(payload + padding)


def _normalize_cell_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _column_letter(index: int) -> str:
    if index < 1:
        raise ValueError("Column index must be positive")

    result = ""
    current = index
    while current > 0:
        current, remainder = divmod(current - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _quote_sheet_name_for_a1(sheet_name: str) -> str:
    escaped_sheet_name = sheet_name.replace("'", "''")
    return f"'{escaped_sheet_name}'"


def _split_sheet_range(cell_range: str | None) -> tuple[str | None, str | None]:
    if not cell_range:
        return None, None
    if "!" not in cell_range:
        return None, cell_range

    sheet_name, range_part = cell_range.split("!", 1)
    normalized_sheet_name = sheet_name.strip().strip("'")
    return normalized_sheet_name or None, range_part or None


def _parse_excel_bounds(cell_range: str | None, max_rows: int, max_cols: int) -> tuple[int, int, int, int]:
    _, range_part = _split_sheet_range(cell_range)
    if not range_part:
        return 1, max_rows, 1, max_cols

    min_col, min_row, max_col, max_row = range_boundaries(range_part)
    return min_row, max_row, min_col, max_col


def _tabular_payload(values: list[list[Any]]) -> dict[str, Any]:
    normalized_values = [[_normalize_cell_value(cell) for cell in row] for row in values]
    headers = normalized_values[0] if normalized_values else []
    body_rows = normalized_values[1:] if len(normalized_values) > 1 else []

    records: list[dict[str, Any]] = []
    if headers:
        for row in body_rows:
            record: dict[str, Any] = {}
            for index, header in enumerate(headers):
                key = str(header).strip() or f"column_{index + 1}"
                record[key] = row[index] if index < len(row) else None
            records.append(record)

    return {
        "headers": headers,
        "rows": body_rows,
        "records": records,
        "raw_values": normalized_values,
    }


def _cell_display_value(cell: dict[str, Any]) -> Any:
    formatted = cell.get("formattedValue")
    if formatted is not None:
        return formatted

    effective = cell.get("effectiveValue") or {}
    for key in ("stringValue", "numberValue", "boolValue", "formulaValue"):
        value = effective.get(key)
        if value is not None:
            return value
    return None


def _cell_hyperlink(cell: dict[str, Any]) -> str | None:
    hyperlink = cell.get("hyperlink")
    if isinstance(hyperlink, str) and hyperlink:
        return hyperlink

    user_entered = cell.get("userEnteredValue") or {}
    formula = user_entered.get("formulaValue")
    if not isinstance(formula, str):
        return None

    match = re.match(r'=HYPERLINK\("([^"]+)"\s*[,;]', formula, re.IGNORECASE)
    if match:
        return match.group(1)
    return None


class DriveConnectorClient:
    def __init__(self, config: DriveConnectorConfig):
        self.config = config
        self.token_store = DriveTokenStore(config.token_path)

    @classmethod
    def from_env(cls) -> "DriveConnectorClient | None":
        config = load_drive_connector_config()
        if config is None:
            return None
        return cls(config)

    def create_state(self) -> str:
        payload = {
            "ts": int(time.time()),
            "folder": self.config.allowed_folder_id,
        }
        raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        signature = hmac.new(
            self.config.client_secret.encode("utf-8"),
            raw,
            hashlib.sha256,
        ).digest()
        return f"{_base64url_encode(raw)}.{_base64url_encode(signature)}"

    def validate_state(self, state: str, max_age_seconds: int = 900) -> None:
        try:
            payload_b64, signature_b64 = state.split(".", 1)
            raw = _base64url_decode(payload_b64)
            signature = _base64url_decode(signature_b64)
        except Exception as exc:
            raise DriveConnectorError("Invalid OAuth state") from exc

        expected = hmac.new(
            self.config.client_secret.encode("utf-8"),
            raw,
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(signature, expected):
            raise DriveConnectorError("Invalid OAuth state signature")

        payload = json.loads(raw.decode("utf-8"))
        issued_at = int(payload.get("ts", 0))
        if issued_at <= 0 or time.time() - issued_at > max_age_seconds:
            raise DriveConnectorError("OAuth state expired")

        folder_id = str(payload.get("folder", ""))
        if folder_id != self.config.allowed_folder_id:
            raise DriveConnectorError("OAuth state folder mismatch")

    def create_auth_url(self) -> str:
        params = {
            "client_id": self.config.client_id,
            "redirect_uri": self.config.redirect_uri,
            "response_type": "code",
            "scope": " ".join(self.config.scopes),
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent",
            "state": self.create_state(),
        }
        return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"

    def exchange_code(self, code: str) -> dict[str, Any]:
        response = httpx.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": self.config.client_id,
                "client_secret": self.config.client_secret,
                "redirect_uri": self.config.redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()
        self._persist_token_payload(payload, preserve_refresh_token=False)
        return self.token_store.load() or {}

    def disconnect(self) -> None:
        self.token_store.clear()

    def status(self) -> dict[str, Any]:
        token_payload = self.token_store.load()
        return {
            "configured": True,
            "authenticated": token_payload is not None and bool(token_payload.get("refresh_token")),
            "allowed_folder_id": self.config.allowed_folder_id,
            "allowed_folder_label": self.config.folder_label,
            "redirect_uri": self.config.redirect_uri,
            "scopes": list(self.config.scopes),
            "token_path": str(self.config.token_path),
        }

    def _proxy_base_url(self) -> str:
        return os.getenv("GOOGLE_DRIVE_PROXY_BASE_URL", "").strip().rstrip("/")

    def _proxy_enabled(self) -> bool:
        return bool(self._proxy_base_url())

    def _proxy_get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        base_url = self._proxy_base_url()
        if not base_url:
            raise DriveConnectorError("Google Drive proxy is not configured")
        try:
            response = httpx.get(f"{base_url}{path}", params=params, timeout=60)
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as exc:
            raise DriveConnectorError(f"Google Drive proxy request failed: {exc}") from exc

    def list_folder(self, folder_id: str | None = None, page_size: int = 50) -> list[dict[str, Any]]:
        target_folder = folder_id or self.config.allowed_folder_id
        self._ensure_folder_in_scope(target_folder)
        response = self._drive_get(
            "/files",
            params={
                "q": f"'{target_folder}' in parents and trashed = false",
                "fields": "files(id,name,mimeType,modifiedTime,size,parents,webViewLink)",
                "orderBy": "folder,name_natural",
                "pageSize": max(1, min(page_size, 200)),
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            },
        )
        return response.get("files", [])

    def search_files(
        self,
        query: str,
        kind: str = "any",
        max_results: int = 10,
    ) -> list[dict[str, Any]]:
        normalized_query = query.strip()
        if not normalized_query:
            raise DriveConnectorError("Search query is required")

        escaped_query = normalized_query.replace("'", "\\'")
        q_parts = ["trashed = false", f"name contains '{escaped_query}'"]
        mime_filter = self._mime_filter_for_kind(kind)
        if mime_filter:
            q_parts.append(mime_filter)

        page_token: str | None = None
        results: list[dict[str, Any]] = []

        while len(results) < max_results:
            params = {
                "q": " and ".join(q_parts),
                "fields": "nextPageToken,files(id,name,mimeType,modifiedTime,size,parents,webViewLink)",
                "orderBy": "modifiedTime desc",
                "pageSize": min(max_results * 3, 100),
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
            if page_token:
                params["pageToken"] = page_token

            response = self._drive_get("/files", params=params)
            files = response.get("files", [])
            for item in files:
                item_id = str(item.get("id", ""))
                if item_id and self._file_is_within_scope(item_id):
                    results.append(item)
                    if len(results) >= max_results:
                        break

            page_token = response.get("nextPageToken")
            if not page_token or not files:
                break

        return results[:max_results]

    def get_file_metadata(self, file_id: str) -> dict[str, Any]:
        if self._proxy_enabled():
            return self._proxy_get(f"/drive/files/{file_id}/metadata")
        metadata = self._get_drive_file(file_id)
        if not self._file_is_within_scope(file_id, metadata=metadata):
            raise DriveConnectorError("Requested file is outside the allowed Drive folder")
        return metadata

    def list_spreadsheet_tabs(self, file_id: str) -> dict[str, Any]:
        if self._proxy_enabled():
            return self._proxy_get(f"/drive/spreadsheets/{file_id}/tabs")
        metadata = self.get_file_metadata(file_id)
        mime_type = str(metadata.get("mimeType", ""))

        if mime_type == GOOGLE_SHEET_MIME:
            response = self._sheets_get(f"/{file_id}", params={"fields": "properties.title,sheets.properties"})
            tabs = [
                {
                    "title": sheet.get("properties", {}).get("title"),
                    "sheet_id": sheet.get("properties", {}).get("sheetId"),
                }
                for sheet in response.get("sheets", [])
            ]
            return {"file": metadata, "tabs": tabs}

        if mime_type in EXCEL_MIME_TYPES:
            workbook = self._load_excel_workbook(file_id)
            return {"file": metadata, "tabs": [{"title": title} for title in workbook.sheetnames]}

        raise DriveConnectorError("Requested file is not a Google Sheet or Excel workbook")

    def list_google_sheets(self, max_results: int = 100) -> list[dict[str, Any]]:
        if self._proxy_enabled():
            query = os.getenv("PARAM_COMPARE_GOOGLE_SHEET_QUERY", "").strip() or "adat"
            payload = self._proxy_get(
                "/drive/files/search",
                params={"query": query, "kind": "spreadsheet", "max_results": max_results},
            )
            return list(payload.get("results", []))
        page_token: str | None = None
        results: list[dict[str, Any]] = []

        while len(results) < max_results:
            params = {
                "q": f"trashed = false and mimeType = '{GOOGLE_SHEET_MIME}'",
                "fields": "nextPageToken,files(id,name,mimeType,modifiedTime,size,parents,webViewLink)",
                "orderBy": "modifiedTime desc",
                "pageSize": min(max_results * 2, 100),
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            }
            if page_token:
                params["pageToken"] = page_token

            response = self._drive_get("/files", params=params)
            files = response.get("files", [])
            for item in files:
                item_id = str(item.get("id", ""))
                if item_id and self._file_is_within_scope(item_id):
                    results.append(item)
                    if len(results) >= max_results:
                        break

            page_token = response.get("nextPageToken")
            if not page_token or not files:
                break

        return results[:max_results]

    def get_google_sheet_grid(
        self,
        file_id: str,
        sheet_names: list[str] | None = None,
    ) -> dict[str, Any]:
        if self._proxy_enabled():
            metadata = self.get_file_metadata(file_id)
            tabs_payload = self.list_spreadsheet_tabs(file_id)
            target_sheets = sheet_names or [tab.get("title") for tab in tabs_payload.get("tabs", []) if tab.get("title")]
            sheets_payload: list[dict[str, Any]] = []
            last_error: DriveConnectorError | None = None
            for sheet_name in target_sheets:
                if not isinstance(sheet_name, str) or not sheet_name:
                    continue
                try:
                    payload = self._proxy_get(
                        f"/drive/spreadsheets/{file_id}/read",
                        params={"sheet_name": sheet_name, "max_rows": 2000, "max_cols": 80},
                    )
                except DriveConnectorError as exc:
                    last_error = exc
                    continue
                raw_values = payload.get("raw_values", [])
                rows = [[{"value": cell, "hyperlink": None} for cell in row] for row in raw_values]
                sheets_payload.append({"title": sheet_name, "sheet_id": None, "rows": rows})
            if not sheets_payload and last_error is not None:
                raise last_error
            return {
                "file": metadata,
                "spreadsheet_title": metadata.get("name"),
                "sheets": sheets_payload,
            }
        metadata = self.get_file_metadata(file_id)
        mime_type = str(metadata.get("mimeType", ""))
        if mime_type != GOOGLE_SHEET_MIME:
            raise DriveConnectorError("Requested file is not a Google Sheet")

        params: list[tuple[str, str]] = [
            (
                "fields",
                (
                    "properties.title,"
                    "sheets(properties(title,sheetId),data.rowData.values("
                    "formattedValue,hyperlink,userEnteredValue,effectiveValue))"
                ),
            ),
        ]

        for name in sheet_names or []:
            params.append(("ranges", _quote_sheet_name_for_a1(name)))

        response = self._sheets_get(f"/{file_id}", params=params)
        sheets_payload: list[dict[str, Any]] = []
        for sheet in response.get("sheets", []):
            properties = sheet.get("properties") or {}
            data_blocks = sheet.get("data") or []
            row_data = (data_blocks[0] or {}).get("rowData") if data_blocks else []
            rows: list[list[dict[str, Any]]] = []
            for row in row_data or []:
                cells = row.get("values") or []
                normalized_cells: list[dict[str, Any]] = []
                for cell in cells:
                    normalized_cells.append(
                        {
                            "value": _cell_display_value(cell),
                            "hyperlink": _cell_hyperlink(cell),
                        }
                    )
                rows.append(normalized_cells)

            sheets_payload.append(
                {
                    "title": properties.get("title"),
                    "sheet_id": properties.get("sheetId"),
                    "rows": rows,
                }
            )

        return {
            "file": metadata,
            "spreadsheet_title": (response.get("properties") or {}).get("title"),
            "sheets": sheets_payload,
        }

    def read_spreadsheet(
        self,
        file_id: str,
        sheet_name: str | None = None,
        cell_range: str | None = None,
        max_rows: int = 200,
        max_cols: int = 26,
    ) -> dict[str, Any]:
        metadata = self.get_file_metadata(file_id)
        mime_type = str(metadata.get("mimeType", ""))
        bounded_rows = max(1, min(max_rows, 1000))
        bounded_cols = max(1, min(max_cols, 100))

        if mime_type == GOOGLE_SHEET_MIME:
            spreadsheet_meta = self._sheets_get(f"/{file_id}", params={"fields": "properties.title,sheets.properties"})
            available_tabs = [sheet.get("properties", {}).get("title") for sheet in spreadsheet_meta.get("sheets", [])]
            cell_range_sheet_name, cell_range_body = _split_sheet_range(cell_range)
            resolved_sheet_name = sheet_name or cell_range_sheet_name or (available_tabs[0] if available_tabs else None)
            if not resolved_sheet_name:
                raise DriveConnectorError("No sheets found in the Google Sheet")

            if cell_range:
                resolved_range = (
                    cell_range
                    if "!" in cell_range
                    else f"{_quote_sheet_name_for_a1(resolved_sheet_name)}!{cell_range_body or cell_range}"
                )
            else:
                resolved_range = (
                    f"{_quote_sheet_name_for_a1(resolved_sheet_name)}!A1:{_column_letter(bounded_cols)}{bounded_rows}"
                )
            values_response = self._sheets_get(f"/{file_id}/values/{resolved_range}")
            values = values_response.get("values", [])

            return {
                "file": metadata,
                "sheet_name": resolved_sheet_name,
                "range": values_response.get("range", resolved_range),
                "tabs": available_tabs,
                **_tabular_payload(values),
            }

        if mime_type in EXCEL_MIME_TYPES:
            workbook = self._load_excel_workbook(file_id)
            cell_range_sheet_name, _ = _split_sheet_range(cell_range)
            resolved_sheet_name = sheet_name or cell_range_sheet_name or workbook.sheetnames[0]
            if resolved_sheet_name not in workbook.sheetnames:
                raise DriveConnectorError(f"Excel sheet not found: {resolved_sheet_name}")

            worksheet = workbook[resolved_sheet_name]
            min_row, max_row, min_col, max_col = _parse_excel_bounds(
                cell_range=cell_range,
                max_rows=bounded_rows,
                max_cols=bounded_cols,
            )
            values: list[list[Any]] = []
            for row in worksheet.iter_rows(
                min_row=min_row,
                max_row=max_row,
                min_col=min_col,
                max_col=max_col,
                values_only=True,
            ):
                values.append(list(row))

            resolved_range = cell_range or (
                f"{resolved_sheet_name}!A1:{_column_letter(bounded_cols)}{bounded_rows}"
            )
            return {
                "file": metadata,
                "sheet_name": resolved_sheet_name,
                "range": resolved_range,
                "tabs": workbook.sheetnames,
                **_tabular_payload(values),
            }

        raise DriveConnectorError("Requested file is not a Google Sheet or Excel workbook")

    def _persist_token_payload(
        self,
        payload: dict[str, Any],
        preserve_refresh_token: bool,
    ) -> None:
        existing = self.token_store.load() or {}
        expires_in = int(payload.get("expires_in", 0) or 0)
        token_payload = {
            "access_token": payload.get("access_token"),
            "refresh_token": payload.get("refresh_token") or (
                existing.get("refresh_token") if preserve_refresh_token else None
            ),
            "scope": payload.get("scope") or existing.get("scope") or " ".join(self.config.scopes),
            "token_type": payload.get("token_type") or existing.get("token_type") or "Bearer",
            "expires_at": int(time.time()) + expires_in if expires_in > 0 else existing.get("expires_at"),
            "updated_at": int(time.time()),
        }

        if not token_payload.get("refresh_token"):
            raise DriveConnectorError("Google OAuth did not return a refresh token")

        self.token_store.save(token_payload)

    def _authorized_headers(self) -> dict[str, str]:
        token = self._valid_access_token()
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        }

    def _valid_access_token(self) -> str:
        token_payload = self.token_store.load()
        if token_payload is None:
            raise DriveConnectorNotAuthenticated("Google Drive is not authenticated yet")

        access_token = str(token_payload.get("access_token", ""))
        expires_at = int(token_payload.get("expires_at", 0) or 0)
        refresh_token = str(token_payload.get("refresh_token", ""))

        if access_token and expires_at > int(time.time()) + 60:
            return access_token

        if not refresh_token:
            raise DriveConnectorNotAuthenticated("Google Drive refresh token is missing")

        response = httpx.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": self.config.client_id,
                "client_secret": self.config.client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=30,
        )
        response.raise_for_status()
        payload = response.json()
        self._persist_token_payload(payload, preserve_refresh_token=True)
        refreshed = self.token_store.load() or {}
        refreshed_access_token = str(refreshed.get("access_token", ""))
        if not refreshed_access_token:
            raise DriveConnectorError("Google OAuth refresh succeeded without an access token")
        return refreshed_access_token

    def _drive_get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            response = httpx.get(
                f"{GOOGLE_DRIVE_BASE_URL}{path}",
                headers=self._authorized_headers(),
                params=params,
                timeout=60,
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as exc:
            raise DriveConnectorError(f"Google Drive API request failed: {exc}") from exc

    def _sheets_get(self, path: str, params: Any = None) -> dict[str, Any]:
        try:
            response = httpx.get(
                f"{GOOGLE_SHEETS_BASE_URL}{path}",
                headers=self._authorized_headers(),
                params=params,
                timeout=60,
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPError as exc:
            raise DriveConnectorError(f"Google Sheets API request failed: {exc}") from exc

    def _get_drive_file(self, file_id: str) -> dict[str, Any]:
        return self._drive_get(
            f"/files/{file_id}",
            params={
                "fields": "id,name,mimeType,modifiedTime,size,parents,webViewLink",
                "supportsAllDrives": "true",
            },
        )

    def _ensure_folder_in_scope(self, folder_id: str) -> None:
        metadata = self._get_drive_file(folder_id)
        if metadata.get("mimeType") != FOLDER_MIME:
            raise DriveConnectorError("Requested Drive item is not a folder")
        if not self._file_is_within_scope(folder_id, metadata=metadata) and folder_id != self.config.allowed_folder_id:
            raise DriveConnectorError("Requested folder is outside the allowed Drive folder")

    def _file_is_within_scope(self, file_id: str, metadata: dict[str, Any] | None = None) -> bool:
        if file_id == self.config.allowed_folder_id:
            return True

        current = metadata or self._get_drive_file(file_id)
        visited: set[str] = set()

        while current:
            current_id = str(current.get("id", ""))
            if not current_id or current_id in visited:
                return False
            visited.add(current_id)

            parents = current.get("parents") or []
            if self.config.allowed_folder_id in parents:
                return True
            if not parents:
                return False

            parent_id = str(parents[0])
            if parent_id == self.config.allowed_folder_id:
                return True
            current = self._get_drive_file(parent_id)

        return False

    def _mime_filter_for_kind(self, kind: str) -> str:
        normalized = kind.strip().lower()
        if normalized in {"", "any"}:
            return ""
        if normalized == "folder":
            return f"mimeType = '{FOLDER_MIME}'"
        if normalized == "spreadsheet":
            mime_parts = [f"mimeType = '{GOOGLE_SHEET_MIME}'"] + [
                f"mimeType = '{mime_type}'" for mime_type in sorted(EXCEL_MIME_TYPES)
            ]
            return f"({' or '.join(mime_parts)})"
        if normalized == "pdf":
            return "mimeType = 'application/pdf'"
        if normalized == "document":
            return "mimeType = 'application/vnd.google-apps.document'"
        raise DriveConnectorError(f"Unsupported search kind: {kind}")

    def _load_excel_workbook(self, file_id: str):
        response = httpx.get(
            f"{GOOGLE_DRIVE_BASE_URL}/files/{file_id}",
            headers=self._authorized_headers(),
            params={"alt": "media", "supportsAllDrives": "true"},
            timeout=120,
        )
        response.raise_for_status()
        workbook = load_workbook(filename=BytesIO(response.content), read_only=True, data_only=True)
        return workbook


def get_drive_connector_client() -> DriveConnectorClient:
    client = DriveConnectorClient.from_env()
    if client is None:
        raise DriveConnectorNotConfigured("Google Drive connector is not configured")
    return client
