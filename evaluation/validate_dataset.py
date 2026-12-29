"""Check the frozen JSONL against its authored annotations and report coverage."""

import argparse
import hashlib
import json
import unicodedata
from collections import Counter, defaultdict
from itertools import zip_longest
from pathlib import Path

if __package__:
    from .build_dataset import CATEGORIES, KINDS, LANGUAGES, ROOT, SPLITS, Message, authored_messages
else:
    from build_dataset import CATEGORIES, KINDS, LANGUAGES, ROOT, SPLITS, Message, authored_messages

EXPECTED_SIZE = {"development": (240, 48), "heldout": (80, 16)}
# Pinned at the Task 4.1A freeze. The builder never writes these values.
FROZEN_SHA256 = {
    "development": "49e2afab7a61807b99e7d155048ef503479ca18a166ad4ab638a2aa092b50583",
    "heldout": "3e1168f4fdbc14ad960636623e85cabd1ba46ed14697e17cb10e4304c3990ce9",
}
METADATA = ("id", "family", "language", "kind")
RECORD_FIELDS = {*METADATA, "text", "entities"}
ENTITY_FIELDS = {"category", "start", "end"}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def unique_object(pairs: list[tuple[str, object]]) -> dict:
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON object key")
    return result


def validate_record(record: object, location: str) -> None:
    require(isinstance(record, dict) and record.keys() == RECORD_FIELDS, f"{location}: invalid record fields")
    for key in (*METADATA, "text"):
        require(isinstance(record[key], str) and bool(record[key].strip()), f"{location}: invalid {key}")
    require(record["language"] in LANGUAGES, f"{location}: unknown language")
    kind = record["kind"]
    require(kind in KINDS, f"{location}: unknown kind")

    entities = record["entities"]
    require(isinstance(entities, list), f"{location}: entities must be a list")
    valid_counts = {"clean": len(entities) == 0, "single": len(entities) == 1, "multi": len(entities) >= 2}
    require(valid_counts.get(kind, True), f"{location}: annotation count disagrees with kind")

    previous_end = 0
    for entity in entities:
        require(isinstance(entity, dict) and entity.keys() == ENTITY_FIELDS, f"{location}: invalid entity fields")
        require(entity["category"] in CATEGORIES, f"{location}: unknown category")
        start, end = entity["start"], entity["end"]
        require(type(start) is int and type(end) is int, f"{location}: offsets must be integers")
        require(0 <= start < end <= len(record["text"]), f"{location}: empty or out-of-range span")
        require(bool(record["text"][start:end].strip()), f"{location}: whitespace-only span")
        require(start >= previous_end, f"{location}: span is duplicated, overlapping or out of order")
        previous_end = end


def verify_against_source(record: dict, authored: Message, location: str) -> None:
    for field in METADATA:
        require(record[field] == getattr(authored, field), f"{location}: {field} disagrees with source")

    # Walk the recorded spans and compare all gaps and slices with the source.
    text = record["text"]
    entities = iter(record["entities"])
    gap = ""
    previous_end = 0
    for category, value in authored.segments:
        if category is None:
            gap += value
            continue
        entity = next(entities, None)
        require(entity is not None and entity["category"] == category, f"{location}: category disagrees with source")
        start, end = entity["start"], entity["end"]
        require(text[previous_end:start] == gap, f"{location}: text before span disagrees with source")
        require(text[start:end] == value, f"{location}: annotated slice disagrees with source")
        gap = ""
        previous_end = end
    require(text[previous_end:] == gap, f"{location}: trailing text disagrees with source")
    require(next(entities, None) is None, f"{location}: extra annotation")


def validate_split(split: str, data_dir: Path, seen_ids: set[str], seen_texts: set[str]) -> set[str]:
    path = data_dir / f"{split}.jsonl"
    data = path.read_bytes()
    require(data.endswith(b"\n"), f"{path.name}: missing final newline")
    lines = data.decode("utf-8").removesuffix("\n").split("\n")
    languages = Counter()
    kinds = Counter()
    categories = Counter()
    category_families = defaultdict(set)
    category_language_families = defaultdict(set)
    families = set()
    clean = 0

    for number, (line, authored) in enumerate(zip_longest(lines, authored_messages(split)), 1):
        location = f"{path.name}:{number}"
        require(line is not None and authored is not None, f"{location}: record/source count mismatch")
        try:
            record = json.loads(line, object_pairs_hook=unique_object)
        except ValueError as error:
            raise ValueError(f"{location}: invalid JSON record ({error})") from error
        validate_record(record, location)
        message_id = record["id"]
        normalized = " ".join(unicodedata.normalize("NFC", record["text"]).casefold().split())
        require(message_id not in seen_ids, f"{location}: duplicate message ID")
        require(normalized not in seen_texts, f"{location}: duplicate normalized text")
        seen_ids.add(message_id)
        seen_texts.add(normalized)
        verify_against_source(record, authored, location)

        language = record["language"]
        family = record["family"]
        languages[language] += 1
        kinds[record["kind"]] += 1
        families.add(family)
        clean += not record["entities"]
        for entity in record["entities"]:
            category = entity["category"]
            categories[category, language] += 1
            category_families[category].add(family)
            category_language_families[category, language].add(family)

    expected_messages, expected_families = EXPECTED_SIZE[split]
    require(len(lines) == expected_messages, f"{split}: expected {expected_messages} messages")
    require(len(families) == expected_families, f"{split}: expected {expected_families} families")
    for category in CATEGORIES:
        for language in LANGUAGES:
            require(
                len(category_language_families[category, language]) >= 2,
                f"{split}: {category} needs at least two families in {language}",
            )

    digest = hashlib.sha256(data).hexdigest()
    require(digest == FROZEN_SHA256[split], f"{split}: frozen SHA-256 mismatch (computed {digest})")
    print(f"{split}: {len(lines)} messages, {len(families)} families, {categories.total()} entities, "
          f"{clean} messages with no entities")
    print("  Languages: " + ", ".join(f"{language}={languages[language]}" for language in LANGUAGES))
    print("  Kinds: " + ", ".join(f"{kind}={kinds[kind]}" for kind in KINDS))
    for category in CATEGORIES:
        counts = ", ".join(f"{language}={categories[category, language]}" for language in LANGUAGES)
        print(f"  {category}: {counts}, families={len(category_families[category])}")
    print(f"  SHA-256: {digest}")
    return families


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=(*SPLITS, "all"), default="development")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    args = parser.parse_args()

    seen_ids: set[str] = set()
    seen_texts: set[str] = set()
    try:
        if args.split == "all":
            development = validate_split("development", args.data_dir, seen_ids, seen_texts)
            heldout = validate_split("heldout", args.data_dir, seen_ids, seen_texts)
            require(development.isdisjoint(heldout), "development and held-out families intersect")
            print(f"Both splits valid: {len(seen_ids)} unique messages, zero shared families")
        else:
            validate_split(args.split, args.data_dir, seen_ids, seen_texts)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Dataset validation failed: {error}\n")


if __name__ == "__main__":
    main()
