# DPDP Shield

DPDP Shield is a self-hosted HTTP gateway for text chat. It checks local consent for the requested purpose, then replaces detected email addresses, Indian mobile numbers, PANs, Aadhaar numbers, UPI payment addresses, and bank account numbers before passing a conversation to an in-process mock provider. It also scans the assistant reply before returning it. The default local setup needs no API key or model download.

## Run with Docker Compose

Start Docker Desktop or another Docker environment with Compose. From the project root, run the gateway and built-in mock in one container.

```sh
docker compose up --build
```

Open the [playground](http://127.0.0.1:8000/playground). In a second terminal, grant consent for the default synthetic subject and purpose, then select **Run preview**.

```sh
docker compose exec gateway python -m app.consent grant demo_001 support_summary
```

Withdraw consent, clean up expired records, or delete a synthetic subject using the same container and database.

```sh
docker compose exec gateway python -m app.consent withdraw demo_001 support_summary
docker compose exec gateway python -m app.consent cleanup
docker compose exec gateway python -m app.consent delete demo_001
```

Run `docker compose down` for normal shutdown. Compose keeps `/app/data/consent.sqlite3` in the `consent-data` named volume across container recreation. Native Python uses its own consent database unless you explicitly configure shared storage.

**Destructive reset.** `docker compose down --volumes` removes the project's consent volume and all records in it.

The image runs the rules detector. Hybrid remains an optional [native Python setup](#detection-mode). Compose passes through `DPDP_CATEGORY_POLICY` when set and uses a 30-day retention period unless `DPDP_CONSENT_RETENTION_DAYS` is set. The gateway validates both settings at startup.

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

### Local purpose and consent

Every chat request requires exactly one `X-DPDP-Subject-ID` header and one `X-DPDP-Purpose` header. The subject must match `demo_[0-9]{3}` using ASCII digits. The supported purposes are `support_summary` and `feedback_analysis`. Each exact subject and purpose pair requires its own explicit grant. Consent context stays in the headers and is excluded from both the chat JSON schema and the provider payload.

The gateway initializes `data/consent.sqlite3` under the project root at startup. To use another on-disk file, set `DPDP_CONSENT_DB_PATH` to the same path for the server and CLI. Relative overrides resolve from each process’s working directory. An empty setting or SQLite URI is rejected. Unusable storage stops startup.

From the project root, grant permission for the request below. The CLI can create the database before the server starts.

```sh
python -m app.consent grant demo_001 support_summary
```

To withdraw that permission, run the following command. Running `grant` again replaces the withdrawn decision.

```sh
python -m app.consent withdraw demo_001 support_summary
```

A missing, withdrawn or expired grant returns HTTP `403` with `consent_denied`. A request-time storage failure or invalid stored record returns HTTP `503` with `consent_unavailable`. Both stop forwarding.

### Retention and deletion

`DPDP_CONSENT_RETENTION_DAYS` defaults to 30 and accepts ASCII whole days from 1 through 3650. The gateway validates it at startup and uses that value until restart. Grants and withdrawals expire when `now >= updated_at + (retention_days * 86400)`, using integer UTC Unix seconds. The gateway enforces expiry on every lookup, including before cleanup. Each new grant or withdrawal writes a fresh timestamp.

Changing retention applies to existing rows on the next gateway startup or cleanup run. Increasing it can make an expired grant valid again if the row is still stored. Use the same retention setting for the gateway and cleanup.

Run cleanup manually to remove expired grants and withdrawals. To remove every consent record for a specific synthetic subject, regardless of age or purpose, use `delete`.

```sh
python -m app.consent cleanup
python -m app.consent delete demo_001
```

Both commands require an existing database and print the number of rows removed. Repeating either command returns zero if no more rows qualify. Subject deletion preserves other subjects. Withdrawal keeps a withdrawn decision for one purpose, expiry makes a stored record unusable under the active policy, and deletion removes the row. Committed withdrawals and deletions affect later authorization checks without a restart. Previously authorized requests may finish, and deletion cannot recall previously forwarded data. Logical database deletion does not guarantee forensic erasure from storage or backups.

SQLite stores only the synthetic subject ID, purpose, current decision and UTC Unix timestamp for each pair. Chat and reply bodies, transformed text, detected identifiers and spans, token mappings, provider credentials and raw errors stay out of the database.

The demo trusts the local caller to supply a synthetic identity. It provides no authentication or proof of real-world consent.

### Detection mode

`DPDP_DETECTION_MODE=rules` is the default and needs only the standard project environment. For experimental hybrid `PERSON` detection, install the gateway and pinned CPU model in the same separate Python environment, then start with `DPDP_DETECTION_MODE=hybrid`.

```sh
python3.12 -m venv evaluation/.venv
evaluation/.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt -r evaluation/requirements-ner.txt
DPDP_DETECTION_MODE=hybrid evaluation/.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Hybrid is intended for English-oriented local experiments. It scans every message and reply with the same detector, with no automatic language routing or address recognition. Development results show many false positives in Hinglish. The model initializes once per process at startup. An invalid mode or missing or unusable model stops startup. Request inference failures prevent forwarding, and reply inference failures withhold the reply. CPU inference runs synchronously on the gateway event loop, so other work on that loop can wait during a scan. See the [development comparison](evaluation/results/hybrid-comparison.md) for measured tradeoffs.

## Send a chat request

`POST /v1/chat/completions` accepts non-streaming requests with `Content-Type: application/json`, including parameters such as `charset=utf-8`. The JSON object accepts only `model` set to `"mock"` and a nonempty `messages` list. Each message accepts only `role` (`system`, `user`, or `assistant`) and a string `content`. Extra fields, including `stream: false` and `tools`, are rejected. Content arrays, images, and file uploads are unsupported.

```sh
curl -sS http://127.0.0.1:8000/v1/chat/completions \
  -H 'Content-Type: application/json; charset=utf-8' \
  -H 'X-DPDP-Subject-ID: demo_001' \
  -H 'X-DPDP-Purpose: support_summary' \
  --data '{"model":"mock","messages":[
    {"role":"system","content":"Refund checkpoint cedar-orbit. Customer PAN is ABCDE1234F."},
    {"role":"user","content":"I emailed phase3-owner@example.com twice."},
    {"role":"assistant","content":"Did phase3-owner@example.com reply?"},
    {"role":"user","content":"No. Ask phase3-backup@example.com or call 9876543210 about ORD-4721."}
  ]}'
