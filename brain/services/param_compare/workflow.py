from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import unquote, urlparse

from services.drive_connector.client import (
    DriveConnectorError,
    DriveConnectorNotAuthenticated,
    DriveConnectorNotConfigured,
    get_drive_connector_client,
)

from .artifact_store import ArtifactStore
from .excel_reader import WorkbookReader
from .extractors.excel_extractor import extract_excel_fields
from .extractors.web_extractor import extract_web_fields
from .logging import get_logger
from .matcher.canonicalizer import canonicalize_family_key, compare_normalized_values, normalize_text, pair_key
from .matcher.confidence import similarity, combined_score
from .matcher.field_semantics import canonical_param_family, infer_field_family, is_family_key
from .matcher.matching_rules import MatchingRules
from .matcher.synonym_store import SynonymStore
from .models import FieldRecord, MatchCandidate, MatchRow, QuestionPayload, RunState, RunStatus, StartRequest, ResumeRequest, WorkflowResult
from .pdf_fetcher import PDFFetcher
from .reports.excel_report_builder import build_report
from .selectors import parse_chat_request, parse_user_decision
from .state_store import StateStore, utcnow_iso
from .web_fetcher import WebFetcher


logger = get_logger("brain.param_compare.workflow")
_CANONICAL_DECISIONS = {
    "yes",
    "no",
    "yes_and_save_synonym",
    "yes_this_time_only",
    "dont_ask_again_no_match",
    "continue",
}
_EXCEL_MIME_HINTS = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-excel",
    "application/vnd.ms-excel.sheet.macroenabled.12",
)
_EXCEL_EXTENSIONS = (".xlsx", ".xls", ".xlsm", ".xlsb")
_COMPATIBLE_FAMILY_TARGETS = {
    frozenset({"weight_single_kg", "weight_net_kg"}): "weight_net_kg",
}
_GOOGLE_SHEETS_URL_RE = re.compile(
    r"https?://docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]+)[^\s]*",
    flags=re.IGNORECASE,
)
_GOOGLE_SHEET_ID_RE = re.compile(r"\b([A-Za-z0-9_-]{25,})\b")
_GID_RE = re.compile(r"(?:[?#&]gid=)(\d+)")


def _is_web_snapshot_pdf_url(url: str | None) -> bool:
    if not isinstance(url, str) or not url:
        return False

    parsed = urlparse(url)
    filename = unquote((parsed.path or "").rsplit("/", 1)[-1]).strip().lower()
    if not filename.endswith(".pdf"):
        return False

    return filename.startswith("web-") or "nyomtatasra" in filename


def _clone_pdf_fields_as_web(pdf_fields: List[FieldRecord]) -> List[FieldRecord]:
    return [
        field.model_copy(
            update={
                "source_type": "web",
                "source_label": "Web PDF",
            }
        )
        for field in pdf_fields
    ]


def _compatible_family_target(left_key: str, right_key: str) -> str | None:
    if left_key == right_key:
        return left_key
    return _COMPATIBLE_FAMILY_TARGETS.get(frozenset({left_key, right_key}))


def _resolve_group_compatible_family_key(key: str, present_keys: set[str]) -> str:
    for compatible_keys, target in _COMPATIBLE_FAMILY_TARGETS.items():
        if key in compatible_keys and target in present_keys:
            return target
    return key


def _friendly_drive_resolution_error_message(exc: DriveConnectorError) -> str:
    message = str(exc)
    if any(fragment in message for fragment in ("Network is unreachable", "Connection refused", "timed out")):
        return (
            "A Google Drive most nem érhető el a brain szolgáltatásból. "
            "Ellenőrizd, hogy a futó brain példány válaszol-e, majd próbáld újra."
        )
    return f"Nem sikerült elérni a Google Drive-ot: {message}"


def _drive_resolution_error(exc: DriveConnectorError) -> Dict[str, Any]:
    return {
        "resolve_error": "google_drive_unavailable",
        "resolve_error_message": _friendly_drive_resolution_error_message(exc),
    }


def _missing_sheet_source_error(selected_items: List[str]) -> Dict[str, Any]:
    selected_label = ", ".join(str(item).strip() for item in selected_items if str(item).strip())
    if selected_label:
        return {
            "resolve_error": "google_sheet_not_found",
            "resolve_error_message": (
                "Nem találtam a Google Drive-ban olyan Google Sheet forrást, "
                f"ami tartalmazza a kiválasztott lapot: {selected_label}."
            ),
        }
    return {
        "resolve_error": "google_sheet_not_found",
        "resolve_error_message": (
            "Nem találtam a Google Drive-ban olyan Google Sheet forrást, "
            "ami megfelel a kiválasztott lapnak."
        ),
    }


def _explicit_sheet_source_error(message: str, reason: str = "explicit_google_sheet_error") -> Dict[str, Any]:
    return {
        "resolve_error": reason,
        "resolve_error_message": message,
    }


def _friendly_explicit_sheet_error_message(exc: DriveConnectorError) -> str:
    message = str(exc)
    lowered = message.lower()
    if any(fragment in lowered for fragment in ("not found", "404", "outside the allowed drive folder")):
        return "Nem sikerült elérni a megadott Google Sheetet. Ellenőrizd a Spreadsheet ID-t és a hozzáférést."
    if any(fragment in message for fragment in ("Network is unreachable", "Connection refused", "timed out")):
        return (
            "A megadott Google Sheet jelenleg nem érhető el a brain szolgáltatásból. "
            "Ellenőrizd a Google Drive kapcsolatot, majd próbáld újra."
        )
    return f"Nem sikerült elérni a megadott Google Sheetet: {message}"


