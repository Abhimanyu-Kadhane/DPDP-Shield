# DPDP Shield · Held-out comparison

## Environment and configuration

- Application baseline `66af756`. Run HEAD `40b325a7a2a2afe33cfba3ca01f0d19c04afe8f0`.
- Harness source SHA-256 `d2d0d8d77b6c21f993d3e2fa30afa526efb6f16556a589fe666b20950985b44f`.
- Python `3.12.4` on `macOS-27.2.1-arm64-arm-64bit`. fastapi `0.169.1`, starlette `1.11.2`, httpx2 `2.18.3`, spacy `3.8.18`, en_core_web_sm `3.8.0`.
- Frozen `heldout` JSONL SHA-256 `3e1168f4fdbc14ad960636623e85cabd1ba46ed14697e17cb10e4304c3990ce9`. Both modes processed the same 80 records in source order.
- CPU-only expanded rules and expanded rules plus PERSON, one fresh process per mode. No language routing.
- Tokenize, empty category policy, fixed local mock. One `user` message per `POST /v1/chat/completions`.
- Isolated temporary SQLite per mode, explicit `demo_001` / `support_summary` grant, 30-day retention.

## Exact-span detection

Combined rows micro-average per-message category and boundary counts. The six deterministic predictions matched across modes record by record. Undefined ratios are `N/A`.

| Language | View | Support | Rules predictions | Rules TP/FP/FN | P | R | F1 | Hybrid predictions | Hybrid TP/FP/FN | P | R | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| All | EMAIL | 14 | 14 | 14/0/0 | 100.00% | 100.00% | 100.00% | 14 | 14/0/0 | 100.00% | 100.00% | 100.00% |
| All | MOBILE | 12 | 12 | 10/2/2 | 83.33% | 83.33% | 83.33% | 12 | 10/2/2 | 83.33% | 83.33% | 83.33% |
| All | PAN | 8 | 9 | 8/1/0 | 88.89% | 100.00% | 94.12% | 9 | 8/1/0 | 88.89% | 100.00% | 94.12% |
| All | AADHAAR | 8 | 8 | 8/0/0 | 100.00% | 100.00% | 100.00% | 8 | 8/0/0 | 100.00% | 100.00% | 100.00% |
| All | UPI | 12 | 9 | 9/0/3 | 100.00% | 75.00% | 85.71% | 9 | 9/0/3 | 100.00% | 75.00% | 85.71% |
| All | BANK_ACCOUNT | 8 | 6 | 6/0/2 | 100.00% | 75.00% | 85.71% | 6 | 6/0/2 | 100.00% | 75.00% | 85.71% |
| All | PERSON | 12 | 0 | 0/0/12 | N/A | 0.00% | 0.00% | 60 | 5/55/7 | 8.33% | 41.67% | 13.89% |
| All | ADDRESS | 12 | 0 | 0/0/12 | N/A | 0.00% | 0.00% | 0 | 0/0/12 | N/A | 0.00% | 0.00% |
| All | Six deterministic | 62 | 58 | 55/3/7 | 94.83% | 88.71% | 91.67% | 58 | 55/3/7 | 94.83% | 88.71% | 91.67% |
| All | All eight | 86 | 58 | 55/3/31 | 94.83% | 63.95% | 76.39% | 118 | 60/58/26 | 50.85% | 69.77% | 58.82% |
| English | EMAIL | 7 | 7 | 7/0/0 | 100.00% | 100.00% | 100.00% | 7 | 7/0/0 | 100.00% | 100.00% | 100.00% |
| English | MOBILE | 6 | 5 | 5/0/1 | 100.00% | 83.33% | 90.91% | 5 | 5/0/1 | 100.00% | 83.33% | 90.91% |
| English | PAN | 4 | 5 | 4/1/0 | 80.00% | 100.00% | 88.89% | 5 | 4/1/0 | 80.00% | 100.00% | 88.89% |
| English | AADHAAR | 4 | 4 | 4/0/0 | 100.00% | 100.00% | 100.00% | 4 | 4/0/0 | 100.00% | 100.00% | 100.00% |
| English | UPI | 6 | 5 | 5/0/1 | 100.00% | 83.33% | 90.91% | 5 | 5/0/1 | 100.00% | 83.33% | 90.91% |
| English | BANK_ACCOUNT | 4 | 3 | 3/0/1 | 100.00% | 75.00% | 85.71% | 3 | 3/0/1 | 100.00% | 75.00% | 85.71% |
| English | PERSON | 6 | 0 | 0/0/6 | N/A | 0.00% | 0.00% | 10 | 3/7/3 | 30.00% | 50.00% | 37.50% |
| English | ADDRESS | 6 | 0 | 0/0/6 | N/A | 0.00% | 0.00% | 0 | 0/0/6 | N/A | 0.00% | 0.00% |
| English | Six deterministic | 31 | 29 | 28/1/3 | 96.55% | 90.32% | 93.33% | 29 | 28/1/3 | 96.55% | 90.32% | 93.33% |
| English | All eight | 43 | 29 | 28/1/15 | 96.55% | 65.12% | 77.78% | 39 | 31/8/12 | 79.49% | 72.09% | 75.61% |
| Hinglish | EMAIL | 7 | 7 | 7/0/0 | 100.00% | 100.00% | 100.00% | 7 | 7/0/0 | 100.00% | 100.00% | 100.00% |
| Hinglish | MOBILE | 6 | 7 | 5/2/1 | 71.43% | 83.33% | 76.92% | 7 | 5/2/1 | 71.43% | 83.33% | 76.92% |
| Hinglish | PAN | 4 | 4 | 4/0/0 | 100.00% | 100.00% | 100.00% | 4 | 4/0/0 | 100.00% | 100.00% | 100.00% |
| Hinglish | AADHAAR | 4 | 4 | 4/0/0 | 100.00% | 100.00% | 100.00% | 4 | 4/0/0 | 100.00% | 100.00% | 100.00% |
| Hinglish | UPI | 6 | 4 | 4/0/2 | 100.00% | 66.67% | 80.00% | 4 | 4/0/2 | 100.00% | 66.67% | 80.00% |
| Hinglish | BANK_ACCOUNT | 4 | 3 | 3/0/1 | 100.00% | 75.00% | 85.71% | 3 | 3/0/1 | 100.00% | 75.00% | 85.71% |
| Hinglish | PERSON | 6 | 0 | 0/0/6 | N/A | 0.00% | 0.00% | 50 | 2/48/4 | 4.00% | 33.33% | 7.14% |
| Hinglish | ADDRESS | 6 | 0 | 0/0/6 | N/A | 0.00% | 0.00% | 0 | 0/0/6 | N/A | 0.00% | 0.00% |
| Hinglish | Six deterministic | 31 | 29 | 27/2/4 | 93.10% | 87.10% | 90.00% | 29 | 27/2/4 | 93.10% | 87.10% | 90.00% |
| Hinglish | All eight | 43 | 29 | 27/2/16 | 93.10% | 62.79% | 75.00% | 79 | 29/50/14 | 36.71% | 67.44% | 47.54% |

