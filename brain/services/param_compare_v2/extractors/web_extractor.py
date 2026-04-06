from __future__ import annotations

import re
from typing import Iterable, List

from bs4 import BeautifulSoup
from bs4.element import Tag

from ..normalization.field_filter import should_keep_parameter_claim
from ..normalization.label_normalizer import normalize_text
from .base import make_claim


_TECHNICAL_CUES = (
    "teljesitmeny",
    "power",
    "feszultseg",
    "voltage",
    "frekvencia",
    "hz",
    "fordulatszam",
    "rpm",
    "f/perc",
    "ford/perc",
    "suly",
    "kg",
    "zaj",
    "db",
    "vagasi melyseg",
    "melyseg",
    "alaplap",
    "szog",
    "dontes",
    "elforditas",
    "kapacitas",
    "liter",
    "ip",
    "vedettseg",
    "rezges",
    "m/s2",
    "tokmany",
    "rogzites",
    "gyorskioldo",
    "aprit",
    "agatmero",
    "onbehuzo",
    "csillagkerek",
    "forgokes",
)

_NEGATIVE_SECTION_PATTERNS = (
    re.compile(r"\b(miert valassza|elonyok|elony|leiras|ismerteto)\b", flags=re.IGNORECASE),
    re.compile(r"\b(kosar|kosarba|rendeles|vasarlas|buy now|add to cart)\b", flags=re.IGNORECASE),
    re.compile(r"\b(ar|akcio|kedvezmeny|price|sale)\b", flags=re.IGNORECASE),
    re.compile(r"\b(szallitas|garancia|elerhetoseg|shipping|warranty|availability)\b", flags=re.IGNORECASE),
    re.compile(r"\b(hasznalati utmutato|user manual|manual)\b", flags=re.IGNORECASE),
    re.compile(r"\b(kapcsolodo termek(?:ek)?|ajanlott termek(?:ek)?|related products|you may also like)\b", flags=re.IGNORECASE),
    re.compile(r"\b(breadcrumb|nav|navigation|menu)\b", flags=re.IGNORECASE),
    re.compile(r"\b(tab|tabs|accordion)\b", flags=re.IGNORECASE),
    re.compile(r"\b(ertekeles|review|rating|megosztas|share|social)\b", flags=re.IGNORECASE),
)

_SECTION_HINT_CUES = (
    "muszaki",
    "paramet",
    "spec",
    "technical",
    "feature",
    "adat",
)

_NEGATIVE_ATTR_CUES = (
    "kapcsolodo",
    "related",
    "carousel",
    "ajanlat",
    "ajanlott",
)

_MEASUREMENT_PATTERN = re.compile(
    r"-?\d+(?:[.,]\d+)?\s*(?:v|hz|w|kw|kg|g|mm|cm|m|l|liter|db|db\(a\)|rpm|ford/?perc|/perc|ah|bar|m/s2|º|°|fok)\b",
    flags=re.IGNORECASE,
)

_PRICE_PATTERN = re.compile(
    r"\b\d[\d .,\u00a0]*\s*(?:ft|huf|eur|usd|€|\$)\b",
    flags=re.IGNORECASE,
)


def _split_inline_pair(text: str) -> tuple[str, str] | None:
    compact = re.sub(r"\s+", " ", text.strip())
    if not compact:
        return None

    colon_match = re.match(r"^(.{2,90}?)\s*:\s*(.{1,220})$", compact)
    if colon_match:
        return colon_match.group(1).strip(), colon_match.group(2).strip()

    unit_match = re.match(
        r"^(.{2,90}?)\s+(-?\d[\d.,/xX+\- ]*\s*(?:v|hz|w|kw|kg|g|mm|cm|l|liter|db|db\(a\)|rpm|ford/?perc|/perc|ah|bar|m/s2|º|°|fok).*)$",
        compact,
        flags=re.IGNORECASE,
    )
    if unit_match:
        return unit_match.group(1).strip(), unit_match.group(2).strip()

    return None


def _safe_text(node: Tag) -> str:
    return normalize_text(node.get_text(" ", strip=True))


def _selector(node: Tag) -> str:
    selector_parts: list[str] = []
    current: Tag | None = node
    hops = 0
    while current is not None and hops < 4:
        if not isinstance(current, Tag):
            break
        part = current.name
        if current.get("id"):
            part += f"#{current.get('id')}"
        classes = current.get("class") or []
        if classes:
            part += "".join(f".{cls}" for cls in classes[:2])
        selector_parts.append(part)
        parent = current.parent
        current = parent if isinstance(parent, Tag) else None
        hops += 1
    return " > ".join(reversed(selector_parts))


def _section_attr_text(node: Tag) -> str:
    classes = " ".join(str(cls) for cls in (node.get("class") or []))
    identifier = str(node.get("id") or "")
    return normalize_text(f"{identifier} {classes}")


def _ancestor_attr_text(node: Tag, max_hops: int = 3) -> str:
    parts: list[str] = []
    current: Tag | None = node
    hops = 0
    while current is not None and hops < max_hops:
        parts.append(_section_attr_text(current))
        parent = current.parent
        current = parent if isinstance(parent, Tag) else None
        hops += 1
    return " ".join(part for part in parts if part).strip()