def _parse_google_sheet_source(source: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    if not isinstance(source, str) or not source.strip():
        return None, None

    text = source.strip()
    url_match = _GOOGLE_SHEETS_URL_RE.search(text)
    if url_match:
        gid_match = _GID_RE.search(url_match.group(0))
        return url_match.group(1), (gid_match.group(1) if gid_match else None)

    if _GOOGLE_SHEET_ID_RE.fullmatch(text) and any(ch.isalpha() for ch in text):
        return text, None
    return None, None


class ParamCompareWorkflow:
    def __init__(self) -> None:
        base_dir = os.path.dirname(__file__)
        config_dir = os.path.join(base_dir, "config")
        self.state = StateStore()
        self.artifacts = ArtifactStore()
        self.reader = WorkbookReader(os.path.join(config_dir, "sheet_profiles.json"))
        self.rules = MatchingRules(
            os.path.join(config_dir, "synonyms.json"),
            os.path.join(config_dir, "protected_pairs.json"),
            os.path.join(config_dir, "rules.json"),
        )
        self.synonyms = SynonymStore(os.path.join(config_dir, "synonyms.json"), state_store=self.state)
        self.web_fetcher = WebFetcher()
        self.pdf_fetcher = PDFFetcher()

    def start(self, req: StartRequest) -> WorkflowResult:
        selection_mode = req.selection_mode
        selected_items = req.selected_items
        implicit_mode, implicit_items, decision_text = parse_chat_request(req.user_request_text)
        if not selection_mode and implicit_mode:
            selection_mode = implicit_mode
            selected_items = implicit_items

        waiting = self.state.get_active_waiting_run(req.conversation_id)
        if waiting and decision_text:
            return self.resume(ResumeRequest(conversation_id=req.conversation_id, user_request_text=req.user_request_text, decision=decision_text))

        if not selection_mode:
            return WorkflowResult(status="error", message="Nem sikerült felismerni, mire induljon a futás.")

        file_ref = self._resolve_input_file(
            req.input_file_path,
            req.attachments,
            req.user_id,
            selection_mode=selection_mode,
            selected_items=selected_items,
            explicit_spreadsheet_source=req.explicit_spreadsheet_source,
            explicit_sheet_gid=req.explicit_sheet_gid,
        )
        if file_ref.get("resolve_error_message"):
            return WorkflowResult(status="error", message=str(file_ref["resolve_error_message"]))
        if not file_ref.get("path") and file_ref.get("source_type") != "google_sheet":
            return WorkflowResult(status="error", message="Nem találom a feltöltött forrás Excel vagy Google Sheet elérési útját.")
        logger.info(
            "param_compare input file resolved: conversation_id=%s source=%s source_type=%s file_id=%s path=%s",
            req.conversation_id,
            file_ref.get("source"),
            file_ref.get("source_type", "file"),
            file_ref.get("file_id") or (file_ref.get("attachment") or {}).get("file_id"),
            file_ref.get("path"),
        )

        run_id = str(uuid.uuid4())
        input_file_ref = dict(file_ref)
        if file_ref.get("path"):
            saved_input = self.artifacts.save_input_file(run_id, str(file_ref["path"]))
            input_file_ref = {"path": saved_input, **{k: v for k, v in file_ref.items() if k != "path"}}
        run = RunState(
            run_id=run_id,
            conversation_id=req.conversation_id,
            user_request_text=req.user_request_text,
            input_file_ref=input_file_ref,
            selection_mode=selection_mode,
            selected_items=selected_items,
            status=RunStatus.VALIDATING_INPUT,
            created_at=utcnow_iso(),
            updated_at=utcnow_iso(),
        )
        self.state.create_run(run)
        products = self._iter_products_from_input_ref(input_file_ref, selection_mode, selected_items)
        if not products:
            self.state.update_run(run_id, {"status": RunStatus.FAILED.value, "error": "No products matched selection"})
            return WorkflowResult(run_id=run_id, status="error", message="Nem találtam feldolgozható terméket a kiválasztás alapján.")
        self.state.append_event(run_id, "products_selected", {"count": len(products), "selection_mode": selection_mode, "selected_items": selected_items})
        return self._process(run, products, start_index=0)

    def resume(self, req: ResumeRequest) -> WorkflowResult:
        run = self.state.get_active_waiting_run(req.conversation_id)
        if not run:
            return WorkflowResult(status="error", message="Nincs függőben lévő kérdés ehhez a beszélgetéshez.")
        raw_decision = (req.decision or req.user_request_text or "").strip()
        decision = raw_decision if raw_decision in _CANONICAL_DECISIONS else parse_user_decision(raw_decision)
        if decision == "unknown":
            return WorkflowResult(run_id=run.run_id, status="waiting", message="Válaszolj így: igen / nem / igen és mentsd szinonimának / csak erre az esetre igen", question=run.current_question)
        self._apply_user_decision(run, decision)
        products = self._iter_products_from_input_ref(run.input_file_ref, run.selection_mode, run.selected_items)
        return self._process(run, products, start_index=run.current_product_cursor, resuming=True)

    def _resolve_input_file(
        self,
        direct_path: Optional[str],
        attachments: List[Dict[str, Any]],
        user_id: Optional[str] = None,
        selection_mode: Optional[str] = None,
        selected_items: Optional[List[str]] = None,
        explicit_spreadsheet_source: Optional[str] = None,
        explicit_sheet_gid: Optional[str] = None,
    ) -> Dict[str, Any]:
        selected_items = selected_items or []
        implicit_sheet_file_id, implicit_sheet_gid = _parse_google_sheet_source(direct_path)
        effective_explicit_sheet_source = explicit_spreadsheet_source
        effective_explicit_sheet_gid = explicit_sheet_gid
        if effective_explicit_sheet_source is None and implicit_sheet_file_id is not None:
            effective_explicit_sheet_source = direct_path
            if effective_explicit_sheet_gid is None:
                effective_explicit_sheet_gid = implicit_sheet_gid

        if effective_explicit_sheet_source:
            return self._resolve_explicit_google_sheet_input(
                source=effective_explicit_sheet_source,
                explicit_gid=effective_explicit_sheet_gid,
                selection_mode=selection_mode,
                selected_items=selected_items,
            )

        if direct_path and os.path.exists(direct_path):
            return {"path": direct_path, "source": "direct_path"}

        resolved_attachments: List[Dict[str, Any]] = list(attachments)
        for att in attachments:
            nested_file = att.get("file")
            if isinstance(nested_file, dict):
                resolved_attachments.append(nested_file)

        for att in resolved_attachments:
            for key in ["path", "local_path", "file_path", "tmp_path"]:
                value = att.get(key)
                if value and os.path.exists(value):
                    return {"path": value, "source": key, "attachment": att}
            for file_key in ("file_id", "fileId", "id"):
                file_id = att.get(file_key)
                if isinstance(file_id, str) and file_id:
                    resolved = self._resolve_by_file_id(file_id, att)
                    if resolved:
                        return resolved
            for key in ["url", "download_url", "href", "filepath"]:
                value = att.get(key)
                if isinstance(value, str) and value:
                    if value.startswith("http://") or value.startswith("https://") or value.startswith("/"):
                        return {"path": self._download_via_resolver(value), "source": key, "attachment": att}

        native_sheet = self._resolve_google_sheet_input(
            selection_mode=selection_mode,
            selected_items=selected_items,
        )
        if native_sheet:
            return native_sheet

        if selection_mode == "sheet" and selected_items:
            return _missing_sheet_source_error(selected_items)

        if user_id:
            fallback = self._resolve_recent_user_excel(user_id)
            if fallback:
                logger.warning(
                    "param_compare used recent-user-excel fallback: user_id=%s source=%s",
                    user_id,
                    fallback.get("source"),
                )
                return fallback
        return {}

    def _resolve_explicit_google_sheet_input(
        self,
        source: str,
        explicit_gid: Optional[str],
        selection_mode: Optional[str],
        selected_items: List[str],
    ) -> Dict[str, Any]:
        file_id, parsed_gid = _parse_google_sheet_source(source)
        effective_gid = explicit_gid or parsed_gid
        if not file_id:
            return _explicit_sheet_source_error(
                "Nem sikerült Spreadsheet ID-t kiolvasni a megadott Google Sheets forrásból.",
                reason="google_sheet_invalid_source",
            )

        try:
            client = get_drive_connector_client()
        except DriveConnectorNotConfigured:
            return _explicit_sheet_source_error(
                "A megadott Google Sheet nem nyitható meg, mert a Google Drive kapcsolat nincs beállítva.",
                reason="google_sheet_unavailable",
            )
        except DriveConnectorNotAuthenticated:
            return _explicit_sheet_source_error(
                "A megadott Google Sheet nem nyitható meg, mert a Google Drive kapcsolat nincs hitelesítve.",
                reason="google_sheet_unavailable",
            )
        except DriveConnectorError as exc:
            logger.warning("param_compare explicit google sheet client init failed: %s", exc)
            return _explicit_sheet_source_error(
                _friendly_explicit_sheet_error_message(exc),
                reason="google_sheet_unavailable",
            )

        try:
            tabs_payload = client.list_spreadsheet_tabs(file_id)
        except DriveConnectorError as exc:
            logger.warning("param_compare explicit google sheet tab discovery failed: file_id=%s error=%s", file_id, exc)
            return _explicit_sheet_source_error(
                _friendly_explicit_sheet_error_message(exc),
                reason="google_sheet_unavailable",
            )

        tabs = [
            tab for tab in tabs_payload.get("tabs", [])
            if isinstance(tab, dict) and isinstance(tab.get("title"), str) and tab.get("title")
        ]
        if not tabs:
            return _explicit_sheet_source_error(
                "A megadott Google Sheetben nem találtam elérhető munkalapot.",
                reason="google_sheet_tab_not_found",
            )

        tab_resolution = self._resolve_explicit_google_sheet_tabs(
            tabs=tabs,
            selection_mode=selection_mode,
            selected_items=selected_items,
            explicit_gid=effective_gid,
        )
        if tab_resolution.get("resolve_error_message"):
            return tab_resolution

        file_meta = tabs_payload.get("file") or {"id": file_id}
        tab_names = [str(tab.get("title")) for tab in tabs]
        return {
            "source": "explicit_google_sheet",
            "source_type": "google_sheet",
            "file_id": file_id,
            "name": file_meta.get("name"),
            "mimeType": file_meta.get("mimeType"),
            "webViewLink": file_meta.get("webViewLink"),
            "tab_names": tab_names,
            "target_tabs": list(tab_resolution.get("target_tabs", [])),
            "sheet_gid": effective_gid,
        }

    def _resolve_explicit_google_sheet_tabs(
        self,
        tabs: List[Dict[str, Any]],
        selection_mode: Optional[str],
        selected_items: List[str],
        explicit_gid: Optional[str],
    ) -> Dict[str, Any]:
        tab_names = [str(tab.get("title")) for tab in tabs if tab.get("title")]

        if explicit_gid:
            for tab in tabs:
                sheet_id = tab.get("sheet_id", tab.get("sheetId"))
                if sheet_id is not None and str(sheet_id) == str(explicit_gid):
                    return {"target_tabs": [str(tab.get("title"))], "selected_by": "gid"}

        if selection_mode == "sheet":
            normalized_selected = {
                normalize_text(str(item))
                for item in selected_items
                if normalize_text(str(item))
            }
            exact_matches = [
                tab_name
                for tab_name in tab_names
                if normalize_text(tab_name) in normalized_selected
            ]
            if len(exact_matches) == 1:
                return {"target_tabs": exact_matches, "selected_by": "exact_sheet_name"}
            if len(exact_matches) > 1:
                return _explicit_sheet_source_error(
                    "A megadott Google Sheetben több lehetséges lap is illik a kérésre: "
                    + ", ".join(exact_matches)
                    + ". Pontosítsd a lap nevét vagy add meg a gid-t.",
                    reason="google_sheet_tab_ambiguous",
                )

            ambiguous_tabs = self._ambiguous_explicit_google_sheet_tabs(tab_names, selected_items)
            if len(ambiguous_tabs) > 1:
                return _explicit_sheet_source_error(
                    "A megadott Google Sheetben több lehetséges lap is illik a kérésre: "
                    + ", ".join(ambiguous_tabs)
                    + ". Pontosítsd a lap nevét vagy add meg a gid-t.",
                    reason="google_sheet_tab_ambiguous",
                )

            resolved_tabs = self.reader.resolve_sheet_targets(tab_names, selected_items)
            if len(resolved_tabs) == 1:
                return {"target_tabs": resolved_tabs, "selected_by": "sheet_name"}
            if len(resolved_tabs) > 1:
                return _explicit_sheet_source_error(
                    "A megadott Google Sheetben több lehetséges lap is illik a kérésre: "
                    + ", ".join(resolved_tabs)
                    + ". Pontosítsd a lap nevét vagy add meg a gid-t.",
                    reason="google_sheet_tab_ambiguous",
                )

            selected_label = ", ".join(str(item).strip() for item in selected_items if str(item).strip())
            if selected_label:
                return _explicit_sheet_source_error(
                    f"A megadott Google Sheetben nem találtam a kéréshez illő lapot: {selected_label}.",
                    reason="google_sheet_tab_not_found",
                )
            return _explicit_sheet_source_error(
                "A megadott Google Sheetben nem találtam a kéréshez illő lapot.",
                reason="google_sheet_tab_not_found",
            )

        target_tabs = self._target_tabs_for_native_sheet(tab_names, selection_mode or "all", selected_items)
        if target_tabs:
            return {"target_tabs": target_tabs, "selected_by": "profile"}

        return _explicit_sheet_source_error(
            "A megadott Google Sheetben nem találtam feldolgozható lapot.",
            reason="google_sheet_tab_not_found",
        )

    def _ambiguous_explicit_google_sheet_tabs(self, tab_names: List[str], selected_items: List[str]) -> List[str]:
        ambiguous: List[str] = []
        seen: set[str] = set()
        normalized_tabs = [(tab_name, normalize_text(tab_name)) for tab_name in tab_names if tab_name]

        for item in selected_items:
            target = normalize_text(str(item))
            if not target:
                continue

            item_matches = [
                tab_name
                for tab_name, normalized_tab in normalized_tabs
                if normalized_tab == target
                or normalized_tab.startswith(f"{target} ")
                or normalized_tab.endswith(f" {target}")
                or f" {target} " in normalized_tab
                or target in normalized_tab
            ]
            if len(item_matches) <= 1:
                continue
            for tab_name in item_matches:
                if tab_name in seen:
                    continue
                seen.add(tab_name)
                ambiguous.append(tab_name)

        return ambiguous

    def _iter_products_from_input_ref(
        self,
        input_ref: Dict[str, Any],
        selection_mode: str,
        selected_items: List[str],
    ) -> List[Any]:
        source_type = str(input_ref.get("source_type", ""))
        if source_type == "google_sheet":
            file_id = str(input_ref.get("file_id", ""))
            if not file_id:
                raise RuntimeError("Hiányzik a Google Sheet file_id.")

            client = get_drive_connector_client()
            target_tabs = [str(tab) for tab in input_ref.get("target_tabs", []) if isinstance(tab, str) and tab]
            if not target_tabs:
                available_tabs = [str(tab) for tab in input_ref.get("tab_names", []) if isinstance(tab, str) and tab]
                target_tabs = self._target_tabs_for_native_sheet(available_tabs, selection_mode, selected_items)
            grid = client.get_google_sheet_grid(file_id=file_id, sheet_names=target_tabs or None)
            return self.reader.iter_products_from_sheet_payloads(
                sheets=list(grid.get("sheets", [])),
                selection_mode=selection_mode,
                selected_items=selected_items,
            )

        path = input_ref.get("path")
        if isinstance(path, str) and path:
            return self.reader.iter_products(path, selection_mode, selected_items)
        return []

    def _resolve_google_sheet_input(
        self,
        selection_mode: Optional[str],
        selected_items: List[str],
    ) -> Dict[str, Any]:
        try:
            client = get_drive_connector_client()
        except (DriveConnectorNotConfigured, DriveConnectorNotAuthenticated):
            return {}
        except DriveConnectorError as exc:
            logger.warning("param_compare google sheet client init failed: %s", exc)
            return _drive_resolution_error(exc)

        explicit_file_id = os.getenv("PARAM_COMPARE_GOOGLE_SHEET_FILE_ID", "").strip()
        if explicit_file_id:
            resolved = self._build_google_sheet_ref(
                client=client,
                candidate={"id": explicit_file_id},
                selection_mode=selection_mode,
                selected_items=selected_items,
            )
            if resolved:
                return resolved

        max_results_raw = os.getenv("PARAM_COMPARE_GOOGLE_SHEET_MAX_RESULTS", "5").strip()
        try:
            max_results = max(1, min(int(max_results_raw), 50))
        except ValueError:
            max_results = 5

        try:
            candidates = client.list_google_sheets(max_results=max_results)
        except DriveConnectorError as exc:
            logger.warning("param_compare google sheet discovery failed: %s", exc)
            return _drive_resolution_error(exc)

        best_ref: Dict[str, Any] = {}
        best_error: Dict[str, Any] = {}
        best_score = 0
        for candidate in candidates:
            resolved = self._build_google_sheet_ref(
                client=client,
                candidate=candidate,
                selection_mode=selection_mode,
                selected_items=selected_items,
            )
            if resolved.get("resolve_error") and not best_error:
                best_error = resolved
                continue
            score = int(resolved.get("score", 0) or 0)
            if score <= best_score:
                continue
            if selection_mode == "sheet" and selected_items and score > 0:
                return resolved
            best_ref = resolved
            best_score = score

        if best_score > 0:
            return best_ref
        return best_error

    def _build_google_sheet_ref(
        self,
        client: Any,
        candidate: Dict[str, Any],
        selection_mode: Optional[str],
        selected_items: List[str],
    ) -> Dict[str, Any]:
        file_id = str(candidate.get("id", ""))
        if not file_id:
            return {}

        try:
            tabs_payload = client.list_spreadsheet_tabs(file_id)
        except DriveConnectorError as exc:
            logger.warning("param_compare google sheet tab discovery failed: file_id=%s error=%s", file_id, exc)
            return _drive_resolution_error(exc)

        tab_names = [
            str(tab.get("title"))
            for tab in tabs_payload.get("tabs", [])
            if isinstance(tab, dict) and isinstance(tab.get("title"), str) and tab.get("title")
        ]
        score = self._google_sheet_candidate_score(
            tab_names=tab_names,
            selection_mode=selection_mode,
            selected_items=selected_items,
            file_name=str((tabs_payload.get("file") or {}).get("name", candidate.get("name", ""))),
        )
        if score <= 0:
            return {}

        file_meta = tabs_payload.get("file") or candidate
        return {
            "source": "drive_google_sheet",
            "source_type": "google_sheet",
            "file_id": file_id,
            "name": file_meta.get("name"),
            "mimeType": file_meta.get("mimeType"),
            "webViewLink": file_meta.get("webViewLink"),
            "tab_names": tab_names,
            "score": score,
        }

    def _google_sheet_candidate_score(
        self,
        tab_names: List[str],
        selection_mode: Optional[str],
        selected_items: List[str],
        file_name: str,
    ) -> int:
        if not tab_names:
            return 0

        profile_matches = self.reader.resolve_sheet_targets(tab_names, self.reader.profile_sheet_names())
        if not profile_matches:
            return 0

        score = len(profile_matches) * 10
        if selection_mode == "sheet":
            selected_matches = self.reader.resolve_sheet_targets(tab_names, selected_items)
            if not selected_matches:
                return 0
            score += len(selected_matches) * 100

        normalized_name = normalize_text(file_name)
        if "adat" in normalized_name:
            score += 5
        if "muszaki" in normalized_name:
            score += 5
        return score

    def _target_tabs_for_native_sheet(
        self,
        available_tabs: List[str],
        selection_mode: str,
        selected_items: List[str],
    ) -> List[str]:
        forced_tabs_raw = os.getenv("PARAM_COMPARE_GOOGLE_SHEET_FORCE_TABS", "").strip()
        if forced_tabs_raw:
            forced_tabs = [tab.strip() for tab in forced_tabs_raw.split(",") if tab.strip()]
            resolved_forced_tabs = self.reader.resolve_sheet_targets(available_tabs, forced_tabs)
            if resolved_forced_tabs:
                return resolved_forced_tabs

        if selection_mode == "sheet":
            return self.reader.resolve_sheet_targets(available_tabs, selected_items)

        return self.reader.resolve_sheet_targets(available_tabs, self.reader.profile_sheet_names())

    def _download_via_resolver(self, url: str) -> str:
        import httpx, tempfile

        candidates: List[str] = []
        if url.startswith("http://") or url.startswith("https://"):
            candidates.append(url)
        elif url.startswith("/"):
            base_candidates = [
                os.getenv("LIBRECHAT_API_BASE_URL", "").rstrip("/"),
                os.getenv("LIBRECHAT_BASE_URL", "").rstrip("/"),
                "http://api:3080",
                "http://localhost:3080",
            ]
            for base in base_candidates:
                if base:
                    candidates.append(f"{base}{url}")
        else:
            candidates.append(url)

        headers = {}
        header_name = os.getenv("LIBRECHAT_FILE_AUTH_HEADER_NAME", "")
        header_value = os.getenv("LIBRECHAT_FILE_AUTH_HEADER_VALUE", "")
        if header_name and header_value:
            headers[header_name] = header_value
        timeout = float(os.getenv("PARAM_COMPARE_HTTP_TIMEOUT_S", "30"))
        last_error: Optional[Exception] = None

        with httpx.Client(timeout=timeout, headers=headers, follow_redirects=True) as client:
            for candidate in candidates:
                try:
                    r = client.get(candidate)
                    r.raise_for_status()
                    content_type = (r.headers.get("content-type") or "").lower()
                    suffix = self._suffix_for_download(candidate, content_type)
                    fd, path = tempfile.mkstemp(prefix="param_compare_", suffix=suffix)
                    with os.fdopen(fd, "wb") as f:
                        f.write(r.content)
                    return path
                except Exception as exc:
                    last_error = exc

        if last_error:
            raise last_error
        raise RuntimeError("Nem sikerült letölteni a forrás fájlt.")

    def _suffix_for_download(self, source: str, content_type: str) -> str:
        lowered = source.lower()
        for ext in _EXCEL_EXTENSIONS:
            if lowered.endswith(ext):
                return ext
        if any(hint in content_type for hint in _EXCEL_MIME_HINTS):
            return ".xlsx"
        return ".bin"

    def _resolve_by_file_id(self, file_id: str, attachment: Dict[str, Any]) -> Dict[str, Any]:
        candidates = self._candidate_file_db_names()

        for db_name in candidates:
            try:
                doc = self.state.client[db_name]["files"].find_one({"file_id": file_id}, {"_id": 0})
            except Exception:
                continue
            if not doc:
                continue

            filepath = doc.get("filepath")
            if isinstance(filepath, str) and filepath:
                if os.path.exists(filepath):
                    return {"path": filepath, "source": "file_id_db_filepath", "attachment": attachment, "file_id": file_id}
                if filepath.startswith("http://") or filepath.startswith("https://") or filepath.startswith("/"):
                    return {
                        "path": self._download_via_resolver(filepath),
                        "source": "file_id_db_filepath_url",
                        "attachment": attachment,
                        "file_id": file_id,
                    }

            user_id = doc.get("user") or attachment.get("user") or attachment.get("userId")
            if user_id:
                download_path = f"/api/files/download/{str(user_id)}/{file_id}"
                try:
                    return {
                        "path": self._download_via_resolver(download_path),
                        "source": "file_id_api_download",
                        "attachment": attachment,
                        "file_id": file_id,
                    }
                except Exception:
                    continue

        return {}

    def _candidate_file_db_names(self) -> List[str]:
        db_names = [
            self.state.db.name,
            os.getenv("LIBRECHAT_MONGO_DB", ""),
            "LibreChat",
            "librechat",
        ]
        candidates: List[str] = []
        for name in db_names:
            if isinstance(name, str) and name and name not in candidates:
                candidates.append(name)
        return candidates

    def _resolve_recent_user_excel(self, user_id: str) -> Dict[str, Any]:
        if not user_id:
            return {}

        max_age_minutes = int(os.getenv("PARAM_COMPARE_RECENT_FILE_MAX_AGE_MIN", "45"))
        now = datetime.now(timezone.utc)

        user_filters: List[Any] = [user_id]
        try:
            from bson import ObjectId

            user_filters.append(ObjectId(user_id))
        except Exception:
            pass

        def _parse_dt(value: Any) -> Optional[datetime]:
            if isinstance(value, datetime):
                return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
            if not isinstance(value, str) or not value:
                return None
            raw = value.strip()
            if raw.endswith("Z"):
                raw = raw[:-1] + "+00:00"
            try:
                parsed = datetime.fromisoformat(raw)
                return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
            except Exception:
                return None

        def _is_recent(doc: Dict[str, Any]) -> bool:
            ts = _parse_dt(doc.get("updatedAt")) or _parse_dt(doc.get("createdAt")) or _parse_dt(doc.get("created_at"))
            if ts is None:
                return False
            return (now - ts).total_seconds() <= max_age_minutes * 60

        for db_name in self._candidate_file_db_names():
            try:
                cursor = self.state.client[db_name]["files"].find(
                    {
                        "user": {"$in": user_filters},
                        "type": {"$in": list(_EXCEL_MIME_HINTS)},
                        "context": {"$in": ["message_attachment", "agents", "assistants"]},
                    },
                    {"_id": 0},
                ).sort("updatedAt", -1).limit(5)
            except Exception:
                continue

            for doc in cursor:
                if not _is_recent(doc):
                    continue
                filepath = doc.get("filepath")
                file_id = doc.get("file_id")
                if isinstance(filepath, str) and filepath:
                    if os.path.exists(filepath):
                        logger.info(
                            "param_compare recent-user-excel selected: db=%s file_id=%s updatedAt=%s path=%s",
                            db_name,
                            file_id,
                            doc.get("updatedAt"),
                            filepath,
                        )
                        return {
                            "path": filepath,
                            "source": "recent_user_excel_filepath",
                            "file_id": file_id,
                        }
                    if filepath.startswith("http://") or filepath.startswith("https://") or filepath.startswith("/"):
                        try:
                            logger.info(
                                "param_compare recent-user-excel selected via URL: db=%s file_id=%s updatedAt=%s url=%s",
                                db_name,
                                file_id,
                                doc.get("updatedAt"),
                                filepath,
                            )
                            return {
                                "path": self._download_via_resolver(filepath),
                                "source": "recent_user_excel_filepath_url",
                                "file_id": file_id,
                            }
                        except Exception:
                            continue
        return {}

    def _apply_user_decision(self, run: RunState, decision: str) -> None:
        cand = run.pending_match_candidate
        if not cand:
            return
        pair = pair_key(cand.left_name, cand.right_name)
        canonical_from_left = canonical_param_family(cand.left_name, cand.left_value or "")
        canonical_from_right = canonical_param_family(cand.right_name, cand.right_value or "")
        canonical = canonical_from_left or canonical_from_right or normalize_text(cand.left_name) or normalize_text(cand.right_name)
        if decision in {"yes", "yes_this_time_only"}:
            run.learned_decisions_for_this_run[pair] = "match"
        elif decision == "yes_and_save_synonym":
            run.learned_decisions_for_this_run[pair] = "match"
            self.synonyms.save_user_synonym(cand.left_name, cand.right_name, canonical)
        elif decision in {"no", "dont_ask_again_no_match"}:
            run.learned_decisions_for_this_run[pair] = "no_match"
        self.state.append_event(run.run_id, "user_decision", {
            "decision": decision,
            "left_name": cand.left_name,
            "right_name": cand.right_name,
            "canonical_key": canonical,
        })
        run.current_question = None
        run.pending_match_candidate = None
        run.status = RunStatus.RESUMING
        self.state.replace_run(run)

    def _process(self, run: RunState, products: List, start_index: int, resuming: bool = False) -> WorkflowResult:
        run.status = RunStatus.RESUMING if resuming else RunStatus.RUNNING
        self.state.replace_run(run)

        for idx in range(start_index, len(products)):
            product = products[idx]
            run.current_product_cursor = idx
            self.state.replace_run(run)
            self.state.append_event(run.run_id, "product_started", {"sku": product.sku, "sheet": product.sheet_name})
            try:
                match_rows, question = self._process_product(run, product)
            except Exception as exc:
                self.state.append_event(run.run_id, "product_error", {"sku": product.sku, "error": str(exc)})
                run.processed_results.append(MatchRow(
                    sku=product.sku,
                    product_name=product.product_name,
                    canonical_key="__product_error__",
                    status="MISSING_IN_WEB",
                    notes=str(exc),
                ).model_dump())
                continue

            run.processed_results.extend([m.model_dump() if isinstance(m, MatchRow) else m for m in match_rows])

            if question:
                run.current_question = question
                run.pending_match_candidate = MatchCandidate(
                    left_source=question.left_source,
                    right_source=question.right_source,
                    left_name=question.left_name,
                    right_name=question.right_name,
                    left_value=question.left_value,
                    right_value=question.right_value,
                    score=0.0,
                    decision="ASK_USER",
                )
                run.status = RunStatus.WAITING_USER_DECISION
                self.state.replace_run(run)
                self.state.save_question(run.run_id, question)
                return WorkflowResult(
                    run_id=run.run_id,
                    status="waiting_for_user",
                    message=question.prompt,
                    question=question,
                )

        output_path = self.artifacts.output_report_path(run.run_id)
        questions = list(self.state.db.param_compare_questions.find({"run_id": run.run_id}, {"_id": 0}))
        events = list(self.state.db.param_compare_events.find({"run_id": run.run_id, "event_type": "user_decision"}, {"_id": 0, "payload": 1}))
        decisions = [e["payload"] for e in events]
        summary = self._summarize(run.processed_results)
        build_report(output_path, run.processed_results, questions, decisions, summary)
        run.output_file_ref = {"path": output_path, "download_url": self.artifacts.download_url(run.run_id)}
        run.summary = summary
        run.status = RunStatus.DONE
        self.state.replace_run(run)
        self.state.append_event(run.run_id, "output_ready", run.output_file_ref)
        return WorkflowResult(
            run_id=run.run_id,
            status="done",
            message="Elkészült a paraméter-összehasonlítás.",
            download_url=self.artifacts.download_url(run.run_id),
            summary=summary,
        )

    def _summarize(self, rows: List[dict]) -> Dict[str, int]:
        total = len(rows)
        mismatches = sum(1 for r in rows if r.get("status") == "MISMATCH")
        missing = sum(1 for r in rows if str(r.get("status", "")).startswith("MISSING"))
        confirmed = sum(1 for r in rows if str(r.get("status", "")).startswith("USER_CONFIRMED"))
        return {
            "rows_total": total,
            "mismatches": mismatches,
            "missing": missing,
            "user_confirmed": confirmed,
        }

    def _process_product(self, run: RunState, product) -> Tuple[List[MatchRow], Optional[QuestionPayload]]:
        excel_fields = extract_excel_fields(product)
        web_fields = []
        pdf_fields = []

        if product.web_url:
            html, method = self.web_fetcher.fetch(product.web_url)
            self.state.append_event(run.run_id, "web_fetch", {"sku": product.sku, "method": method, "url": product.web_url})
            web_fields = extract_web_fields(html)
        if product.pdf_url:
            pdf_fields, method = self.pdf_fetcher.extract_fields(product.pdf_url)
            self.state.append_event(run.run_id, "pdf_fetch", {"sku": product.sku, "method": method, "url": product.pdf_url})
            if not web_fields and _is_web_snapshot_pdf_url(product.pdf_url):
                web_fields = _clone_pdf_fields_as_web(pdf_fields)
                self.state.append_event(
                    run.run_id,
                    "web_surrogate_from_pdf",
                    {"sku": product.sku, "url": product.pdf_url, "fields": len(web_fields)},
                )

        return self._match_fields(run, product, excel_fields, web_fields, pdf_fields)

    def _canonical(self, field: FieldRecord) -> str:
        if field.canonical_key:
            return canonicalize_family_key(field.canonical_key) or field.canonical_key
        if field.family:
            return canonicalize_family_key(field.family) or field.family
        inferred_family = canonical_param_family(field.raw_name, field.raw_value)
        if inferred_family:
            return inferred_family
        via_synonym = self.synonyms.canonical_for(field.raw_name)
        if via_synonym:
            return canonicalize_family_key(via_synonym) or via_synonym
        return field.normalized_name

    def _build_field_groups(self, fields: List[FieldRecord], present_keys: set[str] | None = None) -> Dict[str, List[FieldRecord]]:
        resolved_present_keys = present_keys or {
            canonicalize_family_key(field.canonical_key or field.family) or field.normalized_name
            for field in fields
        }
        out: Dict[str, List[FieldRecord]] = {}
        for field in fields:
            key = canonicalize_family_key(field.canonical_key or field.family) or field.normalized_name
            key = _resolve_group_compatible_family_key(key, resolved_present_keys)
            bucket = out.get(key)
            if bucket is None:
                out[key] = [field]
                continue
            bucket.append(field)
        for key, bucket in out.items():
            bucket.sort(key=self._field_rank, reverse=True)
        return out

    def _select_best_field(self, candidates: List[FieldRecord], anchors: List[FieldRecord]) -> Optional[FieldRecord]:
        if not candidates:
            return None
        if not anchors:
            return candidates[0]

        for candidate in candidates:
            if any(self._values_match([candidate, anchor]) for anchor in anchors):
                return candidate

        if len(candidates) == 1:
            return candidates[0]
        return None

    def _field_rank(self, field: FieldRecord) -> Tuple[float, int, int]:
        bonus = 0
        key = field.canonical_key or field.family or ""
        normalized_value = field.normalized_value or ""
        if key == "baseplate_angle_deg":
            multiplier = re.search(r"(\d+)x0-\d+(?:\.\d+)?deg", normalized_value)
            if multiplier:
                bonus += int(multiplier.group(1))
        return (field.confidence, bonus, len(str(field.raw_name or "")))

    def _values_match(self, fields: List[FieldRecord]) -> bool:
        canonical_keys = {
            canonicalize_family_key(field.canonical_key or field.family)
            for field in fields
            if field and (field.canonical_key or field.family)
        }
        canonical_key = next(iter(canonical_keys), None) if len(canonical_keys) == 1 else None
        values = [f.normalized_value for f in fields if f and f.normalized_value]
        return compare_normalized_values(canonical_key, [value for value in values if isinstance(value, str)])

    def _is_family_conflict(self, left_key: str, right_key: str) -> bool:
        if not is_family_key(left_key) or not is_family_key(right_key):
            return False
        if _compatible_family_target(left_key, right_key):
            return False
        return True

    def _decision_for_candidate(self, left: FieldRecord, right: FieldRecord) -> Tuple[str, float]:
        left_key = canonicalize_family_key(left.canonical_key or left.family) or left.normalized_name
        right_key = canonicalize_family_key(right.canonical_key or right.family) or right.normalized_name
        if self.rules.is_protected_pair(left_key, right_key):
            return "AUTO_NO_MATCH", 0.0
        if self._is_family_conflict(left_key, right_key):
            return "AUTO_NO_MATCH", 0.0

        comparison_key = _compatible_family_target(left_key, right_key)
        family_match = bool(comparison_key and is_family_key(comparison_key))
        unit_match = (left.unit == right.unit) if left.unit or right.unit else False
        value_shape_match = left.value_type == right.value_type
        exact_value_match = bool(
            left.normalized_value
            and right.normalized_value
            and compare_normalized_values(comparison_key if family_match else None, [left.normalized_value, right.normalized_value])
        )
        name_score = similarity(left.raw_name, right.raw_name)
        score = combined_score(
            name_score=name_score,
            unit_match=unit_match,
            value_shape_match=value_shape_match,
            exact_value_match=exact_value_match,
            family_match=family_match,
        )

        if family_match and exact_value_match:
            return "AUTO_MATCH", max(score, 0.98)
        if family_match and unit_match and value_shape_match and name_score >= self.rules.ask_user_threshold:
            return "ASK_USER", score
        if score >= self.rules.ask_user_threshold and unit_match and value_shape_match:
            return "ASK_USER", score
        return "AUTO_NO_MATCH", score

    def _match_fields(self, run: RunState, product, excel_fields: List[FieldRecord], web_fields: List[FieldRecord], pdf_fields: List[FieldRecord]) -> Tuple[List[MatchRow], Optional[QuestionPayload]]:
        for f in excel_fields + web_fields + pdf_fields:
            f.canonical_key = self._canonical(f)
            inferred_family = canonical_param_family(f.raw_name, f.raw_value)
            if inferred_family:
                f.family = inferred_family
            elif f.family:
                f.family = canonicalize_family_key(f.family)

        question = self._find_question(run, product, excel_fields, web_fields + pdf_fields)
        if question:
            return [], question

        combined_present_keys = {
            canonicalize_family_key(field.canonical_key or field.family) or field.normalized_name
            for field in excel_fields + web_fields + pdf_fields
        }
        rows: List[MatchRow] = []
        excel_groups = self._build_field_groups(excel_fields, present_keys=combined_present_keys)
        web_groups = self._build_field_groups(web_fields, present_keys=combined_present_keys)
        pdf_groups = self._build_field_groups(pdf_fields, present_keys=combined_present_keys)

        for key in sorted(set(excel_groups) | set(web_groups) | set(pdf_groups)):
            e = self._select_best_field(excel_groups.get(key, []), anchors=[])
            w = self._select_best_field(web_groups.get(key, []), anchors=[x for x in [e] if x])
            p = self._select_best_field(pdf_groups.get(key, []), anchors=[x for x in [e, w] if x])
            present = [item for item in [e, w, p] if item is not None]
            status = "MATCH"
            if e is None:
                status = "MISSING_IN_EXCEL"
            elif w is None:
                status = "MISSING_IN_WEB"
            elif p is None:
                status = "MISSING_IN_PDF"

            if len(present) >= 2 and not self._values_match(present):
                status = "MISMATCH"

            rows.append(MatchRow(
                sku=product.sku,
                product_name=product.product_name,
                canonical_key=key,
                excel_mezo=e.raw_name if e else None,
                excel_ertek=str(e.raw_value) if e else None,
                web_mezo=w.raw_name if w else None,
                web_ertek=str(w.raw_value) if w else None,
                pdf_mezo=p.raw_name if p else None,
                pdf_ertek=str(p.raw_value) if p else None,
                status=status,
                confidence=max([x.confidence for x in [e, w, p] if x] or [0.0]),
                decision_source="auto",
            ))
        return rows, None

    def _find_question(self, run: RunState, product, excel_fields: List[FieldRecord], other_fields: List[FieldRecord]) -> Optional[QuestionPayload]:
        if not other_fields:
            return None

        for e in excel_fields:
            if any(o.canonical_key == e.canonical_key and o.canonical_key for o in other_fields):
                continue
            best_ask: Optional[Tuple[FieldRecord, float]] = None
            for o in other_fields:
                e_key = canonicalize_family_key(e.canonical_key or e.family) or e.normalized_name
                o_key = canonicalize_family_key(o.canonical_key or o.family) or o.normalized_name
                target_key = _compatible_family_target(e_key, o_key) or o_key
                saved_pair_canonical = self.synonyms.canonical_for_pair(e.raw_name, o.raw_name)
                if saved_pair_canonical:
                    e.canonical_key = canonicalize_family_key(saved_pair_canonical) or saved_pair_canonical
                    if not e.family:
                        e.family = canonical_param_family(e.raw_name, e.raw_value) or canonical_param_family(o.raw_name, o.raw_value)
                    best_ask = None
                    break
                pk = pair_key(e.raw_name, o.raw_name)
                if run.learned_decisions_for_this_run.get(pk) == "match":
                    e.canonical_key = target_key
                    e.family = target_key
                    best_ask = None
                    break
                if run.learned_decisions_for_this_run.get(pk) == "no_match":
                    continue

                decision, score = self._decision_for_candidate(e, o)
                if decision == "AUTO_MATCH":
                    e.canonical_key = target_key
                    e.family = target_key
                    break
                if decision == "ASK_USER":
                    if best_ask is None or score > best_ask[1]:
                        best_ask = (o, score)

            if e.canonical_key:
                continue

            if best_ask:
                candidate = best_ask[0]
                return QuestionPayload(
                    run_id=run.run_id,
                    sku=product.sku,
                    product_name=product.product_name,
                    left_source="Excel",
                    left_name=e.raw_name,
                    left_value=str(e.raw_value),
                    right_source=candidate.source_label,
                    right_name=candidate.raw_name,
                    right_value=str(candidate.raw_value),
                    prompt=(
                        f"Bizonytalan párosítás a {product.sku} cikkszámnál: "
                        f'Excel mező "{e.raw_name}" = "{e.raw_value}", '
                        f'{candidate.source_label} mező "{candidate.raw_name}" = "{candidate.raw_value}". '
                        "Egyező jelentésűnek tekintsem? Válasz: igen / nem / igen és mentsd szinonimának / csak erre az esetre igen"
                    ),
                )
        return None
