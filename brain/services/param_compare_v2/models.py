from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field


SelectionMode = Literal["sku", "sku_list", "sheet", "all"]


class RunStatus(str, Enum):
    CREATED = "CREATED"
    RUNNING = "RUNNING"
    WAITING_USER_DECISION = "WAITING_USER_DECISION"
    RESUMING = "RESUMING"
    DONE = "DONE"
    FAILED = "FAILED"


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


class ReviewQuestionPayload(BaseModel):
    run_id: str
    product_id: str
    canonical_family: str
    display_name: str
    excel_value: Optional[str] = None
    web_value: Optional[str] = None
    pdf_value: Optional[str] = None
    prompt: str


class RunState(BaseModel):
    run_id: str
    conversation_id: str
    user_request_text: str
    input_file_ref: Dict[str, Any]
    selection_mode: SelectionMode
    selected_items: List[str] = Field(default_factory=list)
    current_product_cursor: int = 0
    current_row_cursor: int = 0
    current_question: Optional[ReviewQuestionPayload] = None
    pending_row_signature: Optional[str] = None
    processed_rows: List[Dict[str, Any]] = Field(default_factory=list)
    row_decisions: Dict[str, str] = Field(default_factory=dict)
    output_file_ref: Optional[Dict[str, Any]] = None
    summary: Dict[str, int] = Field(default_factory=dict)
    status: RunStatus = RunStatus.CREATED
    error: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class WorkflowResult(BaseModel):
    run_id: Optional[str] = None
    status: str
    message: str
    question: Optional[ReviewQuestionPayload] = None
    download_url: Optional[str] = None
    summary: Dict[str, int] = Field(default_factory=dict)
