from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


SelectionMode = Literal["sku", "sku_list", "sheet", "all"]


class RunStatus(str, Enum):
    CREATED = "CREATED"
    VALIDATING_INPUT = "VALIDATING_INPUT"
    RUNNING = "RUNNING"
    WAITING_USER_DECISION = "WAITING_USER_DECISION"
    RESUMING = "RESUMING"
    DONE = "DONE"
    FAILED = "FAILED"


class ProductRow(BaseModel):
    sheet_name: str
    row_index: int
    sku: str
    brand: Optional[str] = None
    product_name: str
    web_url: Optional[str] = None
    pdf_url: Optional[str] = None
    profile: Dict[str, Any] = Field(default_factory=dict)
    row_values: Dict[str, Any] = Field(default_factory=dict)


class FieldRecord(BaseModel):
    source_type: Literal["excel", "web", "pdf"]
    source_label: str
    raw_name: str
    raw_value: Any
    normalized_name: str
    normalized_value: Optional[str] = None
    canonical_key: Optional[str] = None
    family: Optional[str] = None
    unit: Optional[str] = None
    value_type: Optional[str] = None
    confidence: float = 0.0
    notes: Optional[str] = None


class MatchCandidate(BaseModel):
    left_source: str
    right_source: str
    left_name: str
    right_name: str
    left_value: Optional[str] = None
    right_value: Optional[str] = None
    score: float = 0.0
    decision: Literal["AUTO_MATCH", "AUTO_NO_MATCH", "ASK_USER"] = "ASK_USER"


class QuestionPayload(BaseModel):
    run_id: str
    sku: str
    product_name: str
    left_source: str
    left_name: str
    left_value: Optional[str]
    right_source: str
    right_name: str
    right_value: Optional[str]
    prompt: str


class MatchRow(BaseModel):
    sku: str
    product_name: str
    canonical_key: str
    excel_mezo: Optional[str] = None
    excel_ertek: Optional[str] = None
    web_mezo: Optional[str] = None
    web_ertek: Optional[str] = None
    pdf_mezo: Optional[str] = None
    pdf_ertek: Optional[str] = None
    status: str
    confidence: float = 0.0
    decision_source: str = "auto"
    notes: Optional[str] = None


class RunState(BaseModel):
    run_id: str
    conversation_id: str
    user_request_text: str
    input_file_ref: Dict[str, Any]
    selection_mode: SelectionMode
    selected_items: List[str] = Field(default_factory=list)
    current_product_cursor: int = 0
    current_question: Optional[QuestionPayload] = None
    pending_match_candidate: Optional[MatchCandidate] = None
    learned_decisions_for_this_run: Dict[str, str] = Field(default_factory=dict)
    processed_results: List[Dict[str, Any]] = Field(default_factory=list)
    output_file_ref: Optional[Dict[str, Any]] = None
    summary: Dict[str, Any] = Field(default_factory=dict)
    status: RunStatus = RunStatus.CREATED
    error: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class StartRequest(BaseModel):
    conversation_id: str
    user_request_text: str
    user_id: Optional[str] = None
    selection_mode: Optional[SelectionMode] = None
    selected_items: List[str] = Field(default_factory=list)
    input_file_path: Optional[str] = None
    explicit_spreadsheet_source: Optional[str] = None
    explicit_sheet_gid: Optional[str] = None
    attachments: List[Dict[str, Any]] = Field(default_factory=list)


class ResumeRequest(BaseModel):
    conversation_id: str
    user_request_text: str
    decision: Optional[str] = None


class WorkflowResult(BaseModel):
    run_id: Optional[str] = None
    status: str
    message: str
    question: Optional[QuestionPayload] = None
    download_url: Optional[str] = None
    summary: Dict[str, Any] = Field(default_factory=dict)
