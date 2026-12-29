import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app import transformation
from app.detection import Span, span_sort_key
from app.person import load_person_recognizer
from app.policy import CATEGORY_POLICY_ENV, PolicyBlocked, parse_category_policy
from app.provider import mock_chat_completion
from app.schemas import ChatRequest

MODEL = "mock"
TRANSFORMATION_MODE: transformation.Mode = "tokenize"
DETECTION_MODE_ENV = "DPDP_DETECTION_MODE"
DetectionMode = Literal["rules", "hybrid"]


def get_detection_mode() -> DetectionMode:
    mode = os.getenv(DETECTION_MODE_ENV, "rules")
    if mode == "rules" or mode == "hybrid":
        return mode
    raise RuntimeError(f"{DETECTION_MODE_ENV} must be 'rules' or 'hybrid'.")


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    hybrid = get_detection_mode() == "hybrid"
    category_policy = parse_category_policy(os.getenv(CATEGORY_POLICY_ENV), hybrid=hybrid)
    recognizer = load_person_recognizer() if hybrid else None

    def configured_detector(text: str) -> list[Span]:
        candidates = transformation.detect(text)
        if recognizer is not None:
            candidates.extend(recognizer(text))
            candidates.sort(key=span_sort_key)
        return candidates

    application.state.detector = configured_detector
    application.state.category_policy = category_policy
    try:
        yield
    finally:
        del application.state.detector
        del application.state.category_policy


app = FastAPI(title="DPDP Shield", openapi_url=None, lifespan=lifespan)


def _error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
    )


@app.post("/v1/chat/completions")
async def chat_completion(request: Request) -> JSONResponse:
    content_type = request.headers.get("content-type", "")
    media_type = content_type.partition(";")[0].strip().lower()
    if media_type != "application/json":
        return _error_response(
            415, "unsupported_media_type", "Content-Type must be application/json."
        )

    body = await request.body()
    try:
        chat_request = ChatRequest.model_validate_json(body)
    except ValidationError:
        return _error_response(400, "invalid_request", "Invalid chat request.")

    try:
        transformer = transformation.Transformer(
            TRANSFORMATION_MODE, request.app.state.detector, policy=request.app.state.category_policy
        )
        messages = transformer.transform_messages(chat_request.messages)
        provider_request = {
            "model": MODEL,
            "messages": [
                {"role": message.role, "content": message.content} for message in messages
            ],
        }
    except PolicyBlocked:
        return _error_response(403, "request_blocked", "Request blocked by local policy.")
    except Exception:
        return _error_response(
            500, "request_processing_failed", "Could not process the chat request."
        )

    try:
        reply = mock_chat_completion(provider_request)
        if not isinstance(reply, dict) or reply.get("role") != "assistant":
            raise ValueError("Expected an assistant message.")
        reply_text = reply.get("content")
        if not isinstance(reply_text, str):
            raise ValueError("Expected text content.")
        reply_text.encode("utf-8")  # Reject text the JSON response cannot encode.
    except Exception:
        return _error_response(
            502, "provider_failure", "Provider failed to return a usable reply."
        )

    try:
        content = transformer.transform_text(reply_text)
    except PolicyBlocked:
        return _error_response(403, "reply_blocked", "Provider reply withheld by local policy.")
    except Exception:
        return _error_response(
            500, "reply_processing_failed", "Could not process the provider reply."
        )

    return JSONResponse(
        {
            "model": MODEL,
            "choices": [{"message": {"role": "assistant", "content": content}}],
        }
    )
