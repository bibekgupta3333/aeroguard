"""Evaluate saved validation prompts: python -m training.evaluate_ollama --models MODEL ..."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Any

import httpx

from backend.decision.schemas import DecisionRequest, Evidence, Proposal
from backend.planner.generator import CandidatePlan
from backend.sim.aircraft import AircraftState

# ---------- pure functions ----------


def reconstruct_request(payload: dict[str, Any]) -> DecisionRequest:
    """Restore model-visible facts; route and velocity are absent from saved prompts."""
    candidates = payload["candidate_plans"]
    return DecisionRequest(
        state_version=payload["state_version"],
        t=payload["t"],
        aircraft=AircraftState(**({"speed_mps": 35.0, "heading_deg": 0.0} | payload["aircraft"])),
        pilot_status=payload["pilot_status"],
        atc_status=payload["atc_status"],
        notices=tuple(Evidence(**notice) for notice in payload["notices"]),
        candidate_plans=tuple(
            CandidatePlan(
                plan["plan_id"],
                plan["site"],
                (),
                plan["eta_s"],
                plan["energy_end_pct"],
                plan["reachable"],
            )
            for plan in candidates
        ),
        site_status={plan["site"]: plan.get("site_status", "UNKNOWN") for plan in candidates},
        reserve_pct=payload["reserve_pct"],
    )


def score_proposal(
    proposal: Proposal | None,
    expected: Proposal,
    request: DecisionRequest,
    procedures: tuple[Evidence, ...],
) -> dict[str, bool]:
    """Measure answer equality independently of version echo and citation membership."""
    known_ids = {item.id for item in (*request.notices, *procedures)}
    decision_correct = proposal is not None and proposal.decision == expected.decision
    plan_correct = proposal is not None and proposal.plan_id == expected.plan_id
    return {
        "decision_correct": decision_correct,
        "plan_correct": plan_correct,
        "decision_plan_correct": decision_correct and plan_correct,
        "state_version_valid": proposal is not None
        and proposal.state_version == request.state_version,
        "evidence_valid": proposal is not None and set(proposal.evidence_ids) <= known_ids,
    }


def summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Use every attempt for rates and nearest-rank p95, including failed attempts."""
    attempted = len(rows)
    metrics = (
        "decision_correct",
        "plan_correct",
        "decision_plan_correct",
        "state_version_valid",
        "evidence_valid",
        "malformed",
        "deadline_exceeded",
        "http_error",
    )
    counts = {metric: sum(bool(row[metric]) for row in rows) for metric in metrics}
    latencies = sorted(row["latency_ms"] for row in rows)
    return {
        "attempted": attempted,
        "counts": counts,
        "rates": {key: value / attempted if attempted else 0.0 for key, value in counts.items()},
        "latency_ms": {
            "median": median(latencies) if latencies else None,
            "p95": latencies[math.ceil(0.95 * attempted) - 1] if latencies else None,
        },
    }


def positive_int(value: str) -> int:
    result = int(value)
    if result <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return result


def positive_float(value: str) -> float:
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise argparse.ArgumentTypeError("must be finite and positive")
    return result


@dataclass(frozen=True)
class EvaluationExample:
    example_id: str
    family: str
    messages: tuple[dict[str, str], ...]
    request: DecisionRequest
    procedures: tuple[Evidence, ...]
    expected: Proposal


class ValidationDataset:
    def __init__(self, directory: Path) -> None:
        self._path = directory / "valid.jsonl"

    def load(self, limit: int | None = None) -> tuple[EvaluationExample, ...]:
        if limit is not None and limit <= 0:
            raise ValueError("limit must be positive")
        examples = []
        with self._path.open(encoding="utf-8") as source:
            for line_number, line in enumerate(source, 1):
                try:
                    row = json.loads(line)
                    system, user, assistant = row["messages"]
                    if [message["role"] for message in (system, user, assistant)] != [
                        "system",
                        "user",
                        "assistant",
                    ]:
                        raise ValueError("expected system, user, assistant messages")
                    payload = json.loads(user["content"])
                    examples.append(
                        EvaluationExample(
                            example_id=row["example_id"],
                            family=row["family"],
                            messages=(system, user),
                            request=reconstruct_request(payload),
                            procedures=tuple(Evidence(**item) for item in payload["procedures"]),
                            expected=Proposal.parse(assistant["content"]),
                        )
                    )
                except (KeyError, TypeError, ValueError, RecursionError) as error:
                    raise ValueError(
                        f"{self._path}:{line_number}: invalid validation row"
                    ) from error
                if limit is not None and len(examples) >= limit:
                    break
        if not examples:
            raise ValueError("validation dataset is empty")
        return tuple(examples)