```

The built-in mock always returns the same synthetic assistant text. The gateway returns HTTP `200` with this body.

```json
{"model":"mock","choices":[{"message":{"role":"assistant","content":"The customer is waiting for a refund."}}]}
```

## Inspect what the provider receives

The integration test captures this exact argument for the documented request in the default `tokenize` mode.

```json
{
  "model": "mock",
  "messages": [
    {"role": "system", "content": "Refund checkpoint cedar-orbit. Customer PAN is [PAN_1]."},
    {"role": "user", "content": "I emailed [EMAIL_1] twice."},
    {"role": "assistant", "content": "Did [EMAIL_1] reply?"},
    {"role": "user", "content": "No. Ask [EMAIL_2] or call [MOBILE_1] about ORD-4721."}
  ]
}
```

```sh
python -m pytest tests/test_round_trip.py -k transforms_all_roles_and_reuses_tokens_in_reply -v
```

In [the round-trip test](tests/test_round_trip.py), `provider.assert_called_once_with(...)` compares the entire captured payload and checks the call count. The test-local spy also injects an assistant reply with an echoed token, a repeated address, a new address, and extra metadata. The response assertion checks that the token stays intact, the repeated address reuses `[EMAIL_1]`, the new address becomes `[EMAIL_3]`, and the metadata is discarded. The live example uses the built-in fixed reply.

The tests use FastAPI `TestClient`, an isolated on-disk consent database, and pytest `caplog` to check that in-process logs exclude consent context, body text, identifiers, mappings and error details. Run the curl example against Uvicorn with `--no-access-log` to check live HTTP behavior and server output. The test-local spy verifies the provider payload.

## Replacement modes

Set `TRANSFORMATION_MODE` in [`app/main.py`](app/main.py) to `"tokenize"` (default) or `"mask"`, then start or restart the server. Tokenization assigns numbered labels such as `[EMAIL_1]` and reuses them for the same category and exact value within one request. Masking uses category labels such as `[EMAIL]`. Both modes use `[REDACTED]` for the full region when different categories overlap.

The gateway shares one in-memory transformer across the request and reply, then discards its state. Identifiers are never automatically restored. The gateway does not store conversation history or token mappings.

### Local category policy

Set `DPDP_CATEGORY_POLICY` when starting the gateway to override the global mode for individual categories.

```sh
DPDP_CATEGORY_POLICY='{"EMAIL":"mask","MOBILE":"tokenize","PAN":"block","AADHAAR":"block"}' \
  python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Use exact category names (`EMAIL`, `MOBILE`, `PAN`, `AADHAAR`, `UPI`, `BANK_ACCOUNT`, `PERSON`) and actions (`mask`, `tokenize`, `block`). `PERSON` policies require `DPDP_DETECTION_MODE=hybrid`. Categories without an override use `TRANSFORMATION_MODE`. Leave the setting unset or use `{}` to apply the global mode to every category. An empty string, invalid JSON, duplicate keys, or unsupported categories or actions stop startup.

