# DPDP Shield

DPDP Shield is a self-hosted privacy gateway project for text chat.

## Set up on macOS

Use Python 3.12. From the project root, create a virtual environment and install the pinned dependencies.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Run locally

```sh
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

The server listens on `127.0.0.1:8000` with request access logging and API documentation disabled.

## Send a chat request

`POST /v1/chat/completions` accepts `application/json`, with or without parameters such as `charset=utf-8`. The JSON object must contain `model` set to `"mock"` and a nonempty `messages` list. Each message must contain a `role` of `system`, `user`, or `assistant` and a plain text `content` string.

```sh
curl -sS http://127.0.0.1:8000/v1/chat/completions \
  -H 'Content-Type: application/json; charset=utf-8' \
  --data '{"model":"mock","messages":[
    {"role":"system","content":"Summarize the refund issue."},
    {"role":"user","content":"I emailed a@example.com twice."},
    {"role":"assistant","content":"Did a@example.com reply?"},
    {"role":"user","content":"No. Ask b@example.com about ORD-4721."}
  ]}'
```

| HTTP status | Response |
| --- | --- |
| `200` | `{"model":"mock","choices":[{"message":{"role":"assistant","content":"The customer is waiting for a refund."}}]}` |
| `400` | `{"error":{"code":"invalid_request","message":"Invalid chat request."}}` |
| `415` | `{"error":{"code":"unsupported_media_type","message":"Content-Type must be application/json."}}` |

Malformed JSON, invalid fields and extra fields return `400`. Missing or unsupported media types return `415`. Images, multimodal content, tools, and streaming options (including `stream: false`) are unsupported.

## Standalone identifier detection

`app.detection.detect(text)` scans one string for three kinds of candidates:

- `EMAIL` covers common ASCII email addresses with dotted domains and a final suffix of at least two letters, such as `support+refund@example.co.in`.
- `MOBILE` covers ten ASCII digits starting with `6`–`9`, with optional `+91` and an optional single ASCII space or hyphen after the prefix or between the two five-digit groups.
- `PAN` covers five ASCII letters, four ASCII digits and one ASCII letter, in any letter case.

Each candidate records a category and a zero-based character range in the original Python string. The start is inclusive and the end is exclusive. The detector returns overlapping candidates and uses structural rules, so it may flag lookalikes or miss unsupported formats.

## Standalone conversation transformation

Create one `app.transformation.Transformer` per request. `transform_messages(messages)` returns fresh `ChatMessage` objects in the original order and roles. `transform_text(text)` transforms one string using the same request-local state. Both operate in memory.

The default `tokenize` mode assigns numbered labels such as `[EMAIL_1]` and reuses them for the same category and exact original value within the request. The `mask` mode uses category labels such as `[EMAIL]`. In either mode, overlaps between different categories produce one `[REDACTED]` covering the entire overlapping region.

## Run the tests

```sh
python -m pytest
```

## Current limitations

The gateway uses the in-process mock provider with a fixed synthetic assistant reply.
