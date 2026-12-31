# Task 4.1A · Synthetic evaluation dataset

This corpus freezes span-level ground truth for synthetic customer-support messages before detector tuning. It covers English and Romanized Hinglish across refunds, payments, deliveries, verification and account or profile support. The original production baseline emits `EMAIL`, `MOBILE` and `PAN`. Task 4.2A adds `AADHAAR` and `UPI`, and Task 4.2B adds `BANK_ACCOUNT`. The eight evaluation categories describe the intended contents of the messages.

All messages, names, addresses and identifier values were invented for this corpus. Mailboxes use example domains, and payment handles use fictional provider names. Numeric strings illustrate plausible formats. Their real-world assignment, validity and checksum status are unverified. The corpus is authored and balanced for coverage. Its language, category, format and clean-message frequencies do not estimate real support traffic, and its examples do not cover every valid format or privacy risk.

## Annotation conventions

Offsets are zero-based Python Unicode code-point indices into the exact original `text`, with an inclusive `start` and exclusive `end`. They restart for each message. `text[start:end]` is the entire annotated occurrence. An emoji can occupy one code point, and a combining accent has its own index. Keep the original text and its spacing, case and Unicode representation intact.

| Category | What to mark |
| --- | --- |
| `EMAIL` | The full mailbox used as an email address, including the domain and any internal dots, alias punctuation and subdomains. |
| `MOBILE` | The complete Indian mobile number shown as a contact number. Include a written country prefix and internal spaces, dots, hyphens or grouping parentheses. |
| `PAN` | The complete alphanumeric value presented as a Permanent Account Number. Preserve its case. |
| `AADHAAR` | The full 12-digit value presented as Aadhaar, including spaces or hyphens between written groups. |
| `UPI` | The full virtual payment address presented as a UPI route, including its alias, `@` and provider handle. |
| `BANK_ACCOUNT` | The entire numeric value presented as a bank account number or bank transfer destination. Keep leading zeroes and separators within the number. |
| `PERSON` | The complete name as given for a specific person, including initials, a single given name or a mononym when that is the whole supplied name. Include internal punctuation such as an initial's period or an apostrophe. Leave honorifics, roles and grammatical possessives outside the span. |
| `ADDRESS` | The contiguous address or actionable address fragment supplied for a customer, site or delivery. Include unit, building, street, locality, PIN and their internal punctuation when included in the supplied fragment. Stop at a new field, addressee or delivery instruction. A broad location or service area mentioned by itself stays unmarked. |

- Leave surrounding whitespace, quotes, brackets, sentence punctuation and field labels outside the span. Include punctuation that belongs to the value itself. Parentheses enclosing a whole phone are wrappers, while parentheses around an internal digit group belong to the phone.
- Give every occurrence its own span, even when the value repeats exactly. List distinct entities in text order. Choose the full value supported by context so spans do not overlap. An email mailbox resembling a PAN, a numeric UPI alias and a PIN inside a supplied address receive only the enclosing entity label.
- Use what the sender says the number represents. Account numbers can have the same length and grouping as order references, serials, locker codes or identity numbers. An explicit correction takes precedence over the pasted column heading. For example, an order reference copied into a bank account column stays unmarked. A suffix or masked fragment such as `•••• 2639` is outside the corpus definition of a full identifier.
- Use the stated role of `@` strings. A correspondence inbox is `EMAIL`, a payment route is `UPI`, and an explicitly literal sample or status tag is unmarked even if its shape matches an identifier. Explicit catalog codes and UI mode names are unmarked for the same reason. If an intended role is unclear, clarify it in the authored message or leave that example out of the corpus.

## Schema and split

Each UTF-8 JSONL line is one message with `id`, `family`, `language`, `kind`, `text` and `entities`. Each entity has exactly `category`, `start` and `end`. IDs use `dev_001` and `heldout_001` style prefixes and follow stable source order within each split. `language` is `en` or `hinglish`. `kind` is `single` for one span, `multi` for two or more spans, `clean` for ordinary messages with no spans, or `challenge` for cases in which context or format matters. Challenge messages can have zero or more spans. Zero-span messages use `"entities": []`.

| Split | Messages | Families | English | Hinglish | Single | Multi | Clean | Challenge | Zero spans | Entity spans |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Development | 240 | 48 | 120 | 120 | 108 | 48 | 48 | 36 | 66 | 224 |
| Held-out | 80 | 16 | 40 | 40 | 36 | 16 | 16 | 12 | 20 | 86 |
| Total | 320 | 64 | 160 | 160 | 144 | 64 | 64 | 48 | 86 | 310 |

Each family contains four or six messages built around a support situation and annotation pattern. Closely related wording, identifier or punctuation changes, both languages and contextual positive/negative pairs stay in the same family. Families were assigned directly to their split source files during authoring. Each category appears in at least two families per language in each split. The 48 development and 16 held-out families have zero intersection.

