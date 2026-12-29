# Task 4.3B · Rules and hybrid gateway comparison

## Environment and reproduction

- Python `3.12.4` on `macOS-27.2.1-arm64-arm-64bit`. FastAPI `0.169.1`, Starlette `1.11.2`, HTTPX2 `2.18.3`.
- spaCy `3.8.18` and `en_core_web_sm` `3.8.0` on CPU in hybrid mode. The tokenizer and NER with its internal encoder run locally. Rules mode leaves spaCy unloaded.
- Frozen development JSONL SHA-256 `49e2afab7a61807b99e7d155048ef503479ca18a166ad4ab638a2aa092b50583`. Revisions `f0bc976` (expanded rules) and `1ace922` (standalone model evaluation) precede the integration.

```sh
python3.12 -m venv evaluation/.venv
evaluation/.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt -r evaluation/requirements-ner.txt
evaluation/.venv/bin/python -m evaluation.compare_hybrid
```

## Exact-span detection

Every deterministic candidate was identical at the record level. Each mode uses the same per-message exact category and boundary scoring. Language labels group results after inference.

| Language | View | Gold | Rules TP/FP/FN | P | R | F1 | Hybrid TP/FP/FN | P | R | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| All | EMAIL | 34 | 34/1/0 | 97.14% | 100.00% | 98.55% | 34/1/0 | 97.14% | 100.00% | 98.55% |
| All | MOBILE | 32 | 29/2/3 | 93.55% | 90.62% | 92.06% | 29/2/3 | 93.55% | 90.62% | 92.06% |
| All | PAN | 30 | 30/2/0 | 93.75% | 100.00% | 96.77% | 30/2/0 | 93.75% | 100.00% | 96.77% |
| All | AADHAAR | 24 | 15/0/9 | 100.00% | 62.50% | 76.92% | 15/0/9 | 100.00% | 62.50% | 76.92% |
| All | UPI | 17 | 16/0/1 | 100.00% | 94.12% | 96.97% | 16/0/1 | 100.00% | 94.12% | 96.97% |
| All | BANK_ACCOUNT | 25 | 25/0/0 | 100.00% | 100.00% | 100.00% | 25/0/0 | 100.00% | 100.00% | 100.00% |
| All | PERSON | 32 | 0/0/32 | N/A | 0.00% | 0.00% | 16/150/16 | 9.64% | 50.00% | 16.16% |
| All | ADDRESS | 30 | 0/0/30 | N/A | 0.00% | 0.00% | 0/0/30 | N/A | 0.00% | 0.00% |
| All | Original three | 96 | 93/5/3 | 94.90% | 96.88% | 95.88% | 93/5/3 | 94.90% | 96.88% | 95.88% |
| All | Six deterministic | 162 | 149/5/13 | 96.75% | 91.98% | 94.30% | 149/5/13 | 96.75% | 91.98% | 94.30% |
| All | All eight | 224 | 149/5/75 | 96.75% | 66.52% | 78.84% | 165/155/59 | 51.56% | 73.66% | 60.66% |
| English | EMAIL | 17 | 17/1/0 | 94.44% | 100.00% | 97.14% | 17/1/0 | 94.44% | 100.00% | 97.14% |
| English | MOBILE | 16 | 13/1/3 | 92.86% | 81.25% | 86.67% | 13/1/3 | 92.86% | 81.25% | 86.67% |
| English | PAN | 15 | 15/1/0 | 93.75% | 100.00% | 96.77% | 15/1/0 | 93.75% | 100.00% | 96.77% |
| English | AADHAAR | 12 | 7/0/5 | 100.00% | 58.33% | 73.68% | 7/0/5 | 100.00% | 58.33% | 73.68% |
| English | UPI | 8 | 7/0/1 | 100.00% | 87.50% | 93.33% | 7/0/1 | 100.00% | 87.50% | 93.33% |
| English | BANK_ACCOUNT | 12 | 12/0/0 | 100.00% | 100.00% | 100.00% | 12/0/0 | 100.00% | 100.00% | 100.00% |
| English | PERSON | 16 | 0/0/16 | N/A | 0.00% | 0.00% | 12/7/4 | 63.16% | 75.00% | 68.57% |
| English | ADDRESS | 15 | 0/0/15 | N/A | 0.00% | 0.00% | 0/0/15 | N/A | 0.00% | 0.00% |
| English | Original three | 48 | 45/3/3 | 93.75% | 93.75% | 93.75% | 45/3/3 | 93.75% | 93.75% | 93.75% |
| English | Six deterministic | 80 | 71/3/9 | 95.95% | 88.75% | 92.21% | 71/3/9 | 95.95% | 88.75% | 92.21% |
| English | All eight | 111 | 71/3/40 | 95.95% | 63.96% | 76.76% | 83/10/28 | 89.25% | 74.77% | 81.37% |
| Hinglish | EMAIL | 17 | 17/0/0 | 100.00% | 100.00% | 100.00% | 17/0/0 | 100.00% | 100.00% | 100.00% |
| Hinglish | MOBILE | 16 | 16/1/0 | 94.12% | 100.00% | 96.97% | 16/1/0 | 94.12% | 100.00% | 96.97% |
| Hinglish | PAN | 15 | 15/1/0 | 93.75% | 100.00% | 96.77% | 15/1/0 | 93.75% | 100.00% | 96.77% |
| Hinglish | AADHAAR | 12 | 8/0/4 | 100.00% | 66.67% | 80.00% | 8/0/4 | 100.00% | 66.67% | 80.00% |
| Hinglish | UPI | 9 | 9/0/0 | 100.00% | 100.00% | 100.00% | 9/0/0 | 100.00% | 100.00% | 100.00% |
| Hinglish | BANK_ACCOUNT | 13 | 13/0/0 | 100.00% | 100.00% | 100.00% | 13/0/0 | 100.00% | 100.00% | 100.00% |
| Hinglish | PERSON | 16 | 0/0/16 | N/A | 0.00% | 0.00% | 4/143/12 | 2.72% | 25.00% | 4.91% |
| Hinglish | ADDRESS | 15 | 0/0/15 | N/A | 0.00% | 0.00% | 0/0/15 | N/A | 0.00% | 0.00% |
| Hinglish | Original three | 48 | 48/2/0 | 96.00% | 100.00% | 97.96% | 48/2/0 | 96.00% | 100.00% | 97.96% |
| Hinglish | Six deterministic | 82 | 78/2/4 | 97.50% | 95.12% | 96.30% | 78/2/4 | 97.50% | 95.12% | 96.30% |
| Hinglish | All eight | 113 | 78/2/35 | 97.50% | 69.03% | 80.83% | 82/145/31 | 36.12% | 72.57% | 48.24% |

