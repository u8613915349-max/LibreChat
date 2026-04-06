from __future__ import annotations

import json
import logging
import os
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

from fastapi import Request
from fastapi.responses import JSONResponse, StreamingResponse

from .models import ResumeRequest, StartRequest, WorkflowResult
from .selectors import parse_chat_request, parse_user_decision
from .workflow import ParamCompareWorkflow

logger = logging.getLogger("brain.param_compare.chat_bridge")


def _extract_text(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: List[str] = []
        for item in content:
            if isinstance(item, str) and item.strip():
                parts.append(item.strip())
                continue
            if not isinstance(item, dict):
                continue
            for key in ("text", "content", "value"):
                value = item.get(key)
                if isinstance(value, str) and value.strip():
                    parts.append(value.strip())
                    break
        return "\n".join(parts).strip()
    return ""


def _last_user_text(messages: List[Dict[str, Any]]) -> str:
    for msg in reversed(messages or []):
        if msg.get("role") != "user":
            continue
        text = _extract_text(msg.get("content"))
        if text:
            return text
    return ""


def _last_assistant_text(messages: List[Dict[str, Any]]) -> str:
    for msg in reversed(messages or []):
        if msg.get("role") != "assistant":
            continue
        text = _extract_text(msg.get("content"))
        if text:
            return text
    return ""


def _has_explicit_start_intent(text: str) -> bool:
    t = text.strip().lower()
    markers = (
        "hasonlítsd",
        "hasonlitsd",
        "összehasonl",
        "osszehasonl",
        "csináld meg",
        "csinald meg",
        "indíts",
        "indits",
        "futtasd",
        "új futás",
        "uj futas",
        "új összehasonlítás",
        "uj osszehasonlitas",
    )
    return any(marker in t for marker in markers)


def _has_v2_style_intent(text: str) -> bool:
    t = text.strip().lower()
    return any(marker in t for marker in ("adatellenőrz", "adatellenorz", "adat ellenőrz", "adat ellenorz", "adat audit"))


def _has_rerun_intent(text: str) -> bool:
    t = text.strip().lower()
    markers = (
        "csináld meg újra",
        "csinald meg ujra",
        "futtasd újra",
        "futtasd ujra",
        "indítsd újra",
        "inditsd ujra",
    )
    short_forms = {"újra", "ujra", "megint", "ismét", "ismet"}
    return any(marker in t for marker in markers) or t in short_forms


def _previous_start_context(messages: List[Dict[str, Any]]) -> Tuple[Optional[str], List[str]]:
    skipped_latest_user = False

    for msg in reversed(messages or []):
        if msg.get("role") != "user":
            continue

        text = _extract_text(msg.get("content"))
        if not text:
            continue

        if not skipped_latest_user:
            skipped_latest_user = True
            continue

        selection_mode, selected_items, _ = parse_chat_request(text)
        if selection_mode is None:
            continue

        return selection_mode, selected_items

    return None, []


def _pick_waiting_run_by_message_context(waiting_runs: List[Any], messages: List[Dict[str, Any]]) -> Tuple[Optional[Any], int]:
    if not waiting_runs:
        return None, 0
    assistant_text = _last_assistant_text(messages)
    if not assistant_text:
        return waiting_runs[0], 0

    best_run: Optional[Any] = None
    best_score = 0
    for run in waiting_runs:
        question = getattr(run, "current_question", None)
        if not question:
            continue
        score = 0
        prompt = getattr(question, "prompt", None)
        if isinstance(prompt, str) and prompt and prompt in assistant_text:
            score += 5
        for marker in (getattr(question, "left_name", None), getattr(question, "right_name", None), getattr(question, "sku", None)):
            if isinstance(marker, str) and marker and marker in assistant_text:
                score += 1
        if score > best_score:
            best_score = score
            best_run = run

    if best_run is not None:
        return best_run, best_score
    return waiting_runs[0], 0


def _collect_attachments(body: Dict[str, Any], messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []

    def add_item(value: Any) -> None:
        if not isinstance(value, dict):
            return
        items.append(value)
        for key in ("file", "attachment", "asset", "metadata"):
            nested = value.get(key)
            if isinstance(nested, dict):
                items.append(nested)

    def add_many(value: Any) -> None:
        if isinstance(value, list):
            for item in value:
                add_item(item)
        elif isinstance(value, dict):
            add_item(value)

    def add_tool_resources(value: Any) -> None:
        if not isinstance(value, dict):
            return
        for resource in value.values():
            if not isinstance(resource, dict):
                continue
            add_many(resource.get("files"))
            file_ids = resource.get("file_ids")
            if isinstance(file_ids, list):
                for file_id in file_ids:
                    if isinstance(file_id, str) and file_id:
                        items.append({"file_id": file_id, "source": "tool_resource"})

    add_many(body.get("attachments"))
    add_many(body.get("files"))
    add_tool_resources(body.get("tool_resources"))

    for msg in messages or []:
        if msg.get("role") != "user":
            continue
        add_many(msg.get("attachments"))
        add_many(msg.get("files"))
        add_tool_resources(msg.get("tool_resources"))
        content = msg.get("content")
        if isinstance(content, list):
            for item in content:
                if not isinstance(item, dict):
                    continue
                if item.get("type") in {"file", "input_file", "attachment"}:
                    add_item(item)
                    continue
                if any(k in item for k in ("path", "local_path", "file_path", "tmp_path", "url", "download_url", "href")):
                    add_item(item)

    deduped: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for item in items:
        signature = "|".join(
            [
                str(item.get("file_id", "")),
                str(item.get("path", "")),
                str(item.get("local_path", "")),
                str(item.get("file_path", "")),
                str(item.get("tmp_path", "")),
                str(item.get("url", "")),
                str(item.get("download_url", "")),
                str(item.get("href", "")),
                str(item.get("filepath", "")),
                str(item.get("filename", "")),
            ]
        )
        if signature in seen:
            continue
        seen.add(signature)
        deduped.append(item)

    return deduped


def _conversation_id(body: Dict[str, Any]) -> str:
    for key in ("conversationId", "conversation_id", "chat_id", "session_id", "id"):
        value = body.get(key)
        if value:
            return str(value)
    return f"param-compare-{uuid.uuid4()}"


def _user_id(body: Dict[str, Any]) -> str | None:
    user = body.get("user")
    if isinstance(user, str) and user:
        return user
    if isinstance(user, dict):
        for key in ("id", "_id", "userId", "user_id"):
            value = user.get(key)
            if isinstance(value, str) and value:
                return value
    for key in ("userId", "user_id"):
        value = body.get(key)
        if isinstance(value, str) and value:
            return value
    return None


def _absolute_download_url(download_url: str, request: Request) -> str:
    if download_url.startswith("http://") or download_url.startswith("https://"):
        return download_url

    path = download_url if download_url.startswith("/") else f"/{download_url}"

    public_base_url = (os.getenv("LIBRECHAT_PUBLIC_BASE_URL") or os.getenv("DOMAIN_SERVER") or "").strip().rstrip("/")
    if public_base_url:
        return f"{public_base_url}{path}"

    scheme = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    host = host.split(",")[0].strip()
    prefix = (request.headers.get("x-forwarded-prefix") or "").rstrip("/")
    if host.startswith("brain:"):
        return f"http://localhost:8000{path}"
    if host.startswith("api:"):
        return f"http://localhost:3080{path}"
    return f"{scheme}://{host}{prefix}{path}"


def _result_text(result: WorkflowResult, download_url: str | None = None) -> str:
    if result.question and result.question.prompt:
        return result.question.prompt

    lines: List[str] = [result.message]
    if result.summary:
        lines.append(f"Összes sor: {result.summary.get('rows_total', 0)}")
        lines.append(f"Eltérés: {result.summary.get('mismatches', 0)}")
        lines.append(f"Hiányzó mező: {result.summary.get('missing', 0)}")
        if result.summary.get("user_confirmed", 0):
            lines.append(f"Felhasználói megerősítés: {result.summary.get('user_confirmed', 0)}")
    final_download_url = download_url or result.download_url
    if final_download_url:
        lines.append(f"Riport letoltes: {final_download_url}")
    return "\n".join([line for line in lines if line])


def _completion_payload(result: WorkflowResult, download_url: str | None = None) -> Dict[str, Any]:
    content = _result_text(result, download_url=download_url)
    now = int(time.time())
    return {
        "id": f"chatcmpl-param-compare-{result.run_id or 'no-run'}",
        "object": "chat.completion",
        "created": now,
        "model": "param-compare",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {
                    "role": "assistant",
                    "content": content,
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
    response_id = f"chatcmpl-param-compare-{result.run_id or 'no-run'}"

    def gen():
        chunk1 = {
            "id": response_id,
            "object": "chat.completion.chunk",
            "created": now,
            "model": "param-compare",
            "choices": [
                {
                    "index": 0,
                    "delta": {"role": "assistant", "content": content},
                    "finish_reason": None,
                }
            ],
        }
        yield f"data: {json.dumps(chunk1, ensure_ascii=False)}\n\n"
        chunk2 = {
            "id": response_id,
            "object": "chat.completion.chunk",
            "created": now,
            "model": "param-compare",
            "choices": [
                {
                    "index": 0,
                    "delta": {},
                    "finish_reason": "stop",
                }
            ],
        }
        yield f"data: {json.dumps(chunk2, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


def _clone_request(request: Request, body_bytes: bytes) -> Request:
    async def receive() -> Dict[str, Any]:
        return {"type": "http.request", "body": body_bytes, "more_body": False}

    return Request(request.scope, receive)


def mount_param_compare_chat_bridge(app) -> None:
    workflow = ParamCompareWorkflow()

    @app.middleware("http")
    async def param_compare_chat_bridge(request: Request, call_next):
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

        conversation_id = _conversation_id(body)
        user_id = _user_id(body)
        waiting_run = workflow.state.get_active_waiting_run(conversation_id)
        selection_mode, selected_items, _ = parse_chat_request(user_text)
        user_decision = parse_user_decision(user_text)
        rerun_intent = _has_rerun_intent(user_text)

        if _has_v2_style_intent(user_text):
            return await call_next(forwarded_request)

        if selection_mode is None and user_decision == "unknown" and rerun_intent:
            selection_mode, selected_items = _previous_start_context(messages)
            if selection_mode is not None:
                logger.info(
                    "param_compare rerun inferred from message history: conversation_id=%s selection_mode=%s selected_items=%s",
                    conversation_id,
                    selection_mode,
                    selected_items,
                )

        if waiting_run is not None and user_decision == "unknown":
            if selection_mode is None or not _has_explicit_start_intent(user_text):
                result = workflow.resume(
                    ResumeRequest(
                        conversation_id=waiting_run.conversation_id,
                        user_request_text=user_text,
                        decision="unknown",
                    )
                )
                if body.get("stream"):
                    return _streaming_response(result)
                return JSONResponse(_completion_payload(result))

        is_resume = waiting_run is not None and user_decision != "unknown"
        is_start = selection_mode is not None

        if not is_start and not is_resume:
            return await call_next(forwarded_request)

        attachments = _collect_attachments(body, messages)
        if is_start and not attachments:
            logger.info(
                "param_compare start without attachment metadata: conversation_id=%s body_keys=%s",
                conversation_id,
                sorted(list(body.keys())),
            )
        logger.info(
            "param_compare chat bridge intercepted conversation_id=%s start=%s resume=%s attachments=%s",
            conversation_id,
            is_start,
            is_resume,
            len(attachments),
        )

        if is_resume:
            result = workflow.resume(
                ResumeRequest(
                    conversation_id=conversation_id,
                    user_request_text=user_text,
                    decision=user_decision,
                )
            )
        else:
            result = workflow.start(
                StartRequest(
                    conversation_id=conversation_id,
                    user_request_text=user_text,
                    user_id=user_id,
                    selection_mode=selection_mode,
                    selected_items=selected_items,
                    input_file_path=body.get("input_file_path"),
                    attachments=attachments,
                )
            )
            if result.status == "error" and "forrás Excel" in result.message:
                logger.warning(
                    "param_compare failed to resolve input file: conversation_id=%s attachments_count=%s attachment_sample=%s",
                    conversation_id,
                    len(attachments),
                    attachments[:2],
                )

        public_download_url = None
        if result.download_url:
            public_download_url = _absolute_download_url(result.download_url, request)

        if body.get("stream"):
            return _streaming_response(result, download_url=public_download_url)
        return JSONResponse(_completion_payload(result, download_url=public_download_url))
