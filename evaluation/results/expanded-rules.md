# DPDP Shield development evaluation

- Original production baseline commit `de4986e`
- Repository HEAD for this run `09c4523cb122c084d6dbeba0e641c9abfac4f85b`
- `app/detection.py` SHA-256 `917d2babd43f5f70f9e10930d102b1d514a8985a707499c8a1c376c3907a6b71`
- Development JSONL SHA-256 `49e2afab7a61807b99e7d155048ef503479ca18a166ad4ab638a2aa092b50583`
- Python `3.12.4`
- Transformation mode `tokenize`
- Reproduce with `python -m evaluation.evaluate` from the repository root using the project environment.

## Dataset

| Language | Messages | single | multi | clean | challenge | Sensitive | Zero entities | Gold entities | Original three | Six deterministic |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| All | 240 | 108 | 48 | 48 | 36 | 174 | 66 | 224 | 96 | 162 |
| en | 120 | 54 | 24 | 24 | 18 | 86 | 34 | 111 | 48 | 80 |
| hinglish | 120 | 54 | 24 | 24 | 18 | 88 | 32 | 113 | 48 | 82 |

## Exact-span detection

Predictions and labels are matched as per-message multisets of `(category, start, end)`. Combined rows micro-average counts. The original-three and six-deterministic views retain every message and filter both sides to their category sets. The original set is EMAIL, MOBILE and PAN. The expanded set adds AADHAAR, UPI and BANK_ACCOUNT. Undefined ratios are `N/A`.

### All

| View | Support | Predictions | TP | FP | FN | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| EMAIL | 34 | 35 | 34 | 1 | 0 | 97.14% | 100.00% | 98.55% |
| MOBILE | 32 | 31 | 29 | 2 | 3 | 93.55% | 90.62% | 92.06% |
| PAN | 30 | 32 | 30 | 2 | 0 | 93.75% | 100.00% | 96.77% |
| AADHAAR | 24 | 15 | 15 | 0 | 9 | 100.00% | 62.50% | 76.92% |
| UPI | 17 | 16 | 16 | 0 | 1 | 100.00% | 94.12% | 96.97% |
| BANK_ACCOUNT | 25 | 25 | 25 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| PERSON | 32 | 0 | 0 | 0 | 32 | N/A | 0.00% | 0.00% |
| ADDRESS | 30 | 0 | 0 | 0 | 30 | N/A | 0.00% | 0.00% |
| Original three | 96 | 98 | 93 | 5 | 3 | 94.90% | 96.88% | 95.88% |
| Six deterministic | 162 | 154 | 149 | 5 | 13 | 96.75% | 91.98% | 94.30% |
| All eight | 224 | 154 | 149 | 5 | 75 | 96.75% | 66.52% | 78.84% |

### en

| View | Support | Predictions | TP | FP | FN | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| EMAIL | 17 | 18 | 17 | 1 | 0 | 94.44% | 100.00% | 97.14% |
| MOBILE | 16 | 14 | 13 | 1 | 3 | 92.86% | 81.25% | 86.67% |
| PAN | 15 | 16 | 15 | 1 | 0 | 93.75% | 100.00% | 96.77% |
| AADHAAR | 12 | 7 | 7 | 0 | 5 | 100.00% | 58.33% | 73.68% |
| UPI | 8 | 7 | 7 | 0 | 1 | 100.00% | 87.50% | 93.33% |
| BANK_ACCOUNT | 12 | 12 | 12 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| PERSON | 16 | 0 | 0 | 0 | 16 | N/A | 0.00% | 0.00% |
| ADDRESS | 15 | 0 | 0 | 0 | 15 | N/A | 0.00% | 0.00% |
| Original three | 48 | 48 | 45 | 3 | 3 | 93.75% | 93.75% | 93.75% |
| Six deterministic | 80 | 74 | 71 | 3 | 9 | 95.95% | 88.75% | 92.21% |
| All eight | 111 | 74 | 71 | 3 | 40 | 95.95% | 63.96% | 76.76% |

### hinglish