def _is_description_container(node: Tag) -> bool:
    attr_text = _section_attr_text(node)
    if not attr_text:
        return False
    has_description_marker = any(token in attr_text for token in ("leiras", "description", "termekleiras", "hosszuleiras"))
    has_tab_marker = any(token in attr_text for token in ("tab pane", "tabpane", "fade"))
    return has_description_marker and has_tab_marker


def _is_description_subtree(node: Tag, boundary: Tag | None = None) -> bool:
    current: Tag | None = node
    while current is not None and current is not boundary:
        attr_text = _section_attr_text(current)
        if any(token in attr_text for token in ("leiras", "description", "termekleiras", "hosszuleiras")):
            return True
        parent = current.parent
        current = parent if isinstance(parent, Tag) else None
    return False


def _count_structured_pairs(node: Tag) -> int:
    count = 0
    for tr in node.select("tr"):
        cells = [cell.get_text(" ", strip=True) for cell in tr.select("th,td")]
        if len(cells) >= 2 and should_keep_parameter_claim(cells[0], cells[1]):
            count += 1
    for dt in node.select("dt"):
        dd = dt.find_next_sibling("dd")
        if dd and should_keep_parameter_claim(dt.get_text(" ", strip=True), dd.get_text(" ", strip=True)):
            count += 1
    for li in node.select("li"):
        pair = _split_inline_pair(li.get_text(" ", strip=True))
        if pair and should_keep_parameter_claim(pair[0], pair[1]):
            count += 1
    return count


def score_technical_section(section: Tag) -> tuple[int, list[str]]:
    text = _safe_text(section)
    if not text:
        return 0, ["empty"]

    reasons: list[str] = []
    score = 0

    attr_text = _ancestor_attr_text(section)
    if any(cue in attr_text for cue in _SECTION_HINT_CUES):
        score += 2
        reasons.append("section_hint")
    if any(cue in attr_text for cue in _NEGATIVE_ATTR_CUES):
        score -= 6
        reasons.append("negative_attr")

    technical_hits = sum(1 for cue in _TECHNICAL_CUES if cue in text)
    if technical_hits:
        score += min(4, technical_hits)
        reasons.append(f"technical_cues={technical_hits}")

    measurement_hits = len(_MEASUREMENT_PATTERN.findall(text))
    if measurement_hits:
        score += min(3, measurement_hits)
        reasons.append(f"measurements={measurement_hits}")

    pair_count = _count_structured_pairs(section)
    if pair_count >= 2:
        score += 3
        reasons.append(f"pairs={pair_count}")
    elif pair_count == 1:
        score += 1
        reasons.append("pairs=1")

    if section.name == "table" or section.find("tr"):
        score += 2
        reasons.append("table_like")
    if section.name == "dl" or section.find("dt"):
        score += 2
        reasons.append("definition_like")
    if section.name in {"ul", "ol"}:
        score += 1
        reasons.append("list_like")

    negative_hits = sum(1 for pattern in _NEGATIVE_SECTION_PATTERNS if pattern.search(text))
    if negative_hits:
        score -= 4 * negative_hits
        reasons.append(f"negative_cues={negative_hits}")

    if _PRICE_PATTERN.search(text):
        score -= 4
        reasons.append("price_signal")

    words = text.split()
    if len(words) > 40 and pair_count == 0 and measurement_hits == 0:
        score -= 3
        reasons.append("prose_block")
    if len(words) <= 3 and pair_count == 0:
        score -= 2
        reasons.append("ui_short_text")

    return score, reasons


def is_technical_candidate_section(section: Tag, minimum_score: int = 3) -> bool:
    score, _ = score_technical_section(section)
    return score >= minimum_score


def _iter_candidate_sections(soup: BeautifulSoup) -> Iterable[Tag]:
    seen: set[int] = set()
    for section in soup.select("table,dl,ul,ol,section,article,div"):
        if not isinstance(section, Tag):
            continue
        if id(section) in seen:
            continue
        if section.find_parent(["script", "style", "noscript", "header", "footer", "nav", "form"]):
            continue
        section_attr_text = _section_attr_text(section)
        if _is_description_container(section):
            continue
        parent = section.parent if isinstance(section.parent, Tag) else None
        skip_for_negative_ancestor = False
        while parent is not None:
            if _is_description_container(parent):
                skip_for_negative_ancestor = True
                break
            parent = parent.parent if isinstance(parent.parent, Tag) else None
        if skip_for_negative_ancestor:
            continue
        if section.name == "div":
            has_structure = bool(section.find(["tr", "dt", "dd", "li", "table", "dl", "ul", "ol"]))
            text = _safe_text(section)
            has_hint = any(cue in section_attr_text for cue in _SECTION_HINT_CUES) or any(cue in text for cue in _TECHNICAL_CUES)
            if not has_structure and not has_hint:
                continue
        seen.add(id(section))
        yield section


