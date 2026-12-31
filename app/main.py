import os
import time
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from app import consent, transformation
from app.detection import Category, Detector, Span, span_sort_key
from app.person import load_person_recognizer
from app.policy import CATEGORY_POLICY_ENV, PolicyBlocked, parse_category_policy
from app.provider import mock_chat_completion
from app.schemas import ChatRequest

MODEL = "mock"
TRANSFORMATION_MODE: transformation.Mode = "tokenize"
DETECTION_MODE_ENV = "DPDP_DETECTION_MODE"
_PLAYGROUND_DIR = Path(__file__).resolve().with_name("playground")
DetectionMode = Literal["rules", "hybrid"]
_ChatResult = tuple[int, dict[str, object]]


@dataclass
class _PreviewObservations:
    provider_payload: dict[str, object] | None = None
    request_categories: Counter[Category] = field(default_factory=Counter)
    reply_categories: Counter[Category] = field(default_factory=Counter)

    def observe_detector(self, detector: Detector) -> Detector:
        def detect_and_count(text: str) -> list[Span]:
            candidates = detector(text)
            # Reply detection only runs after the mock call boundary.
            counts = (
                self.request_categories if self.provider_payload is None else self.reply_categories
            )
            counts.update(span.category for span in candidates)
            return candidates

        return detect_and_count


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

    consent_retention_seconds = consent.get_retention_seconds()
    try:
        consent_db = consent.database_path()
        await run_in_threadpool(consent.initialize_database, consent_db)
    except Exception:
        raise RuntimeError("Could not initialize consent storage.") from None

    def configured_detector(text: str) -> list[Span]:
        candidates = transformation.detect(text)
        if recognizer is not None:
            candidates.extend(recognizer(text))
            candidates.sort(key=span_sort_key)
        return candidates

    application.state.detector = configured_detector
    application.state.category_policy = category_policy
    application.state.consent_db = consent_db
    application.state.consent_retention_seconds = consent_retention_seconds
    try:
        yield
    finally:
        del application.state.detector
        del application.state.category_policy
        del application.state.consent_db
        del application.state.consent_retention_seconds


app = FastAPI(title="DPDP Shield", openapi_url=None, lifespan=lifespan)


def _chat_error(status_code: int, code: str, message: str) -> _ChatResult:
    return status_code, {"error": {"code": code, "message": message}}


async def _process_chat(
    request: Request, observations: _PreviewObservations | None = None
) -> _ChatResult:
    content_type = request.headers.get("content-type", "")
    media_type = content_type.partition(";")[0].strip().lower()
    if media_type != "application/json":
        return _chat_error(
            415, "unsupported_media_type", "Content-Type must be application/json."
        )

    body = await request.body()
    try:
        chat_request = ChatRequest.model_validate_json(body)
    except ValidationError:
        return _chat_error(400, "invalid_request", "Invalid chat request.")

    headers = request.headers.items()
    subjects = [value for name, value in headers if name.lower() == "x-dpdp-subject-id"]
    purposes = [value for name, value in headers if name.lower() == "x-dpdp-purpose"]
    if (
        len(subjects) != 1 or len(purposes) != 1
        or not consent.valid_context(subjects[0], purposes[0])
    ):
        return _chat_error(400, "invalid_consent_context", "Invalid consent context.")

    try:
        decision = await run_in_threadpool(
            consent.lookup_decision, request.app.state.consent_db,
            subjects[0], purposes[0], request.app.state.consent_retention_seconds,
        )
    except Exception:
        return _chat_error(503, "consent_unavailable", "Could not verify consent.")
    if decision != "granted":
        return _chat_error(403, "consent_denied", "Consent is required for this purpose.")

    try:
        detector = request.app.state.detector
        if observations is not None:
            detector = observations.observe_detector(detector)
        transformer = transformation.Transformer(
            TRANSFORMATION_MODE, detector, policy=request.app.state.category_policy
        )
        messages = transformer.transform_messages(chat_request.messages)
        provider_request = {
            "model": MODEL,
            "messages": [
                {"role": message.role, "content": message.content} for message in messages
            ],
        }
    except PolicyBlocked:
        return _chat_error(403, "request_blocked", "Request blocked by local policy.")
    except Exception:
        return _chat_error(
            500, "request_processing_failed", "Could not process the chat request."
        )

    try:
        if observations is not None:
            observations.provider_payload = deepcopy(provider_request)
        reply = mock_chat_completion(provider_request)
        if not isinstance(reply, dict) or reply.get("role") != "assistant":
            raise ValueError("Expected an assistant message.")
        reply_text = reply.get("content")
        if not isinstance(reply_text, str):
            raise ValueError("Expected text content.")
        reply_text.encode("utf-8")  # Reject text the JSON response cannot encode.
    except Exception:
        return _chat_error(
            502, "provider_failure", "Provider failed to return a usable reply."
        )

    try:
        content = transformer.transform_text(reply_text)
    except PolicyBlocked:
        return _chat_error(403, "reply_blocked", "Provider reply withheld by local policy.")
    except Exception:
        return _chat_error(
            500, "reply_processing_failed", "Could not process the provider reply."
        )

    return 200, {
        "model": MODEL,
        "choices": [{"message": {"role": "assistant", "content": content}}],
    }


@app.post("/v1/chat/completions")
async def chat_completion(request: Request) -> JSONResponse:
    status_code, body = await _process_chat(request)
    return JSONResponse(status_code=status_code, content=body)


@app.get("/playground")
async def playground() -> FileResponse:
    return FileResponse(
        _PLAYGROUND_DIR / "index.html",
        media_type="text/html",
        headers={
            "Content-Security-Policy": (
                "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
                "img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
            ),
        },
    )


@app.get("/playground/styles.css")
async def playground_styles() -> FileResponse:
    return FileResponse(_PLAYGROUND_DIR / "styles.css", media_type="text/css")


@app.get("/playground/playground.js")
async def playground_script() -> FileResponse:
    return FileResponse(_PLAYGROUND_DIR / "playground.js", media_type="text/javascript")


@app.post("/playground/preview")
async def playground_preview(request: Request) -> JSONResponse:
    start = time.perf_counter()
    observations = _PreviewObservations()
    status_code, body = await _process_chat(request, observations)
    elapsed_ms = (time.perf_counter() - start) * 1000
    return JSONResponse(
        status_code=status_code,
        headers={"Cache-Control": "no-store"},
        content={
            "provider_called": observations.provider_payload is not None,
            "provider_payload": observations.provider_payload,
            "request_categories": observations.request_categories,
            "reply_categories": observations.reply_categories,
            "elapsed_ms": elapsed_ms,
            "response": body,
        },
    )