## Zero-entity false positives

| Language | Group | Messages | Rules flagged | FP spans | Flag rate | Hybrid flagged | FP spans | Flag rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| All | All zero-entity | 66 | 5 | 5 | 7.58% | 28 | 39 | 42.42% |
| All | Ordinary clean | 48 | 0 | 0 | 0.00% | 20 | 29 | 41.67% |
| All | Challenge negatives | 18 | 5 | 5 | 27.78% | 8 | 10 | 44.44% |
| English | All zero-entity | 34 | 3 | 3 | 8.82% | 3 | 3 | 8.82% |
| English | Ordinary clean | 24 | 0 | 0 | 0.00% | 0 | 0 | 0.00% |
| English | Challenge negatives | 10 | 3 | 3 | 30.00% | 3 | 3 | 30.00% |
| Hinglish | All zero-entity | 32 | 2 | 2 | 6.25% | 25 | 36 | 78.12% |
| Hinglish | Ordinary clean | 24 | 0 | 0 | 0.00% | 20 | 29 | 83.33% |
| Hinglish | Challenge negatives | 8 | 2 | 2 | 25.00% | 5 | 7 | 62.50% |

## Captured provider exposure

| Language | View | Rules protected/partial/exposed | Rules leakage | Hybrid protected/partial/exposed | Hybrid leakage |
| --- | --- | --- | --- | --- | --- |
| All | EMAIL | 34/0/0 | 0/34 (0.00%) | 34/0/0 | 0/34 (0.00%) |
| All | MOBILE | 29/0/3 | 3/32 (9.38%) | 29/1/2 | 3/32 (9.38%) |
| All | PAN | 30/0/0 | 0/30 (0.00%) | 30/0/0 | 0/30 (0.00%) |
| All | AADHAAR | 15/0/9 | 9/24 (37.50%) | 15/0/9 | 9/24 (37.50%) |
| All | UPI | 16/0/1 | 1/17 (5.88%) | 16/0/1 | 1/17 (5.88%) |
| All | BANK_ACCOUNT | 25/0/0 | 0/25 (0.00%) | 25/0/0 | 0/25 (0.00%) |
| All | PERSON | 0/0/32 | 32/32 (100.00%) | 21/2/9 | 11/32 (34.38%) |
| All | ADDRESS | 0/0/30 | 30/30 (100.00%) | 0/15/15 | 30/30 (100.00%) |
| All | Original three | 93/0/3 | 3/96 (3.12%) | 93/1/2 | 3/96 (3.12%) |
| All | Six deterministic | 149/0/13 | 13/162 (8.02%) | 149/1/12 | 13/162 (8.02%) |
| All | All eight | 149/0/75 | 75/224 (33.48%) | 170/18/36 | 54/224 (24.11%) |
| English | PERSON | 0/0/16 | 16/16 (100.00%) | 12/1/3 | 4/16 (25.00%) |
| English | All eight | 71/0/40 | 40/111 (36.04%) | 83/5/23 | 28/111 (25.23%) |
| Hinglish | PERSON | 0/0/16 | 16/16 (100.00%) | 9/1/6 | 7/16 (43.75%) |
| Hinglish | All eight | 78/0/35 | 35/113 (30.97%) | 87/13/13 | 26/113 (23.01%) |

