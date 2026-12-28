# DPDP Shield

DPDP Shield is an open-source, self-hosted HTTP gateway for applications that send text to a language model. Its first use case is customer support. A model can summarize a refund complaint without seeing the customer's email address, mobile number or PAN.

## What the provider should see

A synthetic support message arrives at the gateway.

> Refund abhi tak nahi aaya. I emailed a@example.com twice. Please ask a@example.com to check with b@example.com.

With tokenization enabled, the provider receives this text.

> Refund abhi tak nahi aaya. I emailed [EMAIL_1] twice. Please ask [EMAIL_1] to check with [EMAIL_2].

The provider can distinguish the two contacts. The gateway discards the mapping when the request ends. The client receives a sanitized reply with no automatic restoration of identifiers.

## First release

Build one local application with a mock provider. The mock lets tests inspect exactly what would cross the provider boundary. No model download, API key or database is required.

1. Accept non-streaming chat requests at `POST /v1/chat/completions`. Support a configured model and a list of system, user or assistant messages with plain text content. Reject unsupported fields and content types so unchecked data cannot pass through.
2. Scan every message, including conversation history, for email addresses, Indian mobile numbers and PANs. Use deterministic rules. Record each match's category and character range in memory.
3. Resolve overlapping matches consistently. Apply either masking (`[EMAIL]`) or numbered tokens (`[EMAIL_1]`) using a local setting. In token mode, reuse a token for identical values of the same category across messages in one request.
4. Forward only the supported fields with transformed text. Scan the mock provider's reply before returning it. Never pass through raw provider errors.
5. Keep message bodies, matched values and token mappings out of logs and persistent storage. Log only operational metadata such as status, elapsed time and counts by category.

## How to verify the first release

Use synthetic fixtures and inspect the mock provider's input directly.

| Test | Expected result |
|---|---|
| Each supported identifier appears in a different message | All three are replaced before forwarding |
| Two distinct emails appear and one repeats | Two tokens appear and the repeated email keeps its token |
| A clean message contains an order reference such as ORD-4721 | The text is unchanged |
| The mock reply introduces a new email | The client receives a sanitized reply |
| A request includes an image or an unsupported field | The gateway rejects it without calling the provider |
| Request detection fails | No provider call occurs |
| Response detection fails | No provider text reaches the client |
| Validation or provider errors contain a synthetic identifier | Neither client errors nor captured logs contain that value |

These checks establish expected behavior on known examples. A successful scan can still miss personal data.

## After the first release

- **Detection.** Add Aadhaar and UPI rules, then use context for bank account numbers. Evaluate a small pretrained entity recognizer for names and address fragments in English and Romanized Hinglish.
- **Policies.** Allow a local policy to select masking, tokenization or blocking by category. Reject invalid policies before serving traffic.
- **Consent and purpose.** In the local demo, associate a synthetic subject ID with a purpose, decision and timestamp. For purposes requiring consent, deny forwarding when consent is missing or withdrawn. Keep these records out of provider requests.
- **Retention and deletion.** Define expiry for stored records. Verify that deleting one subject removes their linked local records, preserves other subjects' records and is safe to repeat. Deletion cannot recall data already sent elsewhere.
- **Evaluation.** Label at least 300 synthetic English and Hinglish messages, including clean and ambiguous examples. Reserve a test set before tuning. Compare rules alone with hybrid detection using exact entity spans and categories. Report precision, recall, F1, false positives on clean messages, missed entities and actual leakage in forwarded text. Measure median and p95 latency against direct calls to the same mock provider. Publish measured results and representative failures.

## Running the finished tool

- Start the gateway and built-in mock with one Docker Compose command. Use one container and a local volume for SQLite. A fresh checkout must work at ₹0 without an API key or a paid service.
- Serve a small HTML, CSS and JavaScript playground from the gateway. Let developers try synthetic examples, compare input with the exact text sent to the mock, and see entity types and processing time. Keep the preview local and avoid saving a history.
- Document the supported subset of OpenAI Chat Completions with a runnable request. Show accepted fields, rejected features and a sample reply. Verify the example against the running gateway before claiming compatibility.

External forwarding is optional. If enabled, the operator configures a trusted provider URL and supplies any required credentials outside the repository. Keep the mock as the default. Label live integrations as unverified until tested. Public hosting is optional and outside the release criteria.

## Boundaries

Run locally on an M1 Mac with free tools and synthetic data. Keep one application and introduce storage only when records need to persist. Streaming, file uploads, an administrative dashboard, custom model training and persistent reversible mappings are outside the planned release.

The gateway sees raw input in memory. It cannot protect data logged by the calling application or reliably remove clues that identify someone indirectly. The project explores privacy controls relevant to India's DPDP framework and makes no claim of anonymity, certification or legal compliance.
