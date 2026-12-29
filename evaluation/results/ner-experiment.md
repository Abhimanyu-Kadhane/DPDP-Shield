# Task 4.3A · Standalone spaCy NER experiment

## Model and environment

- Python `3.12.4` on macOS 27.2.1 `arm64` CPU.
- spaCy `3.8.18`, Thinc `8.3.14`, NumPy `2.6.0`, BLIS `1.3.4`.
- Model `en_core_web_sm` `3.8.0`, license `MIT`. [Official model release](https://github.com/explosion/spacy-models/releases/tag/en_core_web_sm-3.8.0)
- Active pipeline component `ner`, which includes its own Tok2Vec encoder. The tokenizer is also active. Excluded the shared `tok2vec`, `tagger`, `parser`, `senter`, `attribute_ruler` and `lemmatizer`.
- Available NER labels `CARDINAL`, `DATE`, `EVENT`, `FAC`, `GPE`, `LANGUAGE`, `LAW`, `LOC`, `MONEY`, `NORP`, `ORDINAL`, `ORG`, `PERCENT`, `PERSON`, `PRODUCT`, `QUANTITY`, `TIME`, `WORK_OF_ART`.
- Development SHA-256 `49e2afab7a61807b99e7d155048ef503479ca18a166ad4ab638a2aa092b50583`. 240 messages with 224 annotated occurrences.

## Reproduce

```sh
python3.12 -m venv evaluation/.venv
evaluation/.venv/bin/python -m pip install --only-binary=:all: -r evaluation/requirements-ner.txt
evaluation/.venv/bin/python -m evaluation.evaluate_ner
```

## Method

One local inference pass over the original development text yields spaCy character spans. Each extracted slice is checked against the original text. Exact counts use per-message `(category, start, end)` multisets over every message. The three views keep PERSON, map FAC to ADDRESS, or map FAC/LOC/GPE to ADDRESS. ORG is outside both proxies. The model has no dedicated postal-address class. Zero-entity messages have no gold label in any category. Address coverage intersects the union of proxy intervals with each gold span and counts complete, partial or zero coverage separately from exact matches. No gateway or provider runs in this experiment, so the coverage figures describe source intervals only.

## Exact-span results

| View | Language | Gold | Predictions | TP | FP | FN | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| PERSON | All | 32 | 166 | 16 | 150 | 16 | 9.64% | 50.00% | 16.16% |
| PERSON | English | 16 | 19 | 12 | 7 | 4 | 63.16% | 75.00% | 68.57% |
| PERSON | Hinglish | 16 | 147 | 4 | 143 | 12 | 2.72% | 25.00% | 4.91% |
| Address A (FAC) | All | 30 | 1 | 0 | 1 | 30 | 0.00% | 0.00% | 0.00% |
| Address A (FAC) | English | 15 | 0 | 0 | 0 | 15 | N/A | 0.00% | 0.00% |
| Address A (FAC) | Hinglish | 15 | 1 | 0 | 1 | 15 | 0.00% | 0.00% | 0.00% |
| Address B (FAC/LOC/GPE) | All | 30 | 68 | 0 | 68 | 30 | 0.00% | 0.00% | 0.00% |
| Address B (FAC/LOC/GPE) | English | 15 | 6 | 0 | 6 | 15 | 0.00% | 0.00% | 0.00% |
| Address B (FAC/LOC/GPE) | Hinglish | 15 | 62 | 0 | 62 | 15 | 0.00% | 0.00% | 0.00% |

## Zero-entity messages

| View | Group | Messages | Flagged messages | False-positive spans | Flag rate |
| --- | --- | --- | --- | --- | --- |
| PERSON | All zero-entity | 66 | 24 | 34 | 36.36% |
| PERSON | Ordinary clean | 48 | 20 | 29 | 41.67% |
| PERSON | Challenge negatives | 18 | 4 | 5 | 22.22% |
| Address A (FAC) | All zero-entity | 66 | 0 | 0 | 0.00% |
| Address A (FAC) | Ordinary clean | 48 | 0 | 0 | 0.00% |
| Address A (FAC) | Challenge negatives | 18 | 0 | 0 | 0.00% |
| Address B (FAC/LOC/GPE) | All zero-entity | 66 | 14 | 16 | 21.21% |
| Address B (FAC/LOC/GPE) | Ordinary clean | 48 | 6 | 6 | 12.50% |
| Address B (FAC/LOC/GPE) | Challenge negatives | 18 | 8 | 10 | 44.44% |

## Address source coverage

| Proxy | Language | Gold | Complete | Partial | None | Covered chars | Gold chars | Char coverage |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Address A (FAC) | All | 30 | 0 | 0 | 30 | 0 | 884 | 0.00% |
| Address A (FAC) | English | 15 | 0 | 0 | 15 | 0 | 475 | 0.00% |
| Address A (FAC) | Hinglish | 15 | 0 | 0 | 15 | 0 | 409 | 0.00% |
| Address B (FAC/LOC/GPE) | All | 30 | 0 | 1 | 29 | 11 | 884 | 1.24% |
| Address B (FAC/LOC/GPE) | English | 15 | 0 | 1 | 14 | 11 | 475 | 2.32% |
| Address B (FAC/LOC/GPE) | Hinglish | 15 | 0 | 0 | 15 | 0 | 409 | 0.00% |

## Timing and process memory

| Measure | Result |
| --- | --- |
| Model load | 220.04 ms |
| Warm inference median | 0.952 ms |
| Warm inference p95 (nearest rank) | 1.077 ms |
| Total measured inference | 228.69 ms |
| RSS before model load, after spaCy import | 83.17 MiB |
| RSS immediately after model load | 128.97 MiB |
| Change between RSS snapshots | +45.80 MiB |
| Peak process RSS through inference | 130.58 MiB |

Timing uses `perf_counter()` after 3 short synthetic warm-up calls. Each measured call includes tokenization and the active components for one message. Dataset loading, span extraction, scoring and report writing are outside inference timing. On macOS, `task_info` returns current and peak resident sizes in bytes. The snapshots and peak are shown in MiB and cover the process, including dependencies. [Darwin Mach task info definitions](https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/mach/task_info.h)

## Representative errors

| Record ID | Relevant gold | Relevant model label and span | Observation |
| --- | --- | --- | --- |
| dev_006 | `EMAIL [46:69]` | `PERSON [26:33]` | Unrelated PERSON prediction |
| dev_082 | `PERSON [0:12]` | `PERSON [0:20]` | Name boundary mismatch |
| dev_083 | `PERSON [72:84]` | None | No model entity overlaps the name |
| dev_084 | `PERSON [39:50]` | `WORK_OF_ART [39:50]` | Name overlaps a different model label |
| dev_095 | `ADDRESS [44:71]` | `CARDINAL [53:55]`, `ORG [44:51]` | Address overlaps an excluded ORG label |
| dev_155 | `ADDRESS [77:100]` | `LOC [89:100]` | Address proxy covers only part of the reference |
| dev_168 | None | `GPE [38:41]` | Address proxy flagged a zero-entity message |
| dev_207 | None | `GPE [45:48]` | Address proxy flagged a challenge negative |

## Review and recommendation

- Supplemental development spot checks showed a missed initial in `dev_087` (gold `PERSON [28:38]`, predicted `PERSON [30:38]`) and a surname-only prediction in `dev_136` (gold `PERSON [56:65]`, predicted `PERSON [62:65]`). In `dev_082` the prediction included words after the name, and in `dev_084` the span was correct with the wrong label.
- The English map label in `dev_229` is a public service area. Proxy B flagged it as `LOC [40:52]` even though the message has no address. In `dev_168` and `dev_207` the `GPE` span was a common Hinglish word. `dev_095` shows an `ORG` span inside an address. Both proxies excluded it. The only overlapping address proxy in the scored pass was the `LOC` fragment in `dev_155`, which covered 11 of that address's 23 characters.

Keep the expanded deterministic rules as the default. For Task 4.3B, evaluate an opt-in English PERSON-only path against those rules. English PERSON recall was 12/16 with 7 false positives. Hinglish produced 143 false-positive PERSON spans for 4 correct names, so the raw mapping is unsuitable as a default across both languages. Neither address proxy found a full address, and the broader proxy produced 68 false positives for a single partial overlap. Leave both proxies out of the hybrid path.

These results describe one English model on short synthetic development messages. Real-traffic performance, end-to-end latency and provider leakage require separate measurement. The aggregate scores and resource measurements use one measured development pass. The supplemental spot checks above were untimed.