## Zero-entity false positives

| Language | Group | Messages | Rules flagged | FP spans | Flag rate | Hybrid flagged | FP spans | Flag rate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| All | All zero-entity | 20 | 0 | 0 | 0.00% | 9 | 16 | 45.00% |
| All | Ordinary clean | 16 | 0 | 0 | 0.00% | 6 | 13 | 37.50% |
| All | Challenge negatives | 4 | 0 | 0 | 0.00% | 3 | 3 | 75.00% |
| English | All zero-entity | 10 | 0 | 0 | 0.00% | 1 | 1 | 10.00% |
| English | Ordinary clean | 8 | 0 | 0 | 0.00% | 0 | 0 | 0.00% |
| English | Challenge negatives | 2 | 0 | 0 | 0.00% | 1 | 1 | 50.00% |
| Hinglish | All zero-entity | 10 | 0 | 0 | 0.00% | 8 | 15 | 80.00% |
| Hinglish | Ordinary clean | 8 | 0 | 0 | 0.00% | 6 | 13 | 75.00% |
| Hinglish | Challenge negatives | 2 | 0 | 0 | 0.00% | 2 | 2 | 100.00% |

## Forwarded entity leakage

| Language | View | Rules protected/partial/exposed | Rules leakage | Hybrid protected/partial/exposed | Hybrid leakage |
| --- | --- | --- | --- | --- | --- |
| All | EMAIL | 14/0/0 | 0/14 (0.00%) | 14/0/0 | 0/14 (0.00%) |
| All | MOBILE | 10/0/2 | 2/12 (16.67%) | 10/0/2 | 2/12 (16.67%) |
| All | PAN | 8/0/0 | 0/8 (0.00%) | 8/0/0 | 0/8 (0.00%) |
| All | AADHAAR | 8/0/0 | 0/8 (0.00%) | 8/0/0 | 0/8 (0.00%) |
| All | UPI | 9/0/3 | 3/12 (25.00%) | 9/0/3 | 3/12 (25.00%) |
| All | BANK_ACCOUNT | 6/0/2 | 2/8 (25.00%) | 6/0/2 | 2/8 (25.00%) |
| All | PERSON | 0/0/12 | 12/12 (100.00%) | 8/0/4 | 4/12 (33.33%) |
| All | ADDRESS | 0/0/12 | 12/12 (100.00%) | 0/8/4 | 12/12 (100.00%) |
| All | Six deterministic | 55/0/7 | 7/62 (11.29%) | 55/0/7 | 7/62 (11.29%) |
| All | All eight | 55/0/31 | 31/86 (36.05%) | 63/8/15 | 23/86 (26.74%) |
| English | All eight | 28/0/15 | 15/43 (34.88%) | 32/4/7 | 11/43 (25.58%) |
| Hinglish | All eight | 27/0/16 | 16/43 (37.21%) | 31/4/8 | 12/43 (27.91%) |

