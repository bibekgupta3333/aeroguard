"""Audit dataset integrity and human review before starting a training run."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

# ---------- pure functions ----------


def strict_json(text: str) -> object:
    def unique_object(pairs: list[tuple[str, object]]) -> dict:
        result: dict = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result

    def reject_constant(value: str) -> None:
        raise ValueError(f"Non-finite JSON constant: {value}")

    def finite_float(value: str) -> float:
        result = float(value)
        if not math.isfinite(result):
            raise ValueError(f"Non-finite JSON number: {value}")
        return result

    return json.loads(
        text,
        object_pairs_hook=unique_object,
        parse_constant=reject_constant,
        parse_float=finite_float,
    )


def exact_json(first: object, second: object) -> bool:
    return json.dumps(first, sort_keys=True, allow_nan=False) == json.dumps(
        second, sort_keys=True, allow_nan=False
    )


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def valid_review_identity(row: dict) -> bool:
    """Require an attributed, timezone-aware human review record."""
    try:
        timestamp = datetime.fromisoformat(row.get("reviewed_at", ""))
        reviewer = row.get("reviewed_by")
        return (
            isinstance(reviewer, str)
            and bool(reviewer.strip())
            and timestamp.utcoffset() is not None
        )
    except (TypeError, ValueError):
        return False


@dataclass(frozen=True)
class AuditReport:
    counts: dict[str, int]
    families: dict[str, list[str]]
    dataset_sha256: dict[str, str]
    review_sha256: str
    sampled: int
    approved: int
    ready: bool
    issues: tuple[str, ...]


class DatasetAuditor:
    def __init__(self, dataset_dir: Path, review_path: Path) -> None:
        self.dataset_dir = dataset_dir
        self.review_path = review_path

    def audit(self) -> AuditReport:
        examples: dict[tuple[str, str], dict] = {}
        families: dict[str, set[str]] = {}
        counts: dict[str, int] = {}
        digests: dict[str, str] = {}
        prompts: set[str] = set()
        identities: set[str] = set()
        for split in ("train", "valid"):
            path = self.dataset_dir / f"{split}.jsonl"
            rows = [strict_json(line) for line in path.read_text().splitlines()]
            if not rows:
                raise ValueError(f"Empty {split} split")
            counts[split] = len(rows)
            digests[split] = file_digest(path)
            families[split] = set()
            for row in rows:
                identifier = row["example_id"]
                messages = row["messages"]
                if [m["role"] for m in messages] != ["system", "user", "assistant"]:
                    raise ValueError(f"Invalid conversation: {identifier}")
                if identifier in identities or messages[1]["content"] in prompts:
                    raise ValueError(f"Duplicate example or prompt: {identifier}")
                if not isinstance(strict_json(messages[2]["content"]), dict):
                    raise ValueError(f"Assistant label must be a JSON object: {identifier}")
                identities.add(identifier)
                prompts.add(messages[1]["content"])
                families[split].add(row["family"])
                examples[split, identifier] = row
        if families["train"] & families["valid"]:
            raise ValueError("Scenario families overlap across train and valid")

        review = strict_json(self.review_path.read_text())
        seen: set[tuple[str, str]] = set()
        sampled_families: Counter = Counter()
        approved = 0
        issues: list[str] = []
        for row in review:
            key = row["split"], row["example_id"]
            if key in seen or key not in examples:
                raise ValueError(f"Duplicate or unknown review example: {key}")
            seen.add(key)
            original = examples[key]
            system, user, assistant = original["messages"]
            if (
                row["family"] != original["family"]
                or row["instructions"] != system["content"]
                or not exact_json(row["request"], strict_json(user["content"]))
                or not exact_json(row["oracle_proposal"], strict_json(assistant["content"]))
            ):
                raise ValueError(f"Review packet differs from dataset: {key}")
            sampled_families[row["family"]] += 1
            if row.get("dataset_sha256") != digests:
                raise ValueError(f"Review does not bind current complete dataset: {key}")
            if row.get("review_status") == "approved" and valid_review_identity(row):
                approved += 1
            else:
                issues.append(f"{key[1]}: needs approved human review with reviewed_by/reviewed_at")
        sizes = Counter(row["family"] for row in examples.values())
        for family, size in sorted(sizes.items()):
            required = math.ceil(size / 5)
            if sampled_families[family] < required:
                issues.append(f"{family}: requires {required} reviewed sample rows")
        return AuditReport(
            counts,
            {split: sorted(names) for split, names in families.items()},
            digests,
            file_digest(self.review_path),
            len(review),
            approved,
            not issues,
            tuple(issues),
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    training_dir = Path(__file__).resolve().parent
    parser.add_argument("--dataset-dir", type=Path, default=training_dir / "sft")
    parser.add_argument("--review", type=Path, default=training_dir / "review_sample.json")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--require-reviewed", action="store_true")
    args = parser.parse_args()
    try:
        report = DatasetAuditor(args.dataset_dir, args.review).audit()
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.exit(1, f"Dataset preflight failed: {exc}\n")
    payload = json.dumps(asdict(report), indent=2) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8") as output:
            output.write(payload)
    print(payload, end="")
    if args.require_reviewed and not report.ready:
        parser.exit(1, "Training blocked: human label review is incomplete.\n")


if __name__ == "__main__":
    main()
