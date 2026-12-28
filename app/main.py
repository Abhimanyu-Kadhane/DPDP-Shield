from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.schemas import ChatRequest

app = FastAPI(title="DPDP Shield", openapi_url=None)


@app.post("/v1/chat/completions")
async def validate_chat_request(request: Request) -> JSONResponse:
    content_type = request.headers.get("content-type", "")
    media_type = content_type.partition(";")[0].strip().lower()
    if media_type != "application/json":
        return JSONResponse(
            status_code=415,
            content={
                "error": {
                    "code": "unsupported_media_type",
                    "message": "Content-Type must be application/json.",
                }
            },
        )

    body = await request.body()
    try:
        ChatRequest.model_validate_json(body)
    except ValidationError:
        return JSONResponse(
            status_code=400,
            content={
                "error": {
                    "code": "invalid_request",
                    "message": "Invalid chat request.",
                }
            },
        )

    return JSONResponse({"status": "validated"})
