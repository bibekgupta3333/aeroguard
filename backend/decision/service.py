from __future__ import annotations

from pathlib import Path
from typing import Literal

from .fallback import FallbackPolicy
from .llm import Decider, OllamaDecider, OpenRouterDecider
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
    provider: Literal["ollama", "openrouter"] = "ollama",
    model: str | None = None,
    base_url: str | None = None,
    api_key: str = "",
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
        prompt_builder = PromptBuilder(retriever)
        if provider == "openrouter":
            decider = OpenRouterDecider(
                prompt_builder,
                api_key=api_key,
                model=model or "google/gemini-2.5-flash-lite",
                base_url=base_url or "https://openrouter.ai/api/v1",
            )
        elif provider == "ollama":
            decider = OllamaDecider(
                prompt_builder,
                model=model or "gemma3:1b",
                base_url=base_url or "http://127.0.0.1:11434",
            )
        else:
            raise ValueError(f"unsupported llm provider: {provider}")
    else:
        raise ValueError(f"unsupported decision mode: {mode}")
    return DecisionService(decider, Validator(), fallback)
