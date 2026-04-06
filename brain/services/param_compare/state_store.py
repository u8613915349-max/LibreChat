from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from pymongo import MongoClient, ASCENDING

from .models import RunState, QuestionPayload
from .logging import get_logger


logger = get_logger("brain.param_compare.state")


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class StateStore:
    def __init__(self, mongo_uri: Optional[str] = None, db_name: Optional[str] = None) -> None:
        self.mongo_uri = mongo_uri or os.getenv("PARAM_COMPARE_MONGO_URI", "mongodb://mongodb:27017")
        self.db_name = db_name or os.getenv("PARAM_COMPARE_MONGO_DB", "brain")
        self.client = MongoClient(self.mongo_uri)
        self.db = self.client[self.db_name]
        self.ensure_indexes()

    def ensure_indexes(self) -> None:
        self.db.param_compare_runs.create_index([("run_id", ASCENDING)], unique=True)
        self.db.param_compare_runs.create_index([("conversation_id", ASCENDING)])
        self.db.param_compare_runs.create_index([("status", ASCENDING)])
        self.db.param_compare_runs.create_index([("created_at", ASCENDING)])
        self.db.param_compare_runs.create_index([("updated_at", ASCENDING)])
        self.db.param_compare_questions.create_index([("run_id", ASCENDING)])
        self.db.param_compare_synonyms.create_index([("pair_key", ASCENDING)], unique=True)
        self.db.param_compare_artifacts.create_index([("run_id", ASCENDING)])
        self.db.param_compare_events.create_index([("run_id", ASCENDING)])

    def create_run(self, run: RunState) -> None:
        doc = run.model_dump()
        now = utcnow_iso()
        doc["created_at"] = doc.get("created_at") or now
        doc["updated_at"] = now
        self.db.param_compare_runs.insert_one(doc)
        self.append_event(run.run_id, "run_created", {"conversation_id": run.conversation_id})

    def get_run(self, run_id: str) -> Optional[RunState]:
        doc = self.db.param_compare_runs.find_one({"run_id": run_id})
        return RunState.model_validate(doc) if doc else None

    def get_active_waiting_run(self, conversation_id: str) -> Optional[RunState]:
        doc = self.db.param_compare_runs.find_one(
            {"conversation_id": conversation_id, "status": "WAITING_USER_DECISION"},
            sort=[("updated_at", -1)],
        )
        return RunState.model_validate(doc) if doc else None

    def get_latest_active_run(self, conversation_id: str) -> Optional[RunState]:
        doc = self.db.param_compare_runs.find_one(
            {"conversation_id": conversation_id, "status": {"$in": ["CREATED", "VALIDATING_INPUT", "RUNNING", "WAITING_USER_DECISION", "RESUMING"]}},
            sort=[("updated_at", -1)],
        )
        return RunState.model_validate(doc) if doc else None

    def get_recent_waiting_runs(self, max_age_minutes: int = 30, limit: int = 10) -> List[RunState]:
        now = datetime.now(timezone.utc)
        docs = self.db.param_compare_runs.find(
            {"status": "WAITING_USER_DECISION"},
            sort=[("updated_at", -1)],
            limit=limit,
        )
        out: List[RunState] = []
        for doc in docs:
            try:
                updated_at = datetime.fromisoformat(doc.get("updated_at", ""))
            except Exception:
                continue
            if updated_at.tzinfo is None:
                updated_at = updated_at.replace(tzinfo=timezone.utc)
            if now - updated_at <= timedelta(minutes=max_age_minutes):
                out.append(RunState.model_validate(doc))
        return out

    def update_run(self, run_id: str, patch: Dict[str, Any]) -> None:
        patch = dict(patch)
        patch["updated_at"] = utcnow_iso()
        self.db.param_compare_runs.update_one({"run_id": run_id}, {"$set": patch})

    def replace_run(self, run: RunState) -> None:
        doc = run.model_dump()
        doc["updated_at"] = utcnow_iso()
        self.db.param_compare_runs.replace_one({"run_id": run.run_id}, doc, upsert=True)

    def save_question(self, run_id: str, question: QuestionPayload) -> None:
        doc = question.model_dump()
        doc["created_at"] = utcnow_iso()
        self.db.param_compare_questions.insert_one(doc)
        self.append_event(run_id, "question_created", doc)

    def append_event(self, run_id: str, event_type: str, payload: Dict[str, Any]) -> None:
        self.db.param_compare_events.insert_one(
            {"run_id": run_id, "event_type": event_type, "payload": payload, "created_at": utcnow_iso()}
        )

    def upsert_synonym(self, left_key: str, right_key: str, canonical_key: str, source: str = "user") -> None:
        pair_key = "|".join(sorted([left_key, right_key]))
        self.db.param_compare_synonyms.update_one(
            {"pair_key": pair_key},
            {"$set": {"pair_key": pair_key, "left_key": left_key, "right_key": right_key, "canonical_key": canonical_key, "source": source, "updated_at": utcnow_iso()},
             "$setOnInsert": {"created_at": utcnow_iso()}},
            upsert=True,
        )

    def get_synonyms(self) -> Dict[str, str]:
        out: Dict[str, str] = {}
        for doc in self.db.param_compare_synonyms.find({}, sort=[("updated_at", 1)]):
            out[doc["left_key"]] = doc["canonical_key"]
            out[doc["right_key"]] = doc["canonical_key"]
        return out

    def get_synonym_for_pair(self, left_key: str, right_key: str) -> Optional[str]:
        key = "|".join(sorted([left_key, right_key]))
        doc = self.db.param_compare_synonyms.find_one({"pair_key": key}, sort=[("updated_at", -1)])
        if not doc:
            return None
        return doc.get("canonical_key")
