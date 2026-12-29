# DPDP Shield development evaluation

- Original production baseline commit `de4986e`
- Repository HEAD for this run `7231ad8d664f267af9e5b5045e4b56b78429438a`
- `app/detection.py` SHA-256 `5620acbd31f5a75a9ded7bbf3db09209a0dce5f2bb068b6defed9ab25cd685a1`
- Development JSONL SHA-256 `49e2afab7a61807b99e7d155048ef503479ca18a166ad4ab638a2aa092b50583`
- Python `3.12.4`
- Transformation mode `tokenize`
- Reproduce with `python -m evaluation.evaluate` from the repository root using the project environment.

## Dataset

| Language | Messages | single | multi | clean | challenge | Sensitive | Zero entities | Gold entities | Original three | Future five |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| All | 240 | 108 | 48 | 48 | 36 | 174 | 66 | 224 | 96 | 128 |
| en | 120 | 54 | 24 | 24 | 18 | 86 | 34 | 111 | 48 | 63 |
| hinglish | 120 | 54 | 24 | 24 | 18 | 88 | 32 | 113 | 48 | 65 |

## Exact-span detection

Predictions and labels are matched as per-message multisets of `(category, start, end)`. Combined rows micro-average counts. The original-three view retains every message and filters both sides to EMAIL, MOBILE and PAN. Undefined ratios are `N/A`.

### All

| View | Support | Predictions | TP | FP | FN | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| EMAIL | 34 | 35 | 34 | 1 | 0 | 97.14% | 100.00% | 98.55% |
| MOBILE | 32 | 31 | 29 | 2 | 3 | 93.55% | 90.62% | 92.06% |
| PAN | 30 | 32 | 30 | 2 | 0 | 93.75% | 100.00% | 96.77% |
| AADHAAR | 24 | 0 | 0 | 0 | 24 | N/A | 0.00% | 0.00% |
| UPI | 17 | 0 | 0 | 0 | 17 | N/A | 0.00% | 0.00% |
| BANK_ACCOUNT | 25 | 0 | 0 | 0 | 25 | N/A | 0.00% | 0.00% |
| PERSON | 32 | 0 | 0 | 0 | 32 | N/A | 0.00% | 0.00% |
| ADDRESS | 30 | 0 | 0 | 0 | 30 | N/A | 0.00% | 0.00% |
| Original three | 96 | 98 | 93 | 5 | 3 | 94.90% | 96.88% | 95.88% |
| All eight | 224 | 98 | 93 | 5 | 131 | 94.90% | 41.52% | 57.76% |

### en

| View | Support | Predictions | TP | FP | FN | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| EMAIL | 17 | 18 | 17 | 1 | 0 | 94.44% | 100.00% | 97.14% |
| MOBILE | 16 | 14 | 13 | 1 | 3 | 92.86% | 81.25% | 86.67% |
| PAN | 15 | 16 | 15 | 1 | 0 | 93.75% | 100.00% | 96.77% |
| AADHAAR | 12 | 0 | 0 | 0 | 12 | N/A | 0.00% | 0.00% |
| UPI | 8 | 0 | 0 | 0 | 8 | N/A | 0.00% | 0.00% |
| BANK_ACCOUNT | 12 | 0 | 0 | 0 | 12 | N/A | 0.00% | 0.00% |
| PERSON | 16 | 0 | 0 | 0 | 16 | N/A | 0.00% | 0.00% |
| ADDRESS | 15 | 0 | 0 | 0 | 15 | N/A | 0.00% | 0.00% |
| Original three | 48 | 48 | 45 | 3 | 3 | 93.75% | 93.75% | 93.75% |
| All eight | 111 | 48 | 45 | 3 | 66 | 93.75% | 40.54% | 56.60% |

### hinglish

