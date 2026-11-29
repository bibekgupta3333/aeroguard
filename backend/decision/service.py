from __future__ import annotations

from pathlib import Path
from typing import Literal

from .fallback import FallbackPolicy
from .llm import Decider, OllamaDecider
from .prompt import PromptBuilder
from .retriever import DATA_DIR, Bm25Retriever
from .rules import RuleDecider
from .schemas import DecisionAttempt, DecisionOutcome, DecisionRequest
from .validator import Validator


class DecisionService:
    def __init__(self, decider: Decider, validator: Validator, fallback: FallbackPolicy) -> None:
        self._decider = decider
        self._validator = validator
        self._fallback = fallback

    async def propose(self, request: DecisionRequest) -> DecisionAttempt:
        """Schedule separately from simulation ticks and keep request snapshots immutable."""
        return await self._decider.decide(request)

    def resolve(
        self, request: DecisionRequest, latest: DecisionRequest, attempt: DecisionAttempt
    ) -> DecisionOutcome:
        """Check the model output and return the only choice the runner should execute."""
        validation = self._validator.validate(request, latest, attempt)
        choice = validation.choice or self._fallback.choose(latest)
        return DecisionOutcome(validation, choice)


def build_decision_service(
    mode: Literal["rules", "llm"] = "llm",
    *,
    model: str = "gemma3:1b",
    base_url: str = "http://127.0.0.1:11434",
    data_dir: Path = DATA_DIR,
) -> DecisionService:
    fallback = FallbackPolicy()
    decider: Decider
    if mode == "rules":
        decider = RuleDecider(fallback)
    elif mode == "llm":
        retriever = Bm25Retriever.from_files(
            data_dir / "processed" / "rag_corpus.jsonl", data_dir / "scenarios" / "policies.yaml"
        )
        decider = OllamaDecider(PromptBuilder(retriever), model=model, base_url=base_url)
    else:
        raise ValueError(f"unsupported decision mode: {mode}")
    return DecisionService(decider, Validator(), fallback)
