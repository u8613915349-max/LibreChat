from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from services.param_compare.selectors import parse_chat_request as parse_legacy_chat_request

from .normalization.label_normalizer import normalize_text


_V2_INTENT_PATTERN = re.compile(
    r"(adat\s*ellen[oő]rz[eé]s\w*|adatellen[oő]rz[eé]s\w*|adat\s+audit\w*)",
    flags=re.IGNORECASE,
)
_RERUN_PATTERN = re.compile(
    r"^(ujra|újra|megint|ism[eé]t|csin[aá]ld meg ujra|csin[aá]ld meg újra|futtasd ujra|futtasd újra)$",
    flags=re.IGNORECASE,
)
_GOOGLE_SHEETS_URL_RE = re.compile(
    r"https?://docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]+)[^\s]*",
    flags=re.IGNORECASE,
)
_GOOGLE_SHEET_ID_RE = re.compile(r"\b([A-Za-z0-9_-]{25,})\b")
_GID_RE = re.compile(r"(?:[?#&]gid=)(\d+)")
_SHEET_ALIASES = {
    "apritogep": "ágaprító",
    "apritogepek": "ágaprító",
    "faaprito": "ágaprító",
    "faapritogep": "ágaprító",
    "dekopirfuresz": "dekopírfűrész",
    "szurofuresz": "dekopírfűrész",
}


def has_v2_intent(text: str) -> bool:
    return bool(_V2_INTENT_PATTERN.search(text or ""))


def is_v2_rerun_request(text: str) -> bool:
    return bool(_RERUN_PATTERN.match((text or "").strip()))


def _rewrite_intent_text(text: str) -> str:
    return _V2_INTENT_PATTERN.sub("paraméter összehasonlítás", text)


def _canonicalize_selected_items(selected_items: List[str]) -> List[str]:
    resolved: List[str] = []
    for item in selected_items:
        normalized = normalize_text(item)
        resolved.append(_SHEET_ALIASES.get(normalized, item))
    return resolved


def extract_explicit_google_sheet_source(text: str) -> tuple[Optional[str], Optional[str]]:
    if not isinstance(text, str) or not text.strip():
        return None, None

    url_match = _GOOGLE_SHEETS_URL_RE.search(text)
    if url_match:
        source = url_match.group(0)
        gid_match = _GID_RE.search(source)
        return source, (gid_match.group(1) if gid_match else None)

    raw_ids: List[str] = []
    for match in _GOOGLE_SHEET_ID_RE.finditer(text):
        candidate = match.group(1)
        if not any(ch.isalpha() for ch in candidate):
            continue
        if candidate not in raw_ids:
            raw_ids.append(candidate)

    if len(raw_ids) == 1:
        return raw_ids[0], None
    return None, None


def _strip_explicit_google_sheet_source(text: str) -> str:
    source, _ = extract_explicit_google_sheet_source(text)
    if not source:
        return text
    return re.sub(re.escape(source), " ", text, count=1).strip()


def parse_chat_request(text: str) -> Tuple[Optional[str], List[str]]:
    if not has_v2_intent(text):
        return None, []

    normalized_text = _strip_explicit_google_sheet_source(text)
    selection_mode, selected_items, _ = parse_legacy_chat_request(_rewrite_intent_text(normalized_text))
    return selection_mode, _canonicalize_selected_items(selected_items)


def previous_v2_start_context(messages: List[Dict[str, Any]]) -> Tuple[Optional[str], List[str]]:
    skipped_latest_user = False

    for msg in reversed(messages or []):
        if msg.get("role") != "user":
            continue

        content = msg.get("content")
        if isinstance(content, str):
            text = content.strip()
        else:
            text = ""
        if not text:
            continue

        if not skipped_latest_user:
            skipped_latest_user = True
            continue

        selection_mode, selected_items = parse_chat_request(text)
        if selection_mode is not None:
            return selection_mode, selected_items

    return None, []


def is_v2_style_request(text: str) -> bool:
    normalized = normalize_text(text)
    return "adatellenorzes" in normalized or "adat audit" in normalized


def parse_user_decision(text: str) -> str:
    normalized = normalize_text(text)
    if not normalized:
        return "unknown"
    if "egyezik es mentsd" in normalized or "egyezik es tanuld meg" in normalized:
        return "match_and_save"
    if "elteres es mentsd" in normalized or "elteres es tanuld meg" in normalized:
        return "mismatch_and_save"
    if normalized in {"egyezik", "igen", "ok"} or normalized.startswith("egyezik "):
        return "match"
    if normalized in {"elteres", "nem"} or normalized.startswith("elteres "):
        return "mismatch"
    if normalized in {"kihagy", "skip", "tovabb", "folytasd"}:
        return "skip"
    return "unknown"
