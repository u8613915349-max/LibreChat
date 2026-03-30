from __future__ import annotations

import json
import time
from typing import Any, Dict, List

from fastapi import Request
from fastapi.responses import JSONResponse, StreamingResponse

from services.param_compare.chat_bridge import (
    _absolute_download_url,
    _clone_request,
    _collect_attachments,
    _conversation_id,
    _extract_text,
    _user_id,
)

from .models import ResumeRequest, StartRequest, WorkflowResult
from .selectors import has_v2_intent, is_v2_rerun_request, parse_chat_request, parse_user_decision, previous_v2_start_context
from .workflow import ParamCompareV2Workflow


def _last_user_text(messages: List[Dict[str, Any]]) -> str:
    for msg in reversed(messages or []):
        if msg.get("role") != "user":
            continue
        text = _extract_text(msg.get("content"))
        if text:
            return text
    return ""


def _result_text(result: WorkflowResult, download_url: str | None = None) -> str:
    lines = [result.message]
    if result.summary:
        lines.append(f"Összes sor: {result.summary.get('rows_total', 0)}")
        lines.append(f"Egyezik: {result.summary.get('matches', 0)}")
        lines.append(f"Eltérés: {result.summary.get('mismatches', 0)}")
        lines.append(f"Hiányzó: {result.summary.get('missing', 0)}")
        lines.append(f"Review: {result.summary.get('review', 0)}")
    if download_url or result.download_url:
        lines.append(f"Riport letoltes: {download_url or result.download_url}")
    return "\n".join(lines)


def _completion_payload(result: WorkflowResult, download_url: str | None = None) -> Dict[str, Any]:
    now = int(time.time())
    return {
        "id": f"chatcmpl-param-compare-v2-{result.run_id or 'no-run'}",
        "object": "chat.completion",
        "created": now,
        "model": "param-compare-v2",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {
                    "role": "assistant",
                    "content": _result_text(result, download_url=download_url),
                },
            }
        ],
        "usage": {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
        },
    }


def _streaming_response(result: WorkflowResult, download_url: str | None = None) -> StreamingResponse:
    content = _result_text(result, download_url=download_url)
    now = int(time.time())
    response_id = f"chatcmpl-param-compare-v2-{result.run_id or 'no-run'}"

    def gen():
        yield (
            "data: "
            + json.dumps(
                {
                    "id": response_id,
                    "object": "chat.completion.chunk",
                    "created": now,
                    "model": "param-compare-v2",
                    "choices": [
                        {
                            "index": 0,
                            "delta": {"role": "assistant", "content": content},
                            "finish_reason": None,
                        }
                    ],
                },
                ensure_ascii=False,
            )
            + "\n\n"
        )
        yield (
            "data: "
            + json.dumps(
                {
                    "id": response_id,
                    "object": "chat.completion.chunk",
                    "created": now,
                    "model": "param-compare-v2",
                    "choices": [
                        {
                            "index": 0,
                            "delta": {},
                            "finish_reason": "stop",
                        }
                    ],
                },
                ensure_ascii=False,
            )
            + "\n\n"
        )
        yield "data: [DONE]\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


def mount_param_compare_v2_chat_bridge(app) -> None:
    workflow = ParamCompareV2Workflow()

    @app.middleware("http")
    async def param_compare_v2_chat_bridge(request: Request, call_next):
        if request.method.upper() != "POST" or request.url.path != "/v1/chat/completions":
            return await call_next(request)

        body_bytes = await request.body()
        forwarded_request = _clone_request(request, body_bytes)
        if not body_bytes:
            return await call_next(forwarded_request)

        try:
            body = json.loads(body_bytes.decode("utf-8"))
        except Exception:
            return await call_next(forwarded_request)

        messages = body.get("messages") or []
        user_text = _last_user_text(messages)
        if not user_text:
            return await call_next(forwarded_request)

        selection_mode, selected_items = parse_chat_request(user_text)
        user_decision = parse_user_decision(user_text)
        waiting_run = workflow.state.get_active_waiting_run(_conversation_id(body))
        if selection_mode is None and is_v2_rerun_request(user_text):
            selection_mode, selected_items = previous_v2_start_context(messages)

        if waiting_run is not None:
            result = workflow.resume(
                ResumeRequest(
                    conversation_id=_conversation_id(body),
                    user_request_text=user_text,
                    decision=user_decision,
                )
            )
            public_download_url = _absolute_download_url(result.download_url, request) if result.download_url else None
            if body.get("stream"):
                return _streaming_response(result, download_url=public_download_url)
            return JSONResponse(_completion_payload(result, download_url=public_download_url))

        if selection_mode is None and not has_v2_intent(user_text):
            return await call_next(forwarded_request)

        result = workflow.start(
            StartRequest(
                conversation_id=_conversation_id(body),
                user_request_text=user_text,
                user_id=_user_id(body),
                selection_mode=selection_mode,
                selected_items=selected_items,
                input_file_path=body.get("input_file_path"),
                attachments=_collect_attachments(body, messages),
            )
        )
        public_download_url = _absolute_download_url(result.download_url, request) if result.download_url else None
        if body.get("stream"):
            return _streaming_response(result, download_url=public_download_url)
        return JSONResponse(_completion_payload(result, download_url=public_download_url))
