from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Optional

from .canonicalizer import normalize_text, pair_key


class SynonymStore:
    def __init__(self, synonyms_path: str, state_store=None) -> None:
        self.synonyms_path = Path(synonyms_path)
        self.state_store = state_store
        self.seed = self._load_seed()

    def _load_seed(self) -> Dict[str, str]:
        if not self.synonyms_path.exists():
            return {}
        return json.loads(self.synonyms_path.read_text(encoding="utf-8"))

    def all_synonyms(self) -> Dict[str, str]:
        out = dict(self.seed)
        if self.state_store:
            out.update(self.state_store.get_synonyms())
        return out

    def canonical_for(self, raw_name: str) -> Optional[str]:
        key = normalize_text(raw_name)
        return self.all_synonyms().get(key)

    def canonical_for_pair(self, left_name: str, right_name: str) -> Optional[str]:
        if not self.state_store:
            return None
        left_key = normalize_text(left_name)
        right_key = normalize_text(right_name)
        if not left_key or not right_key:
            return None
        return self.state_store.get_synonym_for_pair(left_key, right_key)

    def save_user_synonym(self, left_name: str, right_name: str, canonical_key: str) -> None:
        if self.state_store:
            self.state_store.upsert_synonym(normalize_text(left_name), normalize_text(right_name), canonical_key, source="user")
