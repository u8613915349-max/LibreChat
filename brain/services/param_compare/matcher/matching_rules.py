from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Set, Tuple


class MatchingRules:
    def __init__(self, synonyms_path: str, protected_pairs_path: str, rules_path: str) -> None:
        self.synonyms = json.loads(Path(synonyms_path).read_text(encoding="utf-8"))
        self.protected_pairs = {tuple(item) for item in json.loads(Path(protected_pairs_path).read_text(encoding="utf-8"))}
        self.rules = json.loads(Path(rules_path).read_text(encoding="utf-8"))

    def is_protected_pair(self, left_key: str, right_key: str) -> bool:
        return (left_key, right_key) in self.protected_pairs or (right_key, left_key) in self.protected_pairs

    @property
    def auto_match_threshold(self) -> float:
        return float(self.rules.get("decision_thresholds", {}).get("auto_match", 0.93))

    @property
    def ask_user_threshold(self) -> float:
        return float(self.rules.get("decision_thresholds", {}).get("ask_user", 0.68))