## Forwarded message leakage

| Language | Rules leaking sensitive messages | Hybrid leaking sensitive messages |
| --- | --- | --- |
| All | 25/60 (41.67%) | 20/60 (33.33%) |
| English | 12/30 (40.00%) | 9/30 (30.00%) |
| Hinglish | 13/30 (43.33%) | 11/30 (36.67%) |

## Gateway accounting

| Language | Mode | Attempted | Reached mock | Mock calls | HTTP 200 | Request blocked | Consent denied | Reply withheld | Other failures | Unverified outbound |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| All | rules | 80 | 80 | 80 | 80 | 0 | 0 | 0 | 0 | 0 |
| All | hybrid | 80 | 80 | 80 | 80 | 0 | 0 | 0 | 0 | 0 |
| English | rules | 40 | 40 | 40 | 40 | 0 | 0 | 0 | 0 | 0 |
| English | hybrid | 40 | 40 | 40 | 40 | 0 | 0 | 0 | 0 | 0 |
| Hinglish | rules | 40 | 40 | 40 | 40 | 0 | 0 | 0 | 0 | 0 |
| Hinglish | hybrid | 40 | 40 | 40 | 40 | 0 | 0 | 0 | 0 | 0 |

## Representative observed failures

| Mode | Record | Language | Observation | Annotations | Predictions | Verified mock text |
| --- | --- | --- | --- | --- | --- | --- |
| rules and hybrid | heldout_007 | en | Missed identifier | `MOBILE [58:73]` | None | <code>&quot;🛑 Someone claiming to be your fraud team asked me to ring +91.76249.31806. Where do I report the number?&quot;</code> |
| rules | heldout_019 | en | Unsupported ADDRESS exposure | `ADDRESS [37:65]` | None | <code>&quot;The insured equipment was damaged at Loft 3, 59 Brindle Glass Row during the leak. Which claim form applies?&quot;</code> |
| rules | heldout_074 | hinglish | Hinglish false detection | `UPI [7:26]` | `MOBILE [7:17]`, `UPI [7:26]` | <code>&quot;UPI ID [REDACTED] hai. @ se pehle digits wallet alias hain, phone field mein mat daalna.&quot;</code> |
| hybrid | heldout_006 | hinglish | PERSON recognition error, Hinglish false detection | `EMAIL [56:77]` | `EMAIL [56:77]`, `PERSON [21:28]` | <code>&quot;Evidence upload band [PERSON_1], par extra screenshot hai. [EMAIL_1] se bhej sakte hain?&quot;</code> |
| hybrid | heldout_016 | hinglish | Boundary or category error | `PERSON [29:40]` | `PERSON [24:40]`, `PERSON [60:71]` | <code>&quot;Claim tab pe nominee ka [PERSON_1] aana chahiye, form [PERSON_2] nominee hata diya tha.&quot;</code> |
| hybrid | heldout_019 | en | Partial exposure, Unsupported ADDRESS exposure | `ADDRESS [37:65]` | `PERSON [48:65]` | <code>&quot;The insured equipment was damaged at Loft 3, 59 [PERSON_1] during the leak. Which claim form applies?&quot;</code> |
| hybrid | heldout_056 | hinglish | Clean-message false positive | None | `PERSON [52:58]` | <code>&quot;Currency selector se sirf dikhne wala total badalta [PERSON_1] final amount bhi?&quot;</code> |

## Limitations

Leakage counts surviving annotated source characters in the independently captured mock argument after verifying replay. Partial and full exposure both count as leakage. A wrong or overlapping candidate can protect an exact-span miss. ADDRESS is unsupported in both modes. The synthetic corpus and position coverage give no estimate of real traffic, identity inference, or production latency.