| View | Support | Predictions | TP | FP | FN | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| EMAIL | 17 | 17 | 17 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| MOBILE | 16 | 17 | 16 | 1 | 0 | 94.12% | 100.00% | 96.97% |
| PAN | 15 | 16 | 15 | 1 | 0 | 93.75% | 100.00% | 96.77% |
| AADHAAR | 12 | 0 | 0 | 0 | 12 | N/A | 0.00% | 0.00% |
| UPI | 9 | 0 | 0 | 0 | 9 | N/A | 0.00% | 0.00% |
| BANK_ACCOUNT | 13 | 0 | 0 | 0 | 13 | N/A | 0.00% | 0.00% |
| PERSON | 16 | 0 | 0 | 0 | 16 | N/A | 0.00% | 0.00% |
| ADDRESS | 15 | 0 | 0 | 0 | 15 | N/A | 0.00% | 0.00% |
| Original three | 48 | 50 | 48 | 2 | 0 | 96.00% | 100.00% | 97.96% |
| All eight | 113 | 50 | 48 | 2 | 65 | 96.00% | 42.48% | 58.90% |

## Clean-message false positives

| Group | Messages | Flagged | False-positive rate | False-positive spans |
| --- | --- | --- | --- | --- |
| All zero-entity | 66 | 5 | 7.58% | 5 |
| Ordinary clean | 48 | 0 | 0.00% | 0 |
| Challenge negatives | 18 | 5 | 27.78% | 5 |

## Gateway execution

| Measure | Count |
| --- | --- |
| Requests attempted | 240 |
| Requests reaching provider | 240 |
| Total provider calls | 240 |
| Requests reaching provider exactly once | 240 |
| Successful gateway responses (HTTP 200) | 240 |
| Requests with zero provider calls | 0 |
| Requests with unexpected call counts (including zero) | 0 |
| HTTP or request execution failures | 0 |
| Forwarded requests with unverified provider arguments or coverage | 0 |

## Forwarded leakage

| View | Gold forwarded | Fully protected | Partially exposed | Fully exposed | Entity leakage rate |
| --- | --- | --- | --- | --- | --- |
| EMAIL | 34 | 34 | 0 | 0 | 0.00% |
| MOBILE | 32 | 29 | 0 | 3 | 9.38% |
| PAN | 30 | 30 | 0 | 0 | 0.00% |
| AADHAAR | 24 | 0 | 0 | 24 | 100.00% |
| UPI | 17 | 0 | 0 | 17 | 100.00% |
| BANK_ACCOUNT | 25 | 0 | 0 | 25 | 100.00% |
| PERSON | 32 | 0 | 0 | 32 | 100.00% |
| ADDRESS | 30 | 0 | 0 | 30 | 100.00% |
| Original three | 96 | 93 | 0 | 3 | 3.12% |
| All | 224 | 93 | 0 | 131 | 58.48% |
| en | 111 | 45 | 0 | 66 | 59.46% |
| hinglish | 113 | 48 | 0 | 65 | 57.52% |

| Language | Forwarded sensitive messages | Leaking messages | Message leakage rate |
| --- | --- | --- | --- |
| All | 174 | 107 | 61.49% |
| en | 86 | 54 | 62.79% |
| hinglish | 88 | 53 | 60.23% |

## Representative failures

| Development ID | Expected | Predicted at occurrence | Observation |
| --- | --- | --- | --- |
| dev_021 | `MOBILE [11:26]` | None | A supported category was missed and the occurrence remained fully exposed. |
| dev_045 | `AADHAAR [55:69]` | None | A future-category occurrence remained fully exposed. |
| dev_215 | None | `EMAIL [0:25]` | Zero-entity message flagged by a structural rule. |

## Method and limitations

Each request sends one user message to the existing FastAPI route and starts a fresh token mapping. The in-process mock returns the same synthetic assistant reply. The harness verifies the provider argument’s model, fields, message count and role. A fresh production transformer replays the request and records the original intervals it replaces. Unchanged source gaps plus the actual replacements must reconstruct the exact captured provider text. This assumes deterministic, position-preserving transformation for one input message.

A forwarded occurrence is fully protected when all its source characters were removed, partially exposed when some survived, and fully exposed when all survived. Each occurrence is measured independently. Coverage uses merged replacement regions and is independent of the replacement category. If a reply fails after the mock call, the outbound exposure still counts when the provider argument can be verified. Requests that never reach the provider are outside leakage denominators. Message-level leakage is the share of forwarded sensitive messages with at least one exposed or partially exposed occurrence. Source-character coverage does not measure residual identity inference from context or tokens. The synthetic development corpus provides no estimate of real traffic or held-out performance.
