"""Sample one fifth of the generated examples for WBS 1.6 human review."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from random import Random

from backend.decision.schemas import Proposal
from training.gen_sft import DATASET_DIR, DEFAULT_SEED, Example, Split
from training.preflight import file_digest


@dataclass(frozen=True)
class ReviewRow:
    split: Split
    example: Example
    dataset_sha256: dict[str, str]

    def as_dict(self) -> dict[str, object]:
        messages = self.example["messages"]
        return {
            "example_id": self.example["example_id"],
            "split": self.split,
            "dataset_sha256": dict(self.dataset_sha256),
            "family": self.example["family"],
            "instructions": messages[0]["content"],
            "request": json.loads(messages[1]["content"]),
            "oracle_proposal": Proposal.parse(messages[2]["content"]).model_dump(mode="json"),
            "review_status": "pending",
            "review_notes": "",
        }


def sample(dataset_dir: Path, seed: int) -> list[ReviewRow]:
    digests = {split: file_digest(dataset_dir / f"{split}.jsonl") for split in ("train", "valid")}
    groups: dict[str, list[ReviewRow]] = defaultdict(list)
    ids: set[str] = set()
    split_names: tuple[Split, Split] = ("train", "valid")
    for split in split_names:
        with (dataset_dir / f"{split}.jsonl").open(encoding="utf-8") as source:
            for line in source:
                example: Example = json.loads(line)
                example_id = example["example_id"]
                if example_id in ids:
                    raise ValueError(f"Duplicate example ID: {example_id}")
                ids.add(example_id)
                family = groups[example["family"]]
                if family and family[0].split != split:
                    raise ValueError(f"Family appears in both splits: {example['family']}")
                family.append(ReviewRow(split, example, digests))
    random = Random(seed)
    return [
        row
        for _, family in sorted(groups.items())
        for row in random.sample(
            sorted(family, key=lambda row: row.example["example_id"]), k=(len(family) + 4) // 5
        )
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", type=Path, default=DATASET_DIR)
    parser.add_argument("--output", type=Path, default=DATASET_DIR.parent / "review_sample.json")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    args = parser.parse_args()
    review = [row.as_dict() for row in sample(args.dataset_dir, args.seed)]
    # Existing files may contain review notes.
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(review, output, indent=2, ensure_ascii=False)
        output.write("\n")
    print(f"{args.output}: {len(review)} examples pending human review")


if __name__ == "__main__":
    main()