| View | Support | Predictions | TP | FP | FN | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| EMAIL | 17 | 17 | 17 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| MOBILE | 16 | 17 | 16 | 1 | 0 | 94.12% | 100.00% | 96.97% |
| PAN | 15 | 16 | 15 | 1 | 0 | 93.75% | 100.00% | 96.77% |
| AADHAAR | 12 | 8 | 8 | 0 | 4 | 100.00% | 66.67% | 80.00% |
| UPI | 9 | 9 | 9 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| BANK_ACCOUNT | 13 | 13 | 13 | 0 | 0 | 100.00% | 100.00% | 100.00% |
| PERSON | 16 | 0 | 0 | 0 | 16 | N/A | 0.00% | 0.00% |
| ADDRESS | 15 | 0 | 0 | 0 | 15 | N/A | 0.00% | 0.00% |
| Original three | 48 | 50 | 48 | 2 | 0 | 96.00% | 100.00% | 97.96% |
| Six deterministic | 82 | 80 | 78 | 2 | 4 | 97.50% | 95.12% | 96.30% |
| All eight | 113 | 80 | 78 | 2 | 35 | 97.50% | 69.03% | 80.83% |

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
| AADHAAR | 24 | 15 | 0 | 9 | 37.50% |
| UPI | 17 | 16 | 0 | 1 | 5.88% |
| BANK_ACCOUNT | 25 | 25 | 0 | 0 | 0.00% |
| PERSON | 32 | 0 | 0 | 32 | 100.00% |
| ADDRESS | 30 | 0 | 0 | 30 | 100.00% |
| Original three | 96 | 93 | 0 | 3 | 3.12% |
| Six deterministic | 162 | 149 | 0 | 13 | 8.02% |
| All | 224 | 149 | 0 | 75 | 33.48% |
| en | 111 | 71 | 0 | 40 | 36.04% |
| hinglish | 113 | 78 | 0 | 35 | 30.97% |

| Language | Forwarded sensitive messages | Leaking messages | Message leakage rate |
| --- | --- | --- | --- |
| All | 174 | 61 | 35.06% |
| en | 86 | 33 | 38.37% |
| hinglish | 88 | 28 | 31.82% |

## Mixed-category overlaps

0 union regions across 0 development messages.

## Representative failures

| Development ID | Expected | Predicted at occurrence | Observation |
| --- | --- | --- | --- |
| dev_021 | `MOBILE [11:26]` | None | An original-category occurrence remained fully exposed. |
| dev_049 | `AADHAAR [70:84]` | None | An occurrence outside the original three remained fully exposed. |
| dev_057 | `UPI [0:23]` | None | An occurrence outside the original three remained fully exposed. |
| dev_079 | `PERSON [34:44]` | None | An occurrence outside the original three remained fully exposed. |
| dev_095 | `ADDRESS [44:71]` | None | An occurrence outside the original three remained fully exposed. |
| dev_215 | None | `EMAIL [0:25]` | Zero-entity message flagged by a structural rule. |
| dev_217 | None | `MOBILE [39:49]` | Zero-entity message flagged by a structural rule. |
| dev_225 | None | `PAN [23:33]` | Zero-entity message flagged by a structural rule. |

## Method and limitations

Each request sends one user message to the existing FastAPI route and starts a fresh token mapping. The in-process mock returns the same synthetic assistant reply. The harness verifies the provider argument’s model, fields, message count and role. A fresh production transformer replays the request and records the original intervals it replaces. Unchanged source gaps plus the actual replacements must reconstruct the exact captured provider text. This assumes deterministic, position-preserving transformation for one input message.

A forwarded occurrence is fully protected when all its source characters were removed, partially exposed when some survived, and fully exposed when all survived. Each occurrence is measured independently. Coverage uses merged replacement regions and is independent of the replacement category. If a reply fails after the mock call, the outbound exposure still counts when the provider argument can be verified. Requests that never reach the provider are outside leakage denominators. Message-level leakage is the share of forwarded sensitive messages with at least one exposed or partially exposed occurrence. Source-character coverage does not measure residual identity inference from context or tokens. The synthetic development corpus provides no estimate of real traffic or held-out performance.
