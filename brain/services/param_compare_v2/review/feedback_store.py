from __future__ import annotations

from ..state_store import StateStoreV2


class FeedbackStore:
    def __init__(self, state_store: StateStoreV2) -> None:
        self.state_store = state_store

    def save(self, signature: str, status: str) -> None:
        self.state_store.upsert_feedback(signature, status)

    def resolve(self, signature: str) -> str | None:
        return self.state_store.get_feedback(signature)
