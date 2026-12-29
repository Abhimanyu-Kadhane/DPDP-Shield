"""Render one split from explicitly annotated customer-support messages."""

import argparse
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPLITS = {"development": "dev", "heldout": "heldout"}
LANGUAGES = ("en", "hinglish")
KINDS = ("single", "multi", "clean", "challenge")
CATEGORIES = ("EMAIL", "MOBILE", "PAN", "AADHAAR", "UPI", "BANK_ACCOUNT", "PERSON", "ADDRESS")

# Recognize the authoring syntax only. Text outside a marker is always literal.
MARKER = re.compile(r"(\{\{[^{}]*\}\})")


@dataclass(frozen=True)
class Message:
    id: str
    family: str
    language: str
    kind: str
    segments: list[tuple[str | None, str]]


def parse_segments(body: str, location: str) -> list[tuple[str | None, str]]:
    segments = []
    for index, part in enumerate(MARKER.split(body)):
        if index % 2 == 0:
            if "{{" in part or "}}" in part:
                raise ValueError(f"{location}: malformed annotation marker")
            segments.append((None, part))
            continue

        category, separator, value = part[2:-2].partition("|")
        if category not in CATEGORIES or not separator or not value or value != value.strip():
            raise ValueError(f"{location}: invalid annotation category or value")
        segments.append((category, value))
    return segments


def authored_messages(split: str) -> Iterator[Message]:
    path = ROOT / "source" / f"{split}.txt"
    families = set()
    family = kind = None
    count = 0
    has_messages = False
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        location = f"{path.name}:{number}"
        if not line.strip():
            continue
        if line.startswith("#"):
            if family is not None and not has_messages:
                raise ValueError(f"{location}: preceding family has no messages")
            header = line.split()
            if len(header) != 3 or header[0] != "#":
                raise ValueError(f"{location}: expected '# family kind'")
            _, family, kind = header
            if not re.fullmatch(r"[a-z][a-z0-9_]*", family) or family in families or kind not in KINDS:
                raise ValueError(f"{location}: invalid or repeated family header")
            families.add(family)
            has_messages = False
            continue

        language, _, body = line.partition(" ")
        if family is None or language not in LANGUAGES or not body.strip():
            raise ValueError(f"{location}: expected a family and a language-prefixed message")
        count += 1
        has_messages = True
        segments = parse_segments(body, location)
        yield Message(f"{SPLITS[split]}_{count:03d}", family, language, kind, segments)

    if not has_messages:
        raise ValueError(f"{path.name}: final family has no messages or file is empty")


def render(message: Message) -> dict:
    parts = []
    entities = []
    cursor = 0
    for category, value in message.segments:
        end = cursor + len(value)
        if category is not None:
            entities.append({"category": category, "start": cursor, "end": end})
        parts.append(value)
        cursor = end
    return {
        "id": message.id,
        "family": message.family,
        "language": message.language,
        "kind": message.kind,
        "text": "".join(parts),
        "entities": entities,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=SPLITS, default="development")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()

    path = args.output_dir / f"{args.split}.jsonl"
    try:
        lines = [
            json.dumps(render(message), ensure_ascii=False, separators=(",", ":"))
            for message in authored_messages(args.split)
        ]
        args.output_dir.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as output:
            output.write(("\n".join(lines) + "\n").encode("utf-8"))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Dataset build failed: {error}\n")
    print(f"Wrote {len(lines)} messages to {path}")


if __name__ == "__main__":
    main()