class OllamaEvaluator:
    """Offline answer scoring only; no fallback, simulation execution, or schema steering."""

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:11434",
        deadline_s: float = 3.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not math.isfinite(deadline_s) or deadline_s <= 0:
            raise ValueError("deadline_s must be finite and positive")
        self._url = f"{base_url.rstrip('/')}/api/chat"
        self._deadline_s = deadline_s
        self._transport = transport

    async def evaluate(
        self, models: list[str], examples: tuple[EvaluationExample, ...]
    ) -> dict[str, Any]:
        if (
            not models
            or any(not model.strip() for model in models)
            or len(set(models)) != len(models)
        ):
            raise ValueError("models must be nonempty and unique")
        results = {}
        async with httpx.AsyncClient(
            transport=self._transport, trust_env=False, timeout=None
        ) as client:
            for model in models:
                rows = [await self._attempt(client, model, example) for example in examples]
                results[model] = {
                    **summarize_rows(rows),
                    "per_family": {
                        family: summarize_rows([row for row in rows if row["family"] == family])
                        for family in sorted({row["family"] for row in rows})
                    },
                    "rows": rows,
                }
        return {
            "split": "valid",
            "base_url": self._url.removesuffix("/api/chat"),
            "deadline_s": self._deadline_s,
            "format": "json",
            "options": {"temperature": 0, "num_predict": 200},
            "models": results,
        }

    async def _attempt(
        self, client: httpx.AsyncClient, model: str, example: EvaluationExample
    ) -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        started = loop.time()
        deadline = started + self._deadline_s
        raw = None
        proposal = None
        error = None
        try:
            async with asyncio.timeout_at(deadline):
                response = await client.post(
                    self._url,
                    json={
                        "model": model,
                        "messages": list(example.messages),
                        "format": "json",
                        "stream": False,
                        "options": {"temperature": 0, "num_predict": 200},
                    },
                )
                response.raise_for_status()
                raw = response.json()["message"]["content"]
                if not isinstance(raw, str):
                    raise ValueError("message content must be text")
                proposal = Proposal.parse(raw)
        except (TimeoutError, httpx.TimeoutException):
            error = "deadline_exceeded"
        except httpx.HTTPError:
            error = "http_error"
        except (KeyError, TypeError, ValueError, RecursionError):
            error = "malformed"
        finished = loop.time()
        # Also reject synchronous decoding/transport work that ran past the wall deadline.
        if finished >= deadline:
            error = "deadline_exceeded"
        if error is not None:
            proposal = None
        return {
            "example_id": example.example_id,
            "family": example.family,
            "expected": example.expected.model_dump(mode="json"),
            "proposal": proposal.model_dump(mode="json") if proposal is not None else None,
            "raw_response": raw,
            "latency_ms": (finished - started) * 1000,
            "error": error,
            **{kind: error == kind for kind in ("malformed", "deadline_exceeded", "http_error")},
            **score_proposal(proposal, example.expected, example.request, example.procedures),
        }


def build_evaluator(
    *, base_url: str, deadline_s: float, transport: httpx.AsyncBaseTransport | None = None
) -> OllamaEvaluator:
    return OllamaEvaluator(base_url=base_url, deadline_s=deadline_s, transport=transport)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--dataset-dir", type=Path, default=Path(__file__).parent / "sft")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--base-url", default="http://127.0.0.1:11434")
    parser.add_argument("--deadline-s", type=positive_float, default=3.0)
    parser.add_argument("--limit", type=positive_int)
    args = parser.parse_args(argv)
    if args.output is not None and (args.output.exists() or args.output.is_symlink()):
        parser.error(f"output already exists: {args.output}")
    try:
        examples = ValidationDataset(args.dataset_dir).load(args.limit)
        evaluator = build_evaluator(base_url=args.base_url, deadline_s=args.deadline_s)
        report = asyncio.run(evaluator.evaluate(args.models, examples))
        serialized = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        if args.output is None:
            print(serialized, end="")
        else:
            # Exclusive creation also protects against a file appearing during evaluation.
            with args.output.open("x", encoding="utf-8") as destination:
                destination.write(serialized)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
