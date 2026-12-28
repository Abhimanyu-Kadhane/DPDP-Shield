from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.provider import mock_chat_completion
from app.schemas import ChatRequest
from app.transformation import Mode, Transformer

MODEL = "mock"
TRANSFORMATION_MODE: Mode = "tokenize"

app = FastAPI(title="DPDP Shield", openapi_url=None)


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
        transformer = Transformer(TRANSFORMATION_MODE)
        messages = transformer.transform_messages(chat_request.messages)
        provider_request = {
            "model": MODEL,
            "messages": [
                {"role": message.role, "content": message.content} for message in messages
            ],
        }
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
