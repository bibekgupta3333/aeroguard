from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from math import log1p
from pathlib import Path
from typing import Protocol

import yaml

from .schemas import Evidence

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


# ---------- pure functions ----------


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class Retriever(Protocol):
    def retrieve(self, query: str, *, k: int = 4) -> tuple[Evidence, ...]: ...


class Bm25Retriever:
    def __init__(self, passages: Iterable[Evidence]) -> None:
        self._passages = tuple(passages)
        if len({item.id for item in self._passages}) != len(self._passages):
            raise ValueError("retrieval evidence IDs must be unique")

        postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        lengths = []
        for index, item in enumerate(self._passages):
            tokens = tokenize(item.text)
            lengths.append(len(tokens))
            for term, frequency in Counter(tokens).items():
                postings[term].append((index, frequency))

        size = len(lengths)
        mean_length = (sum(lengths) / size if size else 0) or 1
        self._weights = {}
        for term, matches in postings.items():
            idf = log1p((size - len(matches) + 0.5) / (len(matches) + 0.5))
            self._weights[term] = tuple(
                (
                    index,
                    idf * 2.2 * frequency / (frequency + 1.2 * (0.25 + 0.75 * length_ratio)),
                )
                for index, frequency in matches
                for length_ratio in (lengths[index] / mean_length,)
            )

    @classmethod
    def from_files(
        cls,
        corpus_path: Path = DATA_DIR / "processed" / "rag_corpus.jsonl",
        policy_path: Path = DATA_DIR / "scenarios" / "policies.yaml",
    ) -> Bm25Retriever:
        policies = yaml.safe_load(policy_path.read_text(encoding="utf-8"))["policies"]
        passages = [Evidence(row["id"], row["text"]) for row in policies]
        if corpus_path.exists():
            with corpus_path.open(encoding="utf-8") as corpus:
                for line in corpus:
                    if line.strip():
                        row = json.loads(line)
                        passages.append(Evidence(row["id"], row["text"]))
        return cls(passages)

    def retrieve(self, query: str, *, k: int = 4) -> tuple[Evidence, ...]:
        scores: dict[int, float] = defaultdict(float)
        for term in dict.fromkeys(tokenize(query)):
            for index, weight in self._weights.get(term, ()):
                scores[index] += weight

        ranked = sorted(scores, key=lambda index: (-scores[index], index))
        return tuple(self._passages[index] for index in ranked[: max(0, k)])