def _extract_table_pairs(section: Tag) -> Iterable[tuple[str, str, str, str]]:
    for tr in section.select("tr"):
        cells = [cell.get_text(" ", strip=True) for cell in tr.select("th,td")]
        if len(cells) < 2:
            continue
        label = cells[0].strip()
        value = cells[1].strip()
        if not should_keep_parameter_claim(label, value):
            continue
        yield label, value, "table_row", _selector(tr)


def _extract_definition_pairs(section: Tag) -> Iterable[tuple[str, str, str, str]]:
    for dt in section.select("dt"):
        dd = dt.find_next_sibling("dd")
        if not dd:
            continue
        label = dt.get_text(" ", strip=True)
        value = dd.get_text(" ", strip=True)
        if not should_keep_parameter_claim(label, value):
            continue
        yield label, value, "definition_pair", _selector(dt)


def _extract_list_pairs(section: Tag) -> Iterable[tuple[str, str, str, str]]:
    for li in section.select("li"):
        if _is_description_subtree(li, boundary=section):
            continue
        text = li.get_text(" ", strip=True)
        pair = _split_inline_pair(text)
        if not pair:
            continue
        if not should_keep_parameter_claim(pair[0], pair[1]):
            continue
        yield pair[0], pair[1], "list_inline_pair", _selector(li)


def _extract_inline_pairs(section: Tag) -> Iterable[tuple[str, str, str, str]]:
    for tag in section.select("p,span,div"):
        if _is_description_subtree(tag, boundary=section):
            continue
        if tag.find(["table", "dl", "ul", "ol", "li", "tr", "dt", "dd"]):
            continue
        text = tag.get_text(" ", strip=True)
        if not text or len(text) > 160:
            continue
        pair = _split_inline_pair(text)
        if not pair:
            continue
        if not should_keep_parameter_claim(pair[0], pair[1]):
            continue
        yield pair[0], pair[1], "inline_pair", _selector(tag)


def _section_confidence(score: int) -> float:
    return max(0.05, min(0.99, 0.5 + (score * 0.08)))


def _snippet(section: Tag, max_len: int = 180) -> str:
    text = section.get_text(" ", strip=True)
    if len(text) <= max_len:
        return text
    return f"{text[:max_len].rstrip()}..."


def _dedupe_claims(claims: List) -> List:
    deduped: dict[tuple[str, str], object] = {}
    for claim in claims:
        key = (normalize_text(claim.raw_label), normalize_text(claim.raw_value))
        existing = deduped.get(key)
        if existing is None:
            deduped[key] = claim
            continue
        existing_conf = float(existing.extra.get("section_confidence", 0.0))
        claim_conf = float(claim.extra.get("section_confidence", 0.0))
        existing_score = float(existing.extra.get("section_score", 0.0))
        claim_score = float(claim.extra.get("section_score", 0.0))
        if (claim_conf, claim_score) > (existing_conf, existing_score):
            deduped[key] = claim
    return list(deduped.values())


def _extract_meta_description_claims(product_id: str, soup: BeautifulSoup) -> List:
    claims = []
    seen: set[str] = set()
    for meta in soup.select('meta[name="description"], meta[property="og:description"]'):
        if not isinstance(meta, Tag):
            continue
        content = re.sub(r"\s+", " ", str(meta.get("content") or "").strip())
        normalized = normalize_text(content)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        has_technical_hint = any(cue in normalized for cue in _TECHNICAL_CUES)
        has_measurement = bool(_MEASUREMENT_PATTERN.search(normalized))
        if not has_technical_hint and not has_measurement:
            continue
        extra = {
            "selector": _selector(meta),
            "section_tag": "meta",
            "section_score": 3,
            "section_confidence": 0.64,
            "section_reasons": ["meta_description"],
            "source_text_snippet": content[:180],
            "extraction_path": _selector(meta),
            "extraction_method": "meta_description",
        }
        claims.append(
            make_claim(
                "web",
                product_id,
                "Meta leírás",
                content,
                context="web_meta:description",
                extra=extra,
            )
        )
    return claims


def extract_web_claims(product_id: str, html: str) -> List:
    soup = BeautifulSoup(html, "html.parser")
    claims = _extract_meta_description_claims(product_id, soup)

    for removable in soup.select("script,style,noscript"):
        removable.decompose()

    for section in _iter_candidate_sections(soup):
        score, reasons = score_technical_section(section)
        if score < 3:
            continue
        if not is_technical_candidate_section(section):
            continue

        section_selector = _selector(section)
        confidence = _section_confidence(score)
        snippet = _snippet(section)

        for label, value, method, extraction_path in (
            list(_extract_table_pairs(section))
            + list(_extract_definition_pairs(section))
            + list(_extract_list_pairs(section))
            + list(_extract_inline_pairs(section))
        ):
            extra = {
                "selector": section_selector,
                "section_tag": section.name,
                "section_score": score,
                "section_confidence": confidence,
                "section_reasons": reasons,
                "source_text_snippet": snippet,
                "extraction_path": extraction_path,
                "extraction_method": method,
            }
            claims.append(
                make_claim(
                    "web",
                    product_id,
                    label,
                    value,
                    context=f"web_section:{section.name}:{method}",
                    extra=extra,
                )
            )

    return _dedupe_claims(claims)
