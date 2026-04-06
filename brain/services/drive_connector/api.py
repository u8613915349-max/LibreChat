from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from .client import (
    DriveConnectorError,
    DriveConnectorNotAuthenticated,
    DriveConnectorNotConfigured,
    get_drive_connector_client,
)


def _client_or_503():
    try:
        return get_drive_connector_client()
    except DriveConnectorNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


def _raise_drive_http_error(exc: DriveConnectorError) -> None:
    if isinstance(exc, DriveConnectorNotAuthenticated):
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    raise HTTPException(status_code=400, detail=str(exc)) from exc


def mount_drive_connector(app) -> None:
    router = APIRouter(prefix="/drive", tags=["drive"])

    @router.get("/status")
    def drive_status():
        client = _client_or_503()
        return client.status()

    @router.get("/auth/start")
    def drive_auth_start(redirect: bool = Query(default=True)):
        client = _client_or_503()
        auth_url = client.create_auth_url()
        if redirect:
            return RedirectResponse(auth_url)
        return {"auth_url": auth_url}

    @router.get("/auth/callback")
    def drive_auth_callback(code: str | None = None, state: str | None = None, error: str | None = None):
        client = _client_or_503()
        if error:
            return HTMLResponse(
                f"<h2>Google Drive OAuth hiba</h2><p>{error}</p>",
                status_code=400,
            )
        if not code or not state:
            raise HTTPException(status_code=400, detail="Missing OAuth callback parameters")

        try:
            client.validate_state(state)
            client.exchange_code(code)
        except DriveConnectorError as exc:
            return HTMLResponse(
                f"<h2>Google Drive OAuth sikertelen</h2><p>{exc}</p>",
                status_code=400,
            )

        return HTMLResponse(
            "<h2>Google Drive sikeresen csatlakoztatva.</h2><p>Visszamehetsz a LibreChat felületre.</p>"
        )

    @router.post("/auth/disconnect")
    def drive_auth_disconnect():
        client = _client_or_503()
        client.disconnect()
        return {"ok": True}

    @router.get("/files/list")
    def drive_list_folder(folder_id: str | None = None, page_size: int = 50):
        client = _client_or_503()
        try:
            return {"items": client.list_folder(folder_id=folder_id, page_size=page_size)}
        except DriveConnectorError as exc:
            _raise_drive_http_error(exc)

    @router.get("/files/search")
    def drive_search_files(query: str, kind: str = "any", max_results: int = 10):
        client = _client_or_503()
        try:
            return {"results": client.search_files(query=query, kind=kind, max_results=max_results)}
        except DriveConnectorError as exc:
            _raise_drive_http_error(exc)

    @router.get("/files/{file_id}/metadata")
    def drive_file_metadata(file_id: str):
        client = _client_or_503()
        try:
            return client.get_file_metadata(file_id)
        except DriveConnectorError as exc:
            _raise_drive_http_error(exc)

    @router.get("/spreadsheets/{file_id}/tabs")
    def drive_spreadsheet_tabs(file_id: str):
        client = _client_or_503()
        try:
            return client.list_spreadsheet_tabs(file_id)
        except DriveConnectorError as exc:
            _raise_drive_http_error(exc)

    @router.get("/spreadsheets/{file_id}/read")
    def drive_spreadsheet_read(
        file_id: str,
        sheet_name: str | None = None,
        cell_range: str | None = None,
        max_rows: int = 200,
        max_cols: int = 26,
    ):
        client = _client_or_503()
        try:
            return client.read_spreadsheet(
                file_id=file_id,
                sheet_name=sheet_name,
                cell_range=cell_range,
                max_rows=max_rows,
                max_cols=max_cols,
            )
        except DriveConnectorError as exc:
            _raise_drive_http_error(exc)

    app.include_router(router)
