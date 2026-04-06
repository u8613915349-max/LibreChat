import os
import time
import uuid
import json
from typing import Any, Dict, List

from fastapi import FastAPI, HTTPException, Request, Body
from fastapi.responses import StreamingResponse
from openai import OpenAI
from langgraph.graph import StateGraph, START, END

from services.drive_connector import (
    get_drive_tool_definitions,
    is_drive_tools_available,
    mount_drive_connector,
    run_drive_tool,
)


OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY:
    raise RuntimeError("OPENAI_API_KEY nincs beállítva a brain konténerben.")

client = OpenAI(api_key=OPENAI_API_KEY)


def sanitize_messages(messages: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    if not isinstance(messages, list):
        return out

    for m in messages:
        if not isinstance(m, dict):
            continue
        role = m.get("role")
        if not isinstance(role, str) or not role:
            continue
        content = m.get("content", "")
        out.append({"role": role, "content": content})
    return out


def get_last_user_text(messages: List[Dict[str, Any]]) -> str:
    for msg in reversed(messages):
        if msg.get("role") == "user":
            content = msg.get("content", "")
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                parts = []
                for item in content:
                    if isinstance(item, dict):
                        if item.get("type") in ("text", "input_text"):
                            parts.append(item.get("text", ""))
                return "\n".join(parts)
    return ""


def route_question(state: Dict[str, Any]) -> Dict[str, Any]:
    text = get_last_user_text(state["messages"]).lower()

    coding_keywords = [
        "python", "javascript", "typescript", "sql", "api", "docker", "kód",
        "program", "script", "függvény", "hiba", "bug", "refaktor", "endpoint"
    ]

    hard_keywords = [
        "stratégia", "architektúra", "trade-off", "komplex", "komplexitás",
        "rendszerterv", "tervezd meg", "hasonlítsd össze", "optimalizáld",
        "miért jobb", "döntés", "üzleti logika", "enterprise", "skálázás"
    ]

    docs_keywords = [
        "garancia", "kézikönyv", "manual", "használati", "útmutató",
        "dokumentum", "szabályzat", "belső anyag", "forrás", "hivatkozás"
    ]

    if any(k in text for k in coding_keywords):
        state["route"] = "coding"
    elif any(k in text for k in hard_keywords):
        state["route"] = "hard"
    elif any(k in text for k in docs_keywords):
        state["route"] = "docs"
    else:
        state["route"] = "default"

    return state


def select_model_and_reasoning(state: Dict[str, Any]) -> Dict[str, Any]:
    route = state["route"]

    if route == "coding":
        state["real_model"] = "gpt-5.3-codex"
        state["reasoning_effort"] = "high"
    elif route == "hard":
        state["real_model"] = "gpt-5.4-pro"
        state["reasoning_effort"] = "xhigh"
    elif route == "docs":
        state["real_model"] = "gpt-5.4"
        state["reasoning_effort"] = "xhigh"
    else:
        state["real_model"] = "gpt-5.4"
        state["reasoning_effort"] = "high"

    return state


def build_instructions(state: Dict[str, Any]) -> Dict[str, Any]:
    route = state["route"]

    if route == "coding":
        state["instructions"] = (
            "Te a cég belső fejlesztői segítője vagy. "
            "A felhasználó lehet, hogy nem programozó, ezért köznyelven, rövid mondatokban, lépésről lépésre dolgozz. "
            "Először röviden írd le, mit fogsz csinálni. "
            "Aztán add meg a teljes, működő kódot. "
            "Írd le, milyen fájlt kell létrehozni, hogyan kell futtatni, és mit kell ellenőrizni. "
            "Ne találj ki nem létező fájlokat, API-kat vagy környezetet. "
            "Ha valami nem biztos, mondd ki egyértelműen."
        )
    elif route == "hard":
        state["instructions"] = (
            "Te a cég belső senior megoldástervezője vagy. "
            "A válasz legyen magyarul, nagyon pontos, tömör, de lényegre törő. "
            "Mutasd meg a döntési szempontokat, kockázatokat, trade-offokat és a javasolt irányt. "
            "Ne találj ki tényeket."
        )
    elif route == "docs":
        state["instructions"] = (
            "Te a cég belső dokumentum-alapú segítője vagy. "
            "Csak biztos információt állíts. "
            "Ha nincs elég adat, mondd azt: Ehhez nincs elég adat. "
            "Törekedj a rövid, jól ellenőrizhető válaszra."
        )
    else:
        state["instructions"] = (
            "Te a cég belső asszisztense vagy. "
            "Magyarul, rövid mondatokban, érthetően válaszolj. "
            "Ha nincs biztos adat, ne találj ki semmit."
        )

    if is_drive_tools_available():
        state["instructions"] += (
            " Ha a felhasználó Google Drive, Google Sheets vagy Excel adatot kér, használd a rendelkezésre álló Drive eszközöket. "
            "Ne találj ki táblázati adatot, hanem keresd meg és olvasd ki a megfelelő fájlt."
        )

    return state


def serialize_response_item(item: Any) -> Dict[str, Any] | None:
    if isinstance(item, dict):
        return item
    if hasattr(item, "model_dump"):
        dumped = item.model_dump(mode="json", exclude_none=True)
        if isinstance(dumped, dict):
            return dumped
    return None


def call_model(state: Dict[str, Any]) -> Dict[str, Any]:
    real_model = state["real_model"]
    reasoning_effort = state["reasoning_effort"]
    tool_definitions = get_drive_tool_definitions() if is_drive_tools_available() else []

    print(
        f"[Brain] route={state['route']} "
        f"model={real_model} "
        f"reasoning={reasoning_effort}"
    )

    request_input: List[Any] = list(state["messages"])
    response = client.responses.create(
        model=real_model,
        input=request_input,
        instructions=state["instructions"],
        reasoning={"effort": reasoning_effort},
        tools=tool_definitions or None,
        store=False,
    )

    for _ in range(6):
        output_items = list(getattr(response, "output", []) or [])
        function_calls = [item for item in output_items if getattr(item, "type", "") == "function_call"]
        if not function_calls:
            state["assistant_text"] = getattr(response, "output_text", "") or ""
            return state

        serialized_items = [item for item in (serialize_response_item(output) for output in output_items) if item]
        request_input.extend(serialized_items)
        for function_call in function_calls:
            try:
                arguments = json.loads(getattr(function_call, "arguments", "") or "{}")
            except json.JSONDecodeError:
                arguments = {}
            tool_output = run_drive_tool(getattr(function_call, "name", ""), arguments)
            request_input.append(
                {
                    "type": "function_call_output",
                    "call_id": getattr(function_call, "call_id", ""),
                    "output": tool_output,
                }
            )

        response = client.responses.create(
            model=real_model,
            input=request_input,
            instructions=state["instructions"],
            reasoning={"effort": reasoning_effort},
            tools=tool_definitions or None,
            store=False,
        )

    state["assistant_text"] = getattr(response, "output_text", "") or ""
    return state


graph = StateGraph(dict)
graph.add_node("route_question", route_question)
graph.add_node("select_model_and_reasoning", select_model_and_reasoning)
graph.add_node("build_instructions", build_instructions)
graph.add_node("call_model", call_model)

graph.add_edge(START, "route_question")
graph.add_edge("route_question", "select_model_and_reasoning")
graph.add_edge("select_model_and_reasoning", "build_instructions")
graph.add_edge("build_instructions", "call_model")
graph.add_edge("call_model", END)

compiled_graph = graph.compile()

app = FastAPI()


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/v1/chat/completions")
async def chat_completions(req: Request, body: Dict[str, Any] = Body(...)):
    requested_model = body.get("model")
    messages_raw = body.get("messages")
    stream = bool(body.get("stream", False))

    if not requested_model or not isinstance(requested_model, str):
        raise HTTPException(status_code=400, detail="Missing or invalid 'model'.")

    messages = sanitize_messages(messages_raw)
    if not messages:
        raise HTTPException(status_code=400, detail="Missing or invalid 'messages'.")

    try:
        result = compiled_graph.invoke(
            {
                "requested_model": requested_model,
                "messages": messages,
            }
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    assistant_text = result.get("assistant_text", "")

    if not stream:
        return {
            "id": "chatcmpl-" + uuid.uuid4().hex,
            "object": "chat.completion",
            "created": int(time.time()),
            "model": requested_model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": assistant_text},
                    "finish_reason": "stop",
                }
            ],
        }

    created = int(time.time())
    resp_id = "chatcmpl-" + uuid.uuid4().hex

    chunk_size = 60
    pieces = [assistant_text[i : i + chunk_size] for i in range(0, len(assistant_text), chunk_size)]
    if not pieces:
        pieces = [""]

    def sse_generator():
        first = True
        for p in pieces:
            delta: Dict[str, Any] = {"content": p}
            if first:
                delta["role"] = "assistant"
                first = False

            payload = {
                "id": resp_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": requested_model,
                "choices": [
                    {
                        "index": 0,
                        "delta": delta,
                        "finish_reason": None,
                    }
                ],
            }
            yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

        end_payload = {
            "id": resp_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": requested_model,
            "choices": [
                {
                    "index": 0,
                    "delta": {},
                    "finish_reason": "stop",
                }
            ],
        }
        yield f"data: {json.dumps(end_payload, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(sse_generator(), media_type="text/event-stream")

try:
    mount_drive_connector(app)
except Exception as e:
    import traceback
    print(f"drive connector mount failed: {e}")
    traceback.print_exc()
try:
    from services.param_compare_v2.api import mount_param_compare_v2
    mount_param_compare_v2(app)
except Exception as e:
    import traceback
    print(f"param_compare_v2 mount failed: {e}")
    traceback.print_exc()
try:
    from services.param_compare_v2.chat_bridge import mount_param_compare_v2_chat_bridge
    mount_param_compare_v2_chat_bridge(app)
except Exception as e:
    import traceback
    print(f"param_compare_v2 chat bridge mount failed: {e}")
    traceback.print_exc()
try:
    from services.param_compare.api import mount_param_compare
    mount_param_compare(app)
except Exception as e:
    import traceback
    print(f"param_compare mount failed: {e}")
    traceback.print_exc()
try:
    from services.param_compare.chat_bridge import mount_param_compare_chat_bridge
    mount_param_compare_chat_bridge(app)
except Exception as e:
    import traceback
    print(f"param_compare chat bridge mount failed: {e}")
    traceback.print_exc()