| Language | Rules leaking sensitive messages | Hybrid leaking sensitive messages |
| --- | --- | --- |
| All | 61/174 (35.06%) | 48/174 (27.59%) |
| English | 33/86 (38.37%) | 25/86 (29.07%) |
| Hinglish | 28/88 (31.82%) | 23/88 (26.14%) |

## Gateway execution and candidate overlaps

| Language | Mode | Attempted | Reached mock | Provider calls | HTTP 200 | HTTP failures | Messages with any FP | Mixed unions | Messages with mixed unions |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| All | rules | 240 | 240 | 240 | 240 | 0 | 5 | 0 | 0 |
| All | hybrid | 240 | 240 | 240 | 240 | 0 | 97 | 7 | 7 |
| English | rules | 120 | 120 | 120 | 120 | 0 | 3 | 0 | 0 |
| English | hybrid | 120 | 120 | 120 | 120 | 0 | 10 | 1 | 1 |
| Hinglish | rules | 120 | 120 | 120 | 120 | 0 | 2 | 0 | 0 |
| Hinglish | hybrid | 120 | 120 | 120 | 120 | 0 | 87 | 6 | 6 |

## Warm request timing and process memory

| Measure | Rules | Hybrid | Hybrid − rules |
| --- | --- | --- | --- |
| Warm HTTP median | 0.603 ms | 2.489 ms | +1.886 ms |
| Warm HTTP p95 | 0.721 ms | 2.963 ms | +2.243 ms |
| Model import, load and startup check | N/A | 516.154 ms | N/A |
| Process RSS before gateway startup | 46.594 MiB | 48.500 MiB | +1.906 MiB |
| Process RSS after the evaluation pass | 48.266 MiB | 138.500 MiB | +90.234 MiB |
| Peak process RSS through the pass | 48.328 MiB | 138.656 MiB | +90.328 MiB |

