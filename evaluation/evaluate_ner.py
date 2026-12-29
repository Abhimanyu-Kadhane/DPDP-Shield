"""Run standalone CPU NER inference on the frozen development split."""

import argparse
import hashlib
import json
import math
import os
import platform
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass
from importlib.metadata import version
from pathlib import Path
from statistics import median
from time import perf_counter

from evaluation.build_dataset import LANGUAGES, ROOT
from evaluation.scoring import EvaluationError, SpanCounts, SpanKey, exact_totals, rate, span_summary, table
from evaluation.validate_dataset import FROZEN_SHA256

MODEL = "en_core_web_sm"
MODEL_RELEASE = "https://github.com/explosion/spacy-models/releases/tag/en_core_web_sm-3.8.0"
# This package's NER component has its own Tok2Vec model.
EXCLUDE = ("tok2vec", "tagger", "parser", "senter", "attribute_ruler", "lemmatizer")
WARMUP = (
    "Please leave the parcel for Alex Morgan at the front desk.",
    "Order kal tak Tara Verma ko dena.",
    "Drop it at Unit 6, Silver Hall, near the station.",
)
VIEWS = (
    ("PERSON", "PERSON", frozenset({"PERSON"})),
    ("Address A (FAC)", "ADDRESS", frozenset({"FAC"})),
    ("Address B (FAC/LOC/GPE)", "ADDRESS", frozenset({"FAC", "LOC", "GPE"})),
)
GROUP_NAMES = {"en": "English", "hinglish": "Hinglish"}


@dataclass(frozen=True)
class NerResult:
    id: str
    language: str
    kind: str
    gold: SpanCounts
    raw: list[SpanKey]


def extract_spans(text: str, entities) -> list[SpanKey]:
    spans = []
    for entity in entities:
        start, end = entity.start_char, entity.end_char
        if not 0 <= start < end <= len(text) or text[start:end] != entity.text:
            raise EvaluationError(f"spaCy span [{start}:{end}] does not match the original text")
        spans.append((entity.label_, start, end))
    return spans


def map_predictions(raw: list[SpanKey], target: str, labels: frozenset[str]) -> SpanCounts:
    return Counter((target, start, end) for label, start, end in raw if label in labels)


def address_coverage(pairs: list[tuple[SpanCounts, SpanCounts]]) -> Counter[str]:
    counts = Counter()
    for gold, predicted in pairs:
        union: list[tuple[int, int]] = []
        for start, end in sorted((start, end) for _, start, end in predicted):
            if union and start <= union[-1][1]:
                union[-1] = union[-1][0], max(end, union[-1][1])
            else:
                union.append((start, end))
        for _, start, end in gold.elements():
            covered = sum(max(0, min(end, right) - max(start, left)) for left, right in union)
            size = end - start
            outcome = "complete" if covered == size else "partial" if covered else "none"
            counts[outcome] += 1
            counts["covered characters"] += covered
            counts["gold characters"] += size
    return counts


def score_sections(results: list[NerResult]) -> list[str]:
    metrics_rows, zero_rows, coverage_rows = [], [], []
    for view, target, labels in VIEWS:
        pairs = [
            (Counter({span: count for span, count in r.gold.items() if span[0] == target}),
             map_predictions(r.raw, target, labels))
            for r in results
        ]
        groups = [("All", pairs)] + [
            (GROUP_NAMES[language], [pair for r, pair in zip(results, pairs, strict=True) if r.language == language])
            for language in LANGUAGES
        ]
        scores = [exact_totals(group) for _, group in groups]
        if scores[0] != sum(scores[1:], Counter()):
            raise EvaluationError(f"{view} exact-span language totals do not reconcile")
        for (name, _), counts in zip(groups, scores, strict=True):
            tp, fp, fn = (counts[key] for key in ("tp", "fp", "fn"))
            metrics_rows.append((view, name, counts["support"], counts["predictions"], tp, fp, fn,
                                 rate(tp, tp + fp), rate(tp, tp + fn), rate(2 * tp, 2 * tp + fp + fn)))

        for name, kind in (("All zero-entity", None), ("Ordinary clean", "clean"), ("Challenge negatives", "challenge")):
            predictions = [pair[1].total() for r, pair in zip(results, pairs, strict=True)
                           if not r.gold and (kind is None or r.kind == kind)]
            flagged = sum(bool(count) for count in predictions)
            zero_rows.append((view, name, len(predictions), flagged, sum(predictions), rate(flagged, len(predictions))))

        if target == "ADDRESS":
            coverage = [address_coverage(group) for _, group in groups]
            if coverage[0] != sum(coverage[1:], Counter()):
                raise EvaluationError(f"{view} source-coverage language totals do not reconcile")
            for (name, _), exact, counts in zip(groups, scores, coverage, strict=True):
                complete, partial, none = (counts[key] for key in ("complete", "partial", "none"))
                if complete + partial + none != exact["support"]:
                    raise EvaluationError(f"{view} source-coverage occurrence counts do not reconcile")
                covered, gold = counts["covered characters"], counts["gold characters"]
                coverage_rows.append((view, name, exact["support"], complete, partial, none, covered, gold, rate(covered, gold)))

    return [
        "## Exact-span results\n\n" + table(
            ("View", "Language", "Gold", "Predictions", "TP", "FP", "FN", "Precision", "Recall", "F1"), metrics_rows,
        ),
        "## Zero-entity messages\n\n" + table(
            ("View", "Group", "Messages", "Flagged messages", "False-positive spans", "Flag rate"), zero_rows,
        ),
        "## Address source coverage\n\n" + table(
            ("Proxy", "Language", "Gold", "Complete", "Partial", "None", "Covered chars", "Gold chars", "Char coverage"),
            coverage_rows,
        ),
    ]