The source files under `source/` are authoritative for the text and annotations. A `# family kind` header starts each family, and each row begins with `en ` or `hinglish `. `{{CATEGORY|value}}` wraps a labeled segment. The builder removes the markers and tracks segment lengths as it concatenates each message. It uses no production detector or transformation code. Fixed source order, field order, UTF-8 encoding and LF line endings produce byte-identical JSONL without a random seed.

### Development examples

| ID | Original message | Annotated slices |
| --- | --- | --- |
| `dev_005` | Café desk update ☕ — forward the refund confirmation to cup.refund@receipts.example.org, please. | `EMAIL [57:88]` → `cup.refund@receipts.example.org` |
| `dev_115` | I typed lark.guest@example.org at checkout and again as lark.guest@example.org on the receipt page. Why didn't it save? | `EMAIL [8:30]` and `EMAIL [56:78]` → `lark.guest@example.org` at both positions |
| `dev_207` | Payout review mein 720461835927 order number hai. Khata field blank rehne do. | `[]` |
| `dev_208` | Payout review mein 720461835927 bank khata number hai. Order field blank rehne do. | `BANK_ACCOUNT [19:31]` → `720461835927` |

## Rebuild and validate

Use Python 3.10 or later from the repository root. Routine development commands open only the development source and JSONL. The builder requires an output directory and refuses to overwrite an existing file.

```sh
python3 evaluation/validate_dataset.py
scratch=$(mktemp -d)
python3 evaluation/build_dataset.py --output-dir "$scratch"
cmp evaluation/data/development.jsonl "$scratch/development.jsonl"
```

For the initial Task 4.1A freeze review, the following commands validate both checked-in splits and compare independent builds. The second block uses the same temporary directory as above.

```sh
python3 evaluation/validate_dataset.py --split all
python3 evaluation/build_dataset.py --split heldout --output-dir "$scratch"
cmp evaluation/data/heldout.jsonl "$scratch/heldout.jsonl"
python3 evaluation/validate_dataset.py --split all --data-dir "$scratch"
```

The validator checks schema, stable IDs, duplicate text, span ordering, consistency with each kind, split coverage, split-family isolation and the frozen hashes. It reconstructs every message by comparing the text gaps and slices against the authored segments. Duplicate text checks use NFC normalization, case folding and whitespace collapse. They catch differences in case or spacing, but can miss punctuation variants, substitutions, paraphrases and translations. During authoring, representative contextual pairs, repeated values, Unicode boundaries and closely worded families were reviewed manually. A one-off comparison of same-language messages also ranked similar wording after substituting category names for authored entity values. The review of those matches used the support intent and annotation context. These checks cannot establish that every semantic label is correct or that every near-duplicate is detectable.

| Frozen file | SHA-256 |
| --- | --- |
| `data/development.jsonl` | `49e2afab7a61807b99e7d155048ef503479ca18a166ad4ab638a2aa092b50583` |
| `data/heldout.jsonl` | `3e1168f4fdbc14ad960636623e85cabd1ba46ed14697e17cb10e4304c3990ce9` |

The validator pins these digests and fails on a mismatch, even if the changed JSONL still parses. The builder never updates the pins. A change to the frozen corpus requires explicit review as a new dataset version.

## Held-out isolation

The initial Task 4.1A freeze review covered integrity of both splits. Use development data for the baseline and all tuning, debugging, model selection and policy iteration. Keep the held-out source and JSONL out of those workflows. Run the first held-out detector evaluation in Phase 7 after detector settings are fixed.

## Task 4.1B · Development evaluation

From the repository root, use the project Python environment to run the original detector baseline or compare a later implementation against it. The command uses a fixed development JSONL path and checks the pinned development SHA-256 before scoring. It accepts no split or dataset path argument.

```sh
python -m evaluation.evaluate
python -m evaluation.evaluate --output /tmp/dpdp-development-results.md
python -m pytest -q evaluation/test_evaluate.py
```

The first command prints Markdown. `--output` writes a new Markdown file and refuses to overwrite an existing one, including [the baseline report](results/baseline.md). Reports contain counts, record IDs and span offsets. If gateway execution or provider attribution fails, the command prints the diagnostics, exits nonzero and leaves the requested output path unwritten. A provider call followed by a failing reply still contributes outbound coverage when its capture can be verified.

Raw spans are scored using occurrence counts for each message. The gateway measurement sends one `user` message at a time with model `mock` in tokenize mode. It captures the actual provider request and checks the outbound fields and exact text against a production transformer replay. The replay records the source intervals replaced by the production code. Leakage measures surviving source characters per occurrence, including partial exposure. It does not measure what someone might infer from the remaining context or generated tokens.

### Reproduce the original rules after production changes

Use a separate checkout of `de4986e` with the pre-hybrid evaluation tools and the pinned development JSONL. From the current repository root, with dependencies installed in `.venv`, run the following.

