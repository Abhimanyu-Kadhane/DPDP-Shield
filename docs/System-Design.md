# DPDP Shield system design

DPDP Shield runs as one local application. The first release has one HTTP endpoint and an in-process mock provider. The mock receives the exact request a provider would receive, so a developer can inspect the gateway’s behavior without a network call, model, API key or database.

The central design decision is to **finish processing the entire conversation before calling the provider**. An unsupported attachment or a scan failure in the last message must prevent every message from being sent.

## One request through the gateway

```mermaid
flowchart TD
    A[Local client] -->|Chat request| B[Validate all fields]
    B --> C[Scan every message]
    C --> D[Resolve spans and transform text]
    D -->|New request| E[Built-in mock]
    E -->|Untrusted reply| F[Scan and transform reply]
    F -->|New response| A
```

The diagram shows the successful path. Each box is a responsibility within the same process. The HTTP handler coordinates the steps and owns the request’s temporary state. The detector works on one string at a time and knows nothing about HTTP or the provider.

### 1. Validate the incoming conversation

The proposed first-release contract for `POST /v1/chat/completions` accepts JSON with two top-level fields.

| Field | Accepted value |
| --- | --- |
| `model` | The configured model name |
| `messages` | A nonempty ordered list of objects containing only `role` and `content` |
| `role` within each message | `system`, `user` or `assistant` |
| `content` within each message | A plain text string |

Reject unknown fields at both levels. Reject content arrays, images, tools and streaming options, including an explicit `stream: false` under this minimal contract. Never convert an object into text to make it pass validation. Local settings select the provider and replacement mode.

### 2. Detect spans and rebuild text

For each message, run deterministic email, Indian mobile and PAN rules against the original string. Each candidate records a category, start and exclusive end in Unicode code points. Offsets restart at zero for each message. Matched values stay in the original string until needed for token lookup.

**Proposed overlap rule.** Sort candidates by start, then longest first for equal starts, then by category name. Merge intersecting ranges, extending the end to cover the full union. Keep adjacent ranges separate. For a group with conflicting categories, use a generic `[REDACTED]` mask in either mode. A shorter winning match alone could leave the tail of another detected value visible. Keep all candidate categories available for future blocking decisions.

Walk the resolved ranges from left to right. Copy untouched slices and insert replacements between them. This preserves punctuation and avoids recalculating offsets after each edit. A message without matches passes through unchanged.

### 3. Preserve repeated references

Masking replaces every email with `[EMAIL]`. Tokenization keeps a counter per category and a lookup keyed by category and exact original value. Assign numbers in conversation order. Do not normalize case or phone formatting for lookup.

| Role | Synthetic client input | Text received by the mock |
| --- | --- | --- |
| system | Summarize the refund issue. | Summarize the refund issue. |
| user | I emailed a@example.com twice. | I emailed [EMAIL_1] twice. |
| assistant | Did a@example.com reply? | Did [EMAIL_1] reply? |
| user | No. Ask b@example.com about ORD-4721. | No. Ask [EMAIL_2] about ORD-4721. |

Concurrent requests have separate lookups. The same token in two conversations carries no shared identity. Tokens are display labels, so a user can also type one literally. The gateway never treats a label as permission to recover a value.

### 4. Send only the rebuilt request

Construct a new object from the configured model and ordered role/transformed-content pairs. The provider receives this object alone. It has no access through its call arguments to the original HTTP body, token lookup or detector results.

The mock can return a fixed synthetic assistant reply or a fixture selected by a test. A test can capture the argument at the call site. Avoid a shared “last request” variable because simultaneous callers could see one another’s data.

### 5. Check the reply before returning it

Accept one plain text assistant reply from the mock. Scan it with the same rules and replacement mode. Reuse the request’s lookup until the reply is complete. In the example above, a newly introduced `c@example.com` becomes `[EMAIL_3]`. An echoed `[EMAIL_1]` stays a label.

Build the client response from the configured model and sanitized assistant message in `choices[0].message`. Discard any additional provider metadata. Release the temporary state on success or failure. No response bytes are sent before the reply check completes.

## Failure behavior

The status codes below are proposed for the local API. Errors expose a fixed code and short gateway-authored message. Framework validation details, provider bodies and exception text stay out of the response and logs.

| Failure | Provider called? | Client result |
| --- | --- | --- |
| Unsupported HTTP media type | No | 415 · unsupported media type |
| Malformed JSON or unsupported request shape | No | 400 · invalid request |
| Request scan or transformation fails | No | 500 · request processing failed |
| Provider fails or returns an unusable reply | Yes | 502 · provider failure |
| Reply scan or transformation fails | Yes | 500 · reply processing failed |

A failed reply scan can prevent disclosure to the client. It cannot undo the provider call. A successful scan can also miss an identifier, so a success status alone says little about detection quality.

## What survives a request

Only operational metadata may enter logs. Keep status, elapsed time and counts of resolved replacements by category and direction. Count repeated occurrences separately. Exclude bodies, headers, matched strings, token lookups and raw errors from application and framework logs.

The first release stores no conversation history. To verify the boundary, compare synthetic input with the captured mock argument, inspect the returned reply and check captured logs for the same synthetic values. Include a failure in the final message and confirm the mock saw zero calls.

## How later features fit

| Addition | Where it belongs |
| --- | --- |
| Aadhaar, UPI, contextual bank account rules and optional local entity recognition | Produce candidates in the same coordinate system. Reserve held-out examples before tuning. Compare exact spans and categories as well as actual leakage in mock input. |
| Category policies | Validate local configuration at startup. Check every candidate for a blocking action before resolving overlaps. Any block stops the entire request. |
| Consent and purpose | Check local subject and purpose information before forwarding. Deny when required consent is missing or withdrawn. Keep this context outside the provider payload. |
| Retention and deletion | Introduce SQLite for local consent records. Apply expiry and subject-scoped deletion without storing chat text. Repeating a deletion must preserve other subjects’ records. |
| Local playground | Serve HTML, CSS and JavaScript from the gateway. Show the current synthetic request’s mock input, categories and timing through a mock-only preview using the same processing path. Keep no history. |
| Packaging and measurement | Run the application and mock in one Compose container with a local SQLite volume once storage exists. Compare median and p95 latency with direct calls to the same mock. |

External forwarding remains optional. A future provider adapter receives the same rebuilt request and uses an operator-configured destination. Keep the mock as the default and describe live integrations as unverified until tested.

The gateway sees raw input in memory. It cannot control upstream application logs, identify every indirect clue or guarantee anonymity or DPDP compliance.