def overlapping(span: SpanKey, candidates) -> list[SpanKey]:
    _, start, end = span
    return [candidate for candidate in candidates if candidate[1] < end and start < candidate[2]]


def failure_section(results: list[NerResult]) -> str:
    examples = {}
    broad_labels = VIEWS[2][2]
    for r in results:
        for gold in r.gold:
            near = overlapping(gold, r.raw)
            if gold[0] == "PERSON" and gold not in near:
                if any(label == "PERSON" for label, _, _ in near):
                    note = "Name boundary mismatch"
                elif near:
                    note = "Name overlaps a different model label"
                else:
                    note = "No model entity overlaps the name"
                examples.setdefault(note, (r.id, span_summary([gold]), span_summary(near)))
            if gold[0] == "ADDRESS":
                if any(label == "ORG" for label, _, _ in near):
                    examples.setdefault("Address overlaps an excluded ORG label", (r.id, span_summary([gold]), span_summary(near)))
                addresses = [span for span in near if span[0] in broad_labels]
                if addresses and address_coverage([(Counter([gold]), Counter(addresses))])["partial"]:
                    examples.setdefault("Address proxy covers only part of the reference", (
                        r.id, span_summary([gold]), span_summary(addresses),
                    ))

        for span in r.raw:
            label = span[0]
            if label == "PERSON" and not overlapping(span, (s for s in r.gold if s[0] == "PERSON")):
                examples.setdefault("Unrelated PERSON prediction", (r.id, span_summary(r.gold), span_summary([span])))
            if label in broad_labels and not r.gold:
                note = "Address proxy flagged a zero-entity message" if r.kind == "clean" else "Address proxy flagged a challenge negative"
                examples.setdefault(note, (r.id, "None", span_summary([span])))

    return "## Representative errors\n\n" + table(
        ("Record ID", "Relevant gold", "Relevant model label and span", "Observation"),
        [(*details, note) for note, details in examples.items()],
    )


