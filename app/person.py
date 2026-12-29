"""Optional local CPU recognizer for PERSON spans."""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from typing import TYPE_CHECKING

from app.detection import Detector, Span

if TYPE_CHECKING:
    from spacy.tokens import Doc


SPACY_VERSION = "3.8.18"
MODEL = "en_core_web_sm"
MODEL_VERSION = "3.8.0"
# The NER component has its own Tok2Vec encoder in this model.
EXCLUDE = ("tok2vec", "tagger", "parser", "senter", "attribute_ruler", "lemmatizer")


def person_spans(text: str, pipeline: Callable[[str], Doc]) -> list[Span]:
    doc = pipeline(text)
    if doc.text != text:
        raise ValueError("PERSON recognizer changed the original text.")

    spans = []
    for entity in doc.ents:
        if entity.label_ != "PERSON":
            continue
        start, end = entity.start_char, entity.end_char
        if (type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text)
                or text[start:end] != entity.text):
            raise ValueError("PERSON recognizer returned an invalid source span.")
        spans.append(Span("PERSON", start, end))
    return spans


@cache
def load_person_recognizer() -> Detector:
    """Initialize the pinned model once per process, with a local startup check."""
    try:
        import spacy

        if spacy.__version__ != SPACY_VERSION:
            raise ValueError("Unexpected spaCy version.")
        spacy.require_cpu()
        pipeline = spacy.load(MODEL, exclude=EXCLUDE)
        if (pipeline.meta["version"] != MODEL_VERSION or pipeline.pipe_names != ["ner"]
                or "PERSON" not in pipeline.get_pipe("ner").labels):
            raise ValueError("Unexpected PERSON model configuration.")

        def recognize(text: str) -> list[Span]:
            return person_spans(text, pipeline)

        recognize("Startup check for Alex Morgan.")
        return recognize
    except Exception:
        raise RuntimeError(
            f"Hybrid detection requires a usable spaCy {SPACY_VERSION} and {MODEL} {MODEL_VERSION} installation. "
            "Install evaluation/requirements-ner.txt in the gateway environment."
        ) from None
