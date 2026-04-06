from __future__ import annotations

import re
from typing import List, Optional, Tuple


SKU_RE = re.compile(r"\b(\d{3,6})\b")


def _extract_sheet_name_for_all(t: str) -> Optional[str]:
    invalid_targets = {
        "kell",
        "mind",
        "minden",
        "osszes",
        "összes",
        "paraméter",
        "parameter",
        "adat",
        "gép",
    }
    patterns = [
        r"összes\s+(.+?)\s+param[eé]ter",
        r"összes\s+(.+?)\s+adat",
        r"összes\s+(.+?)\s+g[eé]p",
        r"összes\s+(.+?)\s+összehasonl",
        r"összes\s+(.+?)\s+hasonl",
        r"az\s+összes\s+(.+)$",
        r"összes\s+(.+)$",
    ]
    for pattern in patterns:
        match = re.search(pattern, t)
        if not match:
            continue
        raw = match.group(1).strip(" .,:;!?-")
        raw = re.sub(r"\b(param[eé]ter(ek)?|adat(ok)?|g[eé]p(ek)?|[öo]sszehasonl[ií]t[aá]s[a-z]*|hasonl[ií]tsd?)\b", "", raw)
        raw = re.sub(r"\s+", " ", raw).strip(" .,:;!?-")
        raw = re.sub(r"^(a|az)\s+", "", raw).strip()
        if raw in invalid_targets:
            continue
        if raw:
            return raw
    return None


def parse_chat_request(text: str) -> Tuple[Optional[str], List[str], Optional[str]]:
    t = text.strip().lower()
    if t in {"igen", "nem", "folytasd", "státusz", "statusz"} or "mentsd szinonimának" in t or "mentsd szinonimanak" in t:
        return None, [], t

    skus = SKU_RE.findall(text)
    if "lapot" in t:
        m = re.search(r"csin[aá]ld meg (.+?) lapot", t)
        if m:
            return "sheet", [m.group(1).strip().title()], None
    if "összes" in t:
        extracted_sheet = _extract_sheet_name_for_all(t)
        if extracted_sheet:
            return "sheet", [extracted_sheet], None
        if any(token in t for token in ["paraméter", "parameter", "összehasonl", "hasonl", "csináld", "csinald", "kell"]):
            return "all", [], None
    if len(skus) == 1:
        return "sku", skus, None
    if len(skus) > 1:
        return "sku_list", skus, None
    return None, [], None


def parse_user_decision(text: str) -> str:
    t = text.strip().lower()
    if "ne kérdezd többet" in t or "ne kerdezd tobbet" in t:
        return "dont_ask_again_no_match"
    if "igen es mentsd" in t or "igen és mentsd" in t:
        return "yes_and_save_synonym"
    if "mentsd szinonim" in t or "szinonim" in t:
        return "yes_and_save_synonym"
    if "csak erre az esetre" in t:
        return "yes_this_time_only"
    if t.startswith("igen"):
        return "yes"
    if t.startswith("nem"):
        return "no"
    if "folytasd" in t:
        return "continue"
    return "unknown"
