# DPDP Shield

DPDP Shield is a self-hosted privacy gateway for text chat. Its only provider is a built-in local mock. The gateway checks consent for the requested purpose, transforms detected personal identifiers in the conversation, and scans the assistant reply before returning it. The playground shows the actual payload sent to the mock. The default rules configuration needs no API key or model download.

| Synthetic input | Actual mock input |
| --- | --- |
| My refund for ORD-7314 is overdue. Email refund.queue@example.com or call 98765-42109. My PAN is KLMNP5827Q. | My refund for ORD-7314 is overdue. Email `[EMAIL_1]` or call `[MOBILE_1]`. My PAN is `[PAN_1]`. |

[Quickstart](#quickstart) · [Chat API](#chat-api) · [Held-out results](#held-out-results) · [Latency](#latency)

![DPDP Shield playground after a successful refund preview, showing the request JSON, actual mock payload, HTTP 200, detected candidates, and protected reply](docs/images/playground.png)

## Quickstart

With Docker running and Compose available, run this from the repository root.

```sh
docker compose up --build
```

Open the [playground](http://127.0.0.1:8000/playground). With a fresh volume, a preview returns HTTP `403` and `consent_denied` before calling the mock. Grant consent for the default synthetic subject and purpose in a second terminal.

```sh
docker compose exec gateway python -m app.consent grant demo_001 support_summary
```

Keep `demo_001` and `support_summary` selected, then choose **Run preview**. Use synthetic data only.

Run `docker compose down` to stop the service. The `consent-data` named volume keeps the SQLite records across container recreation.

**Destructive volume removal.** `docker compose down --volumes` deletes the project's consent volume and its records.

## Chat API

`POST /v1/chat/completions` accepts `application/json` with exactly two fields. Set `model` to `"mock"` and supply a nonempty, ordered `messages` array. Each message accepts only `role` (`system`, `user`, or `assistant`) and a plain string `content`. Supply both consent headers exactly once.

The gateway rejects unknown fields, streaming options (including `stream: false`), tools and function calling, images and file uploads, non-text content, and other model names. External LLM forwarding is unsupported.

With the default grant from the quickstart, send a normal chat request.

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

The mock returns a fixed synthetic reply. The gateway protects it and returns HTTP `200` with this body.

```json
{"model":"mock","choices":[{"message":{"role":"assistant","content":"The customer is waiting for a refund."}}]}
```

The [round-trip test](tests/test_round_trip.py) independently captures this actual mock argument in the default rules configuration.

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

### Playground and preview API

`GET /playground` serves the local JSON editor. It submits to `POST /playground/preview`, which uses the same request schema, consent headers, and gateway pipeline as the chat endpoint. The preview preserves the HTTP status and returns the protected body or fixed gateway error in `response`. It also returns `provider_called`, `provider_payload`, `request_categories`, `reply_categories`, and `elapsed_ms`. Category counts measure candidate occurrences before replacement, so repeated values and overlaps can affect them.

When the request stops before forwarding, `provider_called` is false and `provider_payload` is null. A post-call failure retains the captured mock argument and withholds the raw reply. Preview responses use `Cache-Control: no-store`.

## How it works

```mermaid
flowchart TD
    Client[Client or playground] --> Validate[Strict request validation]
    Validate --> Consent[(SQLite consent lookup)]
    Consent -->|Granted| Detect[Detection and category policy]
    Detect --> Transform[Transform request]
    Transform --> Mock[Built-in mock]
    Mock --> Reply[Validate, scan and transform reply]
    Reply --> Response[Client response]
    Validate -->|Invalid| Denied[Reject before forwarding]
    Consent -->|Denied| Denied
    Detect -->|Blocked| Denied
    Reply -->|Blocked or failed| Withheld[Withhold after mock call]
```

Each request has its own in-memory token map. The same exact value in the same category reuses its numbered token across conversation history and the reply. The map is discarded afterward without restoring identifiers. Preview captures the argument at the mock call boundary so the displayed payload establishes what was forwarded, even if the reply is withheld later. SQLite stores consent decisions, with conversation data and token maps kept out of persistent storage.

## Configuration

| Setting | Native Python | Docker Compose |
| --- | --- | --- |
| `DPDP_DETECTION_MODE` | `rules` by default. `hybrid` adds experimental CPU-only PERSON recognition. | Fixed to `rules`. The image omits spaCy and the model. |
| `DPDP_CATEGORY_POLICY` | Unset or `{}` uses the global replacement mode. A JSON object with unique category keys can override it. | Passes through the setting when supplied. |
| `DPDP_CONSENT_DB_PATH` | Defaults to `data/consent.sqlite3` under the project root. Use an on-disk path. Relative paths resolve from the process working directory. SQLite URIs and `:memory:` are rejected. | Set to `/app/data/consent.sqlite3` in the named volume. |
| `DPDP_CONSENT_RETENTION_DAYS` | Defaults to `30`. Accepts ASCII whole numbers from `1` through `3650`. | Same default and range. Explicitly invalid values, including an empty value, are passed through for startup validation. |

The global fallback is the source setting `TRANSFORMATION_MODE` in [app/main.py](app/main.py), which defaults to `"tokenize"` and also supports `"mask"`. A category policy can use `tokenize` for numbered tokens, `mask` for a category label such as `[EMAIL]`, or `block` to reject a request or withhold a reply. Keys are `EMAIL`, `MOBILE`, `PAN`, `AADHAAR`, `UPI`, `BANK_ACCOUNT`, and `PERSON` in hybrid mode only. Blocking checks every candidate before overlap resolution. Otherwise, overlapping candidates of different categories are replaced across their full union with `[REDACTED]`.

For example, this policy masks email and blocks PAN, so the default refund example is rejected before forwarding.

```sh
DPDP_CATEGORY_POLICY='{"EMAIL":"mask","PAN":"block"}' docker compose up --build
```

## Consent and retention

`X-DPDP-Subject-ID` must match `demo_[0-9]{3}` using ASCII digits. `X-DPDP-Purpose` is either `support_summary` or `feedback_analysis`. Each exact pair needs its own explicit grant. Consent travels in headers and stays out of the request JSON and mock payload.

```sh
docker compose exec gateway python -m app.consent withdraw demo_001 support_summary
docker compose exec gateway python -m app.consent cleanup
docker compose exec gateway python -m app.consent delete demo_001
```

Withdrawal denies forwarding on subsequent checks for that pair. Run the grant command again to regrant and write a fresh timestamp. Lookup enforces expiry from the last decision timestamp even before manual `cleanup`, which removes expired grants and withdrawals. Increasing the retention window can reactivate expired grants that are still stored. Use the same retention setting for the gateway and cleanup.

`delete` removes records for the selected subject across purposes and is safe to repeat. Both cleanup and deletion print the number of rows removed. Deleting local records cannot retract previously forwarded information or erase copies in backups.

Compose and native Python use separate databases unless you explicitly configure shared storage. For native use, run the same subcommands with `python -m app.consent` and point the CLI and server at the same database.

## Held-out results

The final synthetic split contains **80 messages**, 40 English and 40 Hinglish, from 16 reserved template families. It includes 86 annotated entity occurrences and 20 zero-entity messages.

| Measure | Rules | Hybrid |
| --- | ---: | ---: |
| Exact-span F1, six deterministic categories | 91.67% | 91.67% |
| Exact-span F1, all eight annotated categories | 76.39% | 58.82% |
| Forwarded entity leakage | 31/86 (36.05%) | 23/86 (26.74%) |
| Forwarded sensitive messages with leakage | 25/60 (41.67%) | 20/60 (33.33%) |
| False-positive spans, all eight categories | 3 | 58 |
| Zero-entity messages flagged | 0/20 | 9/20 |

The six deterministic categories are email, Indian mobile, PAN, Aadhaar, UPI, and bank account. The all-eight score also includes PERSON and ADDRESS. Hybrid adds experimental PERSON recognition, while ADDRESS recognition is unsupported in both modes. Leakage is measured against the actual mock input and counts partial exposure. On this split, hybrid reduced exposure and produced more false positives, especially in Hinglish. Rules remain the default. These measurements describe the synthetic split.

[Full held-out report](evaluation/results/final-heldout-comparison.md) · [Frozen protocol](evaluation/final-protocol.md) · [Evaluation documentation](evaluation/README.md)

## Latency

| Configuration | Median | p95 |
| --- | ---: | ---: |
| Direct mock | 83 ns | 84 ns |
| Rules gateway | 0.781 ms | 0.892 ms |
| Hybrid gateway | 2.806 ms | 3.122 ms |

Measured on an Apple M1 with 8 GiB RAM in native Python 3.12. Each configuration ran five passes over 240 synthetic development messages for 1,200 measured calls, sequentially at concurrency one. The direct baseline measures a fixed Python function call. Gateway timings include FastAPI TestClient and gateway processing, including SQLite consent and scanning. The results do not measure production network latency, concurrent throughput, or isolated detector overhead. [Full latency report](evaluation/results/latency.md)

## Limitations

- The gateway sees original input in memory. Detection can miss identifiers or replace ordinary text, and the playground can display any identifiers that pass through. Use synthetic data.
- The [rules](app/detection.py) cover common ASCII email, Indian mobile and PAN formats. Aadhaar, UPI, and bank accounts depend on nearby identity, payment, or banking cues. Context rules look up to 64 characters on either side, so unlabeled fields, competing labels, or atypical formats can be missed. Pattern matches do not validate checksums or identities.
- ADDRESS recognition is unsupported. Hybrid PERSON recognition is experimental and uses an English model on both languages without routing. Source-character coverage cannot establish anonymity.
- The gateway trusts callers to supply synthetic identities. These headers do not authenticate callers or establish legal consent. Consent expiry is enforced at lookup, and expired records remain stored until manual cleanup or deletion.
- The provider is an in-process mock. No live provider integration has been verified. The project makes no legal compliance or certification claim.

## Native development

From the repository root, use Python 3.12.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m app.consent grant demo_001 support_summary
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

### Native hybrid

For the optional hybrid mode, install the pinned CPU model in a separate environment and start the gateway with `hybrid`.

```sh
python3.12 -m venv evaluation/.venv
evaluation/.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt -r evaluation/requirements-ner.txt
DPDP_DETECTION_MODE=hybrid evaluation/.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

### Tests

Run the application suite from the root with the native environment active.

```sh
python -m pytest -q tests
```

[Evaluation documentation](evaluation/README.md) covers the separate evaluation environment, tests, reproduction commands, and held-out restrictions. Benchmark reproduction requires a fresh Markdown output path to preserve the committed report.
