from __future__ import annotations

import json
from typing import Any

from .client import (
    DriveConnectorError,
    DriveConnectorNotAuthenticated,
    DriveConnectorNotConfigured,
    get_drive_connector_client,
)


def is_drive_tools_available() -> bool:
    try:
        client = get_drive_connector_client()
    except DriveConnectorNotConfigured:
        return False

    status = client.status()
    return bool(status.get("authenticated"))


def get_drive_tool_definitions() -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "name": "drive_search_files",
            "description": (
                "Searches the configured Google Drive folder for files by name. "
                "Use this first when the user refers to a spreadsheet or source file by topic, not by exact file ID."
            ),
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Part of the file name to search for.",
                    },
                    "kind": {
                        "type": "string",
                        "enum": ["any", "spreadsheet", "folder", "pdf", "document"],
                        "description": "Optional file category filter.",
                    },
                    "max_results": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 20,
                        "description": "Maximum number of results to return.",
                    },
                },
                "required": ["query"],
            },
        },
        {
            "type": "function",
            "name": "drive_list_folder",
            "description": (
                "Lists the direct contents of the configured Google Drive folder or one of its subfolders. "
                "Use this when the user refers to a known folder structure."
            ),
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "folder_id": {
                        "type": "string",
                        "description": "Optional Drive folder ID. Omit to list the configured root folder.",
                    },
                    "page_size": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 100,
                        "description": "Maximum number of items to return.",
                    },
                },
            },
        },
        {
            "type": "function",
            "name": "drive_list_spreadsheet_tabs",
            "description": (
                "Lists the sheet tabs of a Google Sheet or Excel workbook. "
                "Use this before reading when the correct tab name is not obvious."
            ),
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "file_id": {
                        "type": "string",
                        "description": "Drive file ID of the spreadsheet.",
                    },
                },
                "required": ["file_id"],
            },
        },
        {
            "type": "function",
            "name": "drive_read_spreadsheet",
            "description": (
                "Reads tabular data from a Google Sheet or Excel workbook inside the configured Drive folder. "
                "Use this for spreadsheet questions instead of guessing."
            ),
            "parameters": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "file_id": {
                        "type": "string",
                        "description": "Drive file ID of the spreadsheet to read.",
                    },
                    "sheet_name": {
                        "type": "string",
                        "description": "Optional tab name. Omit to use the first sheet.",
                    },
                    "cell_range": {
                        "type": "string",
                        "description": "Optional A1 notation range such as Sheet1!A1:G50.",
                    },
                    "max_rows": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 1000,
                        "description": "Maximum number of rows to read when cell_range is not given.",
                    },
                    "max_cols": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 100,
                        "description": "Maximum number of columns to read when cell_range is not given.",
                    },
                },
                "required": ["file_id"],
            },
        },
    ]


def run_drive_tool(name: str, arguments: dict[str, Any]) -> str:
    try:
        client = get_drive_connector_client()
        if name == "drive_search_files":
            payload = client.search_files(
                query=str(arguments.get("query", "")),
                kind=str(arguments.get("kind", "any")),
                max_results=int(arguments.get("max_results", 10)),
            )
            return json.dumps({"results": payload}, ensure_ascii=False)

        if name == "drive_list_folder":
            payload = client.list_folder(
                folder_id=arguments.get("folder_id"),
                page_size=int(arguments.get("page_size", 50)),
            )
            return json.dumps({"items": payload}, ensure_ascii=False)

        if name == "drive_list_spreadsheet_tabs":
            payload = client.list_spreadsheet_tabs(file_id=str(arguments.get("file_id", "")))
            return json.dumps(payload, ensure_ascii=False)

        if name == "drive_read_spreadsheet":
            payload = client.read_spreadsheet(
                file_id=str(arguments.get("file_id", "")),
                sheet_name=arguments.get("sheet_name"),
                cell_range=arguments.get("cell_range"),
                max_rows=int(arguments.get("max_rows", 200)),
                max_cols=int(arguments.get("max_cols", 26)),
            )
            return json.dumps(payload, ensure_ascii=False)

        raise DriveConnectorError(f"Unsupported Drive tool: {name}")
    except (DriveConnectorError, DriveConnectorNotAuthenticated, DriveConnectorNotConfigured) as exc:
        return json.dumps({"error": str(exc)}, ensure_ascii=False)