def memory_mib() -> tuple[float, float]:
    """Return current and peak RSS for this process in MiB."""
    if sys.platform != "darwin":
        import resource

        rss_kib = subprocess.check_output(["ps", "-o", "rss=", "-p", str(os.getpid())], text=True)
        return int(rss_kib.strip()) / 1024, resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    import ctypes

    class MachTaskBasicInfo(ctypes.Structure):
        _pack_ = 4
        _fields_ = [
            ("virtual_size", ctypes.c_uint64),
            ("resident_size", ctypes.c_uint64),
            ("resident_size_max", ctypes.c_uint64),
            ("user_time", ctypes.c_int32 * 2),
            ("system_time", ctypes.c_int32 * 2),
            ("policy", ctypes.c_int32),
            ("suspend_count", ctypes.c_int32),
        ]

    library = ctypes.CDLL(None)
    task = ctypes.c_uint.in_dll(library, "mach_task_self_")
    task_info = library.task_info
    task_info.argtypes = (ctypes.c_uint, ctypes.c_int, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_uint))
    task_info.restype = ctypes.c_int
    info = MachTaskBasicInfo()
    count = ctypes.c_uint(ctypes.sizeof(info) // ctypes.sizeof(ctypes.c_uint))
    mach_task_basic_info = 20
    code = task_info(task, mach_task_basic_info, ctypes.cast(ctypes.byref(info), ctypes.POINTER(ctypes.c_int)), ctypes.byref(count))
    if code != 0:
        raise EvaluationError(f"Could not read current and peak process RSS (Mach task_info status {code})")
    return info.resident_size / 1024 ** 2, info.resident_size_max / 1024 ** 2


def benchmark(records: list[dict], digest: str) -> str:
    import spacy

    spacy.require_cpu()
    before_rss, _ = memory_mib()
    start = perf_counter()
    nlp = spacy.load(MODEL, exclude=EXCLUDE)
    load_time = perf_counter() - start
    after_rss, _ = memory_mib()
    if nlp.pipe_names != ["ner"]:
        raise EvaluationError(f"Unexpected active pipeline components: {nlp.pipe_names}")
    for text in WARMUP:
        extract_spans(text, nlp(text).ents)

    results, latencies = [], []
    for record in records:
        text = record["text"]
        start = perf_counter()
        doc = nlp(text)
        latencies.append(perf_counter() - start)
        try:
            if doc.text != text:
                raise EvaluationError("spaCy changed the original message text")
            spans = extract_spans(text, doc.ents)
        except EvaluationError as error:
            raise EvaluationError(f"{record['id']}: {error}") from None
        gold = Counter((entity["category"], entity["start"], entity["end"]) for entity in record["entities"])
        results.append(NerResult(record["id"], record["language"], record["kind"], gold, spans))
    _, peak_rss = memory_mib()

    os_name = f"macOS {platform.mac_ver()[0]}" if sys.platform == "darwin" else platform.system()
    labels = ", ".join(f"`{label}`" for label in nlp.get_pipe("ner").labels)
    p95 = sorted(latencies)[math.ceil(0.95 * len(latencies)) - 1]
    sections = [
        "# Task 4.3A · Standalone spaCy NER experiment",
        "## Model and environment\n\n"
        f"- Python `{platform.python_version()}` on {os_name} `{platform.machine()}` CPU.\n"
        f"- spaCy `{spacy.__version__}`, Thinc `{version('thinc')}`, NumPy `{version('numpy')}`, BLIS `{version('blis')}`.\n"
        f"- Model `{MODEL}` `{version(MODEL)}`, license `{nlp.meta['license']}`. [Official model release]({MODEL_RELEASE})\n"
        "- Active pipeline component `ner`, which includes its own Tok2Vec encoder. The tokenizer is also active. "
        "Excluded the shared `tok2vec`, `tagger`, `parser`, `senter`, `attribute_ruler` and `lemmatizer`.\n"
        f"- Available NER labels {labels}.\n"
        f"- Development SHA-256 `{digest}`. {len(results)} messages with "
        f"{sum(r.gold.total() for r in results)} annotated occurrences.",
        "## Reproduce\n\n"
        "```sh\npython3.12 -m venv evaluation/.venv\n"
        "evaluation/.venv/bin/python -m pip install --only-binary=:all: -r evaluation/requirements-ner.txt\n"
        "evaluation/.venv/bin/python -m evaluation.evaluate_ner\n```",
        "## Method\n\n"
        "One local inference pass over the original development text yields spaCy character spans. Each extracted "
        "slice is checked against the original text. Exact counts use per-message `(category, start, end)` "
        "multisets over every message. The three views keep PERSON, map FAC to ADDRESS, or map FAC/LOC/GPE to ADDRESS. "
        "ORG is outside both proxies. The model has no dedicated postal-address class. Zero-entity messages have no "
        "gold label in any category. Address coverage intersects the union of proxy intervals with each gold span "
        "and counts complete, partial or zero coverage separately from exact matches. No gateway or provider runs "
        "in this experiment, so the coverage figures describe source intervals only.",
        *score_sections(results),
        "## Timing and process memory\n\n" + table(("Measure", "Result"), [
            ("Model load", f"{load_time * 1000:.2f} ms"),
            ("Warm inference median", f"{median(latencies) * 1000:.3f} ms"),
            ("Warm inference p95 (nearest rank)", f"{p95 * 1000:.3f} ms"),
            ("Total measured inference", f"{sum(latencies) * 1000:.2f} ms"),
            ("RSS before model load, after spaCy import", f"{before_rss:.2f} MiB"),
            ("RSS immediately after model load", f"{after_rss:.2f} MiB"),
            ("Change between RSS snapshots", f"{after_rss - before_rss:+.2f} MiB"),
            ("Peak process RSS through inference", f"{peak_rss:.2f} MiB"),
        ]) + "\n\n"
        f"Timing uses `perf_counter()` after {len(WARMUP)} short synthetic warm-up calls. Each measured call "
        "includes tokenization and the active components for one message. Dataset loading, span extraction, "
        "scoring and report writing are outside inference timing. On macOS, `task_info` returns current and "
        "peak resident sizes in bytes. The snapshots and peak are shown in MiB and cover the process, including "
        "dependencies. [Darwin Mach task info definitions](https://github.com/apple-oss-distributions/xnu/blob/main/osfmk/mach/task_info.h)",
        failure_section(results),
    ]
    return "\n\n".join(sections) + "\n"


def cli() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write a new Markdown file instead of printing")
    args = parser.parse_args()
    if args.output and (args.output.suffix != ".md" or args.output.exists()):
        parser.error("report output must be a new .md file")
    try:
        data = (ROOT / "data" / "development.jsonl").read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != FROZEN_SHA256["development"]:
            raise EvaluationError("Development dataset SHA-256 differs from the frozen hash")
        records = [json.loads(line) for line in data.decode("utf-8").removesuffix("\n").split("\n")]
        report = benchmark(records, digest)
        if args.output:
            with args.output.open("x", encoding="utf-8", newline="\n") as output:
                output.write(report)
        else:
            print(report, end="")
    except ModuleNotFoundError as error:
        parser.exit(1, f"Optional NER environment is incomplete ({error.name}). Install evaluation/requirements-ner.txt.\n")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"NER evaluation failed: {error}\n")


if __name__ == "__main__":
    cli()