```sh
runner="$PWD/.venv/bin/python"
original=$(mktemp -d)
git worktree add --detach "$original" de4986e
mkdir -p "$original/evaluation/data"
git archive 1ace922 evaluation/evaluate.py evaluation/scoring.py evaluation/build_dataset.py evaluation/validate_dataset.py | tar -x -C "$original"
cp evaluation/data/development.jsonl "$original/evaluation/data/"
(cd "$original" && "$runner" -m evaluation.evaluate)
```

The repository HEAD shown by this replay will be `de4986e`. Compare the detector and development hashes and the metrics shared with the frozen baseline. The baseline run used the corpus commit with the same production files.

## Task 4.2B · Expanded deterministic rules

The [expanded-rules report](results/expanded-rules.md) records the six-category detector on the same 240 development messages as the [original baseline](results/baseline.md). To reproduce the expanded report from the expanded detector checkout, run the following from the repository root with the project environment active.

```sh
scratch=$(mktemp -d)
python -m evaluation.evaluate --output "$scratch/expanded-rules.md"
```

The six-category view uses the same category filter for all revisions and keeps every message. The all-eight view also scores PERSON and ADDRESS. The comparison below uses the existing tokenize gateway and the same frozen annotations at each revision.

| Measure | Original `de4986e` | Task 4.2A `09c4523` | Expanded rules |
| --- | ---: | ---: | ---: |
| Original-three F1 | 95.88% | 95.88% | 95.88% |
| Six-category F1 | 71.54% | 85.22% | 94.30% |
| All-eight TP / FP / FN | 93 / 5 / 131 | 124 / 5 / 100 | 149 / 5 / 75 |
| All-eight F1 | 57.76% | 70.25% | 78.84% |
| Forwarded entity leakage | 131/224 | 100/224 | 75/224 |
| Forwarded sensitive message leakage | 107/174 | 86/174 | 61/174 |
| Zero-entity messages flagged | 5/66 | 5/66 | 5/66 |

## Task 4.3A · Standalone NER experiment

Install the pinned CPU dependencies and the official English model in a separate, ignored virtual environment. The optional setup leaves production requirements and the gateway package independent of spaCy. [spaCy installation guide](https://spacy.io/usage) · [Official model release](https://github.com/explosion/spacy-models/releases/tag/en_core_web_sm-3.8.0)

```sh
python3.12 -m venv evaluation/.venv
evaluation/.venv/bin/python -m pip install --only-binary=:all: -r evaluation/requirements-ner.txt
evaluation/.venv/bin/python -m evaluation.evaluate_ner
```

Use `--output /tmp/dpdp-ner-results.md` to write a fresh copy of the measurements. The [experiment report](results/ner-experiment.md) includes the reviewed failure examples and recommendation. The command verifies the pinned development hash and runs one local CPU pass with the tokenizer and `ner`, which has its own Tok2Vec encoder. Each pass scores PERSON and both address proxies from the same original-text predictions. Source coverage measures overlap with annotated intervals, and the experiment makes no gateway or provider calls.

The focused offset, scoring and coverage tests run in the regular project environment with `python -m pytest -q evaluation/test_evaluate_ner.py`. They use synthetic spans and require no model download.

## Task 4.3B · Hybrid development comparison

Use the same optional environment as the standalone experiment, with the standard gateway dependencies installed alongside spaCy. The comparison launches sequential, fresh `rules` and `hybrid` processes using that single interpreter. It checks the frozen development hash in each process and captures the real in-process mock payloads. [Hybrid comparison report](results/hybrid-comparison.md)

```sh
evaluation/.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt -r evaluation/requirements-ner.txt
evaluation/.venv/bin/python -m evaluation.compare_hybrid
```

Add `--output /tmp/dpdp-hybrid-comparison.md` to save a new set of measurements. Each mode warms up on three synthetic requests and times the same 240 TestClient requests. Direct detection and coverage replay run outside the measured requests using the exact detector initialized by the gateway. The report separates model startup and process memory from the warm timing. Both language groups use the configured mode throughout inference, and the comparison groups them after the predictions have been produced. The saved report adds an interpretation of the results and keeps `rules` as the default recommendation.

## Phase 7 · Final comparison protocol

The [frozen protocol](final-protocol.md) documents the final harness, the development-only rehearsal, and the separate authorization required for held-out execution.

## Task 7.2C · Latency benchmark

From the repository root, use the existing native Python 3.12 evaluation environment with the [pinned hybrid dependencies](#task-43b--hybrid-development-comparison).

```sh
evaluation/.venv/bin/python -m evaluation.benchmark_latency --output evaluation/results/latency.md
```

The benchmark compares the direct mock, rules gateway, and hybrid gateway in three sequential fresh processes. All three use the frozen development workload. For another run, pass a new `.md` path in an existing directory. The runner preserves existing reports. [Timing protocol](final-protocol.md#task-72c-latency-protocol)