A block in any message, including history, rejects the entire conversation before calling the provider. A block in the provider reply withholds the entire reply after the provider call. The gateway checks all detected candidates for blocks before merging overlaps. Other mixed-category overlaps still use `[REDACTED]` for the full region. Policy enforcement depends on detection, so missed identifiers can pass through.

## Errors

Errors use the fixed shape `{"error":{"code":"…","message":"…"}}` with a gateway-authored message.

| HTTP status | Error code | Trigger | Mock calls |
| --- | --- | --- | --- |
| `400` | `invalid_request` | Invalid JSON, unsupported fields, or invalid message content | 0 |
| `400` | `invalid_consent_context` | Missing, empty, duplicate, malformed, or unsupported consent headers | 0 |
| `403` | `consent_denied` | Consent is missing, withdrawn, or expired for the exact subject and purpose | 0 |
| `503` | `consent_unavailable` | Consent storage lookup fails or returns an invalid record | 0 |
| `403` | `request_blocked` | A detected category is blocked in the conversation | 0 |
| `403` | `reply_blocked` | A detected category is blocked in the provider reply | 1 |
| `415` | `unsupported_media_type` | Missing or unsupported `Content-Type` | 0 |
| `500` | `request_processing_failed` | Request scan or transformation fails | 0 |
| `502` | `provider_failure` | Mock raises or returns an unusable assistant message | 1 |
| `500` | `reply_processing_failed` | Reply scan or transformation fails and the reply is withheld | 1 |

## Detector limits

[`app.detection.detect(text)`](app/detection.py) returns candidate categories and zero-based character ranges against the original string. The start is inclusive and the end is exclusive.

- `EMAIL` covers common ASCII email addresses with dotted domains and a final suffix of at least two letters, such as `support+refund@example.co.in`.
- `MOBILE` covers ten ASCII digits starting with `6`–`9`, with optional `+91` and an optional single ASCII space or hyphen after the prefix or between the two five-digit groups.
- `PAN` covers five ASCII letters, four ASCII digits and one ASCII letter, in any letter case.
- `AADHAAR` looks for 12 ASCII digits starting with `2`–`9`, either contiguous or in three four-digit groups. Grouping accepts horizontal spaces and ASCII, Unicode, or non-breaking hyphens. A spelling such as `Aadhaar`, `Aadhar` or `Adhar` must be linked to the number by nearby field wording. Competing order, account and serial cues, and neighboring digit or mask groups, suppress the match. The rule does not check a checksum or verify identity.
- `UPI` looks for an ASCII alphanumeric alias with optional internal dots, underscores or hyphens, followed by `@` and a single alphanumeric handle starting with a letter. The rule looks for nearby payment evidence such as `UPI`, `VPA`, `pay`, `wallet` or `collect request`. Dotted domains and explicit tags, placeholders and sample labels are excluded by this rule. The rule does not check whether a handle is registered.
- `BANK_ACCOUNT` looks for 9–18 ASCII digits and keeps leading zeroes. A grouped value can contain up to nine groups of up to eight digits, separated by horizontal spaces or hyphens. The rule requires a nearby label such as `savings account` or `bank khata`. A generic `account` or `a/c` label needs corroborating banking wording in the same clause. Nearby order, customer account, and other competing labels or explicit corrections can rule out a candidate. This range and grouping are project heuristics.

The context rules look up to 64 characters on either side of a candidate and allow short English or Hinglish links to a cue. They generally stop at a sentence or field break. Unlabeled fields, cross-sentence corrections, and ambiguous groups of digits can remain unresolved. A mobile-shaped bank account can match both categories and is replaced over the entire overlap with `[REDACTED]`. Names, addresses and indirect clues may remain in the text. This release is limited to local text chat with the built-in mock. See the [development evaluation](evaluation/README.md) for the original and expanded measurements.

## Run the complete test suite

```sh
python -m pytest
```
