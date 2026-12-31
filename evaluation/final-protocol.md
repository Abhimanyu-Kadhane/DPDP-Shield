# Phase 7 evaluation protocol

This protocol freezes the final comparison against application commit `66af756`. Use development data for rehearsals and debugging. Access the held-out split only after separate authorization for Task 7.2B. Freeze the harness and settings before that run. After held-out access, keep detector and policy settings fixed and report discrepancies with the frozen setup.

## Corpus and execution

The [Task 4.1A corpus freeze](README.md#schema-and-split) established 320 synthetic messages in 64 split-exclusive families. The JSONL uses exact Python Unicode code-point offsets, with the end exclusive. Process its original record order without normalization, shuffling, or language routing.

| Split | Messages | Families | English | Hinglish | Zero-entity | Annotated spans |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Development | 240 | 48 | 120 | 120 | 66 | 224 |
| Held-out | 80 | 16 | 40 | 40 | 20 | 86 |

Use the checked-in JSONL for the chosen split. The runner checks its bytes against the SHA-256 pinned at the corpus freeze before parsing. The development pin is `49e2afab7a61807b99e7d155048ef503479ca18a166ad4ab638a2aa092b50583`. The held-out pin is `3e1168f4fdbc14ad960636623e85cabd1ba46ed14697e17cb10e4304c3990ce9`.

- Use one native Python 3.12 environment and sequential fresh worker processes. Compare expanded rules with expanded rules plus PERSON on CPU. Hybrid uses spaCy `3.8.18` and `en_core_web_sm` `3.8.0`, initialized once. Rules runs without loading spaCy.
- Use `tokenize`, an empty category policy (`{}`), and the fixed in-process mock. Send one `user` message per record through `POST /v1/chat/completions` using FastAPI TestClient.
- Create isolated temporary SQLite consent storage per worker. Explicitly grant `demo_001` for `support_summary` and use 30-day retention. The harness verifies the effective gateway mode, policy, storage path, retention, model, and transformation mode.
- Record the actual harness revision, source fingerprint, Python and package versions, OS and architecture in the eventual report. Record the dataset identity and verified digest alongside the results.

## Run the comparison

Use the [existing optional evaluation environment](README.md#task-43b--hybrid-development-comparison) with gateway and NER dependencies installed. Write development rehearsals to a new file outside the repository.

```sh
scratch=$(mktemp -d)
evaluation/.venv/bin/python -m evaluation.final_comparison --output "$scratch/development-rehearsal.md"
```

The default split is development. For the separately authorized Task 7.2B only, select `--split heldout --confirm-heldout --output <new-report.md>`. The parent checks that selection before reading the chosen JSONL and supplies identical records to both workers. The worker command reads stdin. Output files are created exclusively, so archived reports are preserved.

## Scoring and publication

- Match `(category, start, end)` per message as a multiset. Report support, predictions, TP, FP, FN, and micro precision, recall and F1 for each category, the six deterministic categories, and all eight. Include English, Hinglish, and overall counts. PERSON and unsupported ADDRESS remain in the all-eight view. Use `N/A` for undefined ratios and zero where defined.
- For all zero-entity messages, ordinary clean messages, and challenge negatives, report the number flagged, false-positive spans, and the flagged percentage.
- Independently capture the actual mock argument. Verify the outbound text against a position-preserving replay of the production transformer. Classify each forwarded annotated occurrence as fully protected, partially exposed, or fully exposed based on surviving source characters. Entity leakage is partial plus full exposures divided by forwarded annotated occurrences. Message leakage is forwarded sensitive messages with any exposure divided by all forwarded sensitive messages. A verified outbound call still counts if the reply fails later. A request with zero calls contributes neither leakage denominator. Exact-span misses and actual exposure are distinct measurements.
- Reconcile attempts, forwarded messages, provider calls, HTTP 200s, pre-forward blocks, consent denials, withheld replies, and other failures. Expect one provider call and HTTP 200 for every record. Unexpected outcomes or unverifiable coverage produce diagnostics and a nonzero exit without writing a comparison report. Verified exposure from successful outbound captures may appear in diagnostics as a labelled subset.
- Use the first observed instance of each available failure class in source order per mode. Combine overlapping observations and include record IDs, annotated and predicted offsets, and a short verified mock excerpt. The corpus is synthetic, and source-character coverage cannot measure inferred identity or real-traffic risk.

## Task 7.2C latency protocol

Measure the existing direct in-process mock, the rules gateway through TestClient, and the hybrid gateway through TestClient on the same frozen 240-message development workload in identical order. Use the same native environment and gateway configuration above. Run 20 warm-up calls per configuration, followed by five complete measured passes for 1,200 measured calls per configuration. Run sequentially at concurrency one. Use `perf_counter_ns()` and report the median and nearest-rank p95 (rank `ceil(0.95 × n)`). Measure startup and model loading separately. Keep provider spies and scoring replay outside the timed path.

The direct mock timing covers a function call. The TestClient timing covers in-process HTTP and the gateway pipeline, including validation, SQLite consent, request and reply processing, and the mock. The difference combines those costs and provides neither production network latency nor pure detector overhead.
