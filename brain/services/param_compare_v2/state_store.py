from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from pymongo import ASCENDING, MongoClient

from .models import ReviewQuestionPayload, RunState


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class StateStoreV2:
    def __init__(self, mongo_uri: Optional[str] = None, db_name: Optional[str] = None) -> None:
        self.mongo_uri = mongo_uri or os.getenv("PARAM_COMPARE_MONGO_URI", "mongodb://mongodb:27017")
        self.db_name = db_name or os.getenv("PARAM_COMPARE_MONGO_DB", "brain")
        self.client = MongoClient(self.mongo_uri)
        self.db = self.client[self.db_name]
        self.ensure_indexes()

    def ensure_indexes(self) -> None:
        self.db.param_compare_v2_runs.create_index([("run_id", ASCENDING)], unique=True)
        self.db.param_compare_v2_runs.create_index([("conversation_id", ASCENDING)])
        self.db.param_compare_v2_runs.create_index([("status", ASCENDING)])
        self.db.param_compare_v2_questions.create_index([("run_id", ASCENDING)])
        self.db.param_compare_v2_feedback.create_index([("signature", ASCENDING)], unique=True)
        self.db.param_compare_v2_events.create_index([("run_id", ASCENDING)])

    def create_run(self, run: RunState) -> None:
        doc = run.model_dump()
        now = utcnow_iso()
        doc["created_at"] = doc.get("created_at") or now
        doc["updated_at"] = now
        self.db.param_compare_v2_runs.insert_one(doc)
        self.append_event(run.run_id, "run_created", {"conversation_id": run.conversation_id})

    def get_run(self, run_id: str) -> Optional[RunState]:
        doc = self.db.param_compare_v2_runs.find_one({"run_id": run_id})
        return RunState.model_validate(doc) if doc else None

    def get_active_waiting_run(self, conversation_id: str) -> Optional[RunState]:
        doc = self.db.param_compare_v2_runs.find_one(
            {"conversation_id": conversation_id, "status": "WAITING_USER_DECISION"},
            sort=[("updated_at", -1)],
        )
        return RunState.model_validate(doc) if doc else None

    def replace_run(self, run: RunState) -> None:
        doc = run.model_dump()
        doc["updated_at"] = utcnow_iso()
        self.db.param_compare_v2_runs.replace_one({"run_id": run.run_id}, doc, upsert=True)

    def save_question(self, run_id: str, question: ReviewQuestionPayload) -> None:
        doc = question.model_dump()
        doc["created_at"] = utcnow_iso()
        self.db.param_compare_v2_questions.insert_one(doc)
        self.append_event(run_id, "question_created", doc)

    def append_event(self, run_id: str, event_type: str, payload: Dict[str, Any]) -> None:
        self.db.param_compare_v2_events.insert_one(
            {"run_id": run_id, "event_type": event_type, "payload": payload, "created_at": utcnow_iso()}
        )

    def upsert_feedback(self, signature: str, status: str) -> None:
        self.db.param_compare_v2_feedback.update_one(
            {"signature": signature},
            {
                "$set": {
                    "signature": signature,
                    "status": status,
                    "updated_at": utcnow_iso(),
                },
                "$setOnInsert": {"created_at": utcnow_iso()},
            },
            upsert=True,
        )

    def get_feedback(self, signature: str) -> Optional[str]:
        doc = self.db.param_compare_v2_feedback.find_one({"signature": signature}, {"status": 1, "_id": 0})
        if not doc:
            return None
        return str(doc.get("status") or "")
