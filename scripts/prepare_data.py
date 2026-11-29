"""Turn raw downloads into the three inputs AeroGuard needs.

Outputs (data/processed/):
  ntsb_emergency_cases.csv  - real cases tagged by category -> scenario design seeds
  faa_incap_stats.json      - phase / diversion distributions -> scenario weights
  rag_corpus.jsonl          - deduped source passages (regs, powerplant, aero) -> retrieval KB

Note: only AeroGround *source passages* (the `input` field) are used. Its
generated answers are under Llama 3 terms and are NOT used for training.

Style: classes own I/O and orchestration (OOP); transforms are pure functions.

Run:  python scripts/prepare_data.py [--root DIR]   (after scripts/download_data.sh)
"""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]

CATEGORIES: dict[str, str] = {
    "pilot_incapacitation": r"incapacitat|unresponsive|lost consciousness|became unconscious",
    "comms_loss": r"lost communication|loss of communication|radio failure|no radio contact",
    "diversion": r"\bdiver(?:ted|sion)\b",
    "forced_landing": r"forced landing|precautionary landing|off-airport landing",
}


# ---------- pure functions (no I/O, no mutation of inputs) ----------


def combine_narrative(accp: pd.Series, cause: pd.Series) -> pd.Series:
    return (accp.fillna("") + " " + cause.fillna("")).str.strip()


def tag_categories(narr: pd.DataFrame, categories: dict[str, str]) -> pd.DataFrame:
    low = narr["text"].str.lower()
    tagged = [
        narr[low.str.contains(pat, regex=True)].assign(category=cat)
        for cat, pat in categories.items()
    ]
    return pd.concat(tagged)


def make_snippet(text: pd.Series, max_len: int = 500) -> pd.Series:
    return text.str.replace(r"\s+", " ", regex=True).str[:max_len]


def value_counts_dict(s: pd.Series, top: int | None = None) -> dict:
    vc = s.value_counts()
    return (vc.head(top) if top else vc).to_dict()


def extract_source(passage: str, fallback: str) -> str:
    m = re.match(r"\[([^\]]+)\]", passage)
    return m.group(1) if m else fallback


def dedupe_passages(
    records: Iterable[dict], min_len: int = 80, key_len: int = 200
) -> Iterator[dict]:
    seen: set[str] = set()
    for r in records:
        passage = (r.get("input") or "").strip()
        key = passage[:key_len]
        if len(passage) < min_len or key in seen:
            continue
        seen.add(key)
        yield {"passage": passage, "citation": r.get("citation", ""), "domain": r.get("domain")}


def to_corpus_rows(passages: Iterable[dict]) -> Iterator[dict]:
    for i, p in enumerate(passages):
        yield {
            "id": f"P{i:05d}",
            "source": extract_source(p["passage"], p["citation"]),
            "domain": p["domain"],
            "text": p["passage"],
        }


# ---------- OOP: processors own paths, I/O and orchestration ----------


@dataclass(frozen=True)
class DataPaths:
    root: Path = ROOT

    @property
    def raw(self) -> Path:
        return self.root / "data/raw"

    @property
    def interim(self) -> Path:
        return self.root / "data/interim"

    @property
    def processed(self) -> Path:
        return self.root / "data/processed"


class DatasetProcessor(ABC):
    """One raw source -> one processed artifact."""

    name: str = "base"

    def __init__(self, paths: DataPaths) -> None:
        self.paths = paths
        paths.processed.mkdir(parents=True, exist_ok=True)

    @abstractmethod
    def run(self) -> dict:
        """Process and write output; return a short summary."""


class NtsbCaseExtractor(DatasetProcessor):
    name = "ntsb"
    EVENT_COLS = [
        "ev_id",
        "ev_date",
        "ev_state",
        "latitude",
        "longitude",
        "apt_name",
        "ev_highest_injury",
    ]

    def run(self) -> dict:
        ev = pd.read_csv(
            self.paths.interim / "ntsb_events.csv", low_memory=False, usecols=self.EVENT_COLS
        )
        nr = pd.read_csv(
            self.paths.interim / "ntsb_narratives.csv",
            low_memory=False,
            usecols=["ev_id", "narr_accp", "narr_cause"],
        )
        nr = nr.assign(text=combine_narrative(nr["narr_accp"], nr["narr_cause"]))
        cases = (
            tag_categories(nr, CATEGORIES)
            .merge(ev, on="ev_id", how="left")
            .pipe(lambda d: d.assign(snippet=make_snippet(d["text"])))
            .drop(columns=["narr_accp", "narr_cause", "text"])
        )
        cases.to_csv(self.paths.processed / "ntsb_emergency_cases.csv", index=False)
        return {"categories": value_counts_dict(cases["category"])}


class FaaStatsBuilder(DatasetProcessor):
    name = "faa"

    def run(self) -> dict:
        d = pd.read_excel(self.paths.raw / "faa_incap/pilot_incapacitation.xlsx")
        stats = {
            "n_cases": int(len(d)),
            "flight_phase": value_counts_dict(d["FLIGHT_PHASE"], top=10),
            "diversion": value_counts_dict(d["DIVERSION_OCCURED"]),
            "incap_type": value_counts_dict(d["INCAP"]),
            "accident_occurred": value_counts_dict(d["ACCIDENT_OCCURED"]),
        }
        out = self.paths.processed / "faa_incap_stats.json"
        out.write_text(json.dumps(stats, indent=2, default=int))
        return {"flight_phase": stats["flight_phase"]}


class RagCorpusBuilder(DatasetProcessor):
    name = "rag"

    def run(self) -> dict:
        src = self.paths.raw / "aeroground/train.jsonl"
        dst = self.paths.processed / "rag_corpus.jsonl"
        n = 0
        with open(src) as f, open(dst, "w") as out:
            records = (json.loads(line) for line in f)
            for row in to_corpus_rows(dedupe_passages(records)):
                out.write(json.dumps(row) + "\n")
                n += 1
        return {"passages": n}


class DataPipeline:
    def __init__(self, processors: list[DatasetProcessor]) -> None:
        self.processors = processors

    def run(self) -> dict[str, dict]:
        results = {}
        for p in self.processors:
            results[p.name] = p.run()
            print(f"{p.name}: {results[p.name]}")
        return results


def build_pipeline(paths: DataPaths | None = None) -> DataPipeline:
    paths = paths or DataPaths()
    return DataPipeline([NtsbCaseExtractor(paths), FaaStatsBuilder(paths), RagCorpusBuilder(paths)])


def parse_root(argv: list[str] | None = None) -> Path:
    import argparse

    ap = argparse.ArgumentParser(description="Prepare AeroGuard processed datasets.")
    ap.add_argument("--root", type=Path, default=ROOT, help="project root containing data/")
    return ap.parse_args(argv).root.resolve()


if __name__ == "__main__":
    build_pipeline(DataPaths(root=parse_root())).run()