Each mode ran in a fresh process on the same interpreter and made 3 synthetic warm-up requests before 240 measured tokenize requests. `perf_counter()` surrounds only `TestClient.post`. Direct detector calls, provider verification, transformation replay, scoring and dataset loading are outside the timer. The p95 uses nearest rank. TestClient measures the in-process route, including reply scanning. The startup figure includes the optional package import and one local model check. RSS and peak RSS use the same process-level method as the standalone experiment and include the evaluator and its workload.

## Representative hybrid failures

| Development ID | Expected | Predicted at occurrence | Observation |
| --- | --- | --- | --- |
| dev_021 | `MOBILE [11:26]` | None | An original-category occurrence remained fully exposed. |
| dev_029 | `MOBILE [0:17]` | `PERSON [0:3]` | An overlapping replacement left part of the occurrence exposed. |
| dev_049 | `AADHAAR [70:84]` | None | An occurrence outside the original three remained fully exposed. |
| dev_057 | `UPI [0:23]` | None | An occurrence outside the original three remained fully exposed. |
| dev_082 | `PERSON [0:12]` | `PERSON [0:20]` | The occurrence was fully removed despite the exact-span miss. |
| dev_083 | `PERSON [72:84]` | None | An occurrence outside the original three remained fully exposed. |
| dev_087 | `PERSON [28:38]` | `PERSON [30:38]` | An overlapping replacement left part of the occurrence exposed. |
| dev_095 | `ADDRESS [44:71]` | None | An occurrence outside the original three remained fully exposed. |
| dev_096 | `ADDRESS [21:52]` | `PERSON [29:39]`, `PERSON [41:62]` | An overlapping replacement left part of the occurrence exposed. |
| dev_158 | None | `PERSON [61:69]` | Zero-entity message received an unmatched candidate. |
| dev_215 | None | `EMAIL [0:25]` | Zero-entity message received an unmatched candidate. |
| dev_217 | None | `MOBILE [39:49]` | Zero-entity message received an unmatched candidate. |
| dev_225 | None | `PAN [23:33]` | Zero-entity message received an unmatched candidate. |

## Example mixed-category unions

| Development ID | Union span | Categories |
| --- | --- | --- |
| dev_008 | [31:57] | EMAIL, PERSON |
| dev_016 | [26:48] | MOBILE, PERSON |
| dev_051 | [35:57] | AADHAAR, PERSON |
| dev_064 | [34:60] | PERSON, UPI |
| dev_112 | [21:41] | MOBILE, PERSON |

## Provider attribution and limits

Each request sent one user message to the actual gateway and the same fixed in-process mock. The evaluator verified model, message fields, role, and content against a position-preserving replay using the same configured detector. A coverage mismatch aborts the comparison. The leakage counts measure annotated positions remaining in the captured outbound text. Overlapping or wrong-boundary candidates can remove some or all of a missed exact span. Source coverage does not measure identity inference, and these synthetic results do not establish real-traffic performance or deployment latency.

## Recommendation

Keep `rules` as the default. Hybrid reduced exposed occurrences from 75 to 54 and leaking sensitive messages from 61 to 48. It also added 150 false-positive spans, concentrated in Hinglish, and raised the number of development messages with any false positive from 5 to 97. English all-eight F1 rose from 76.76% to 81.37%, while Hinglish fell from 80.83% to 48.24%. These results support opt-in English-oriented experiments under local review.

`dev_082` illustrates how a too-wide PERSON candidate can remove a complete name despite an exact-span miss. `dev_087` retained part of the name, and `dev_096` had part of its address removed incidentally by PERSON candidates. Hybrid produced zero ADDRESS predictions and all 30 annotated addresses remained at least partially exposed. Seven mixed-category groups were verified against the actual mock payload using the existing `[REDACTED]` union behavior.
