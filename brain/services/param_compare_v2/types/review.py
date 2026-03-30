from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ReviewSignal:
    product_id: str
    canonical_family: str
    reason: str
    sources: list[str] = field(default_factory=list)
