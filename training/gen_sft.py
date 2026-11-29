"""Generate family-separated SFT data using the simulation decision service."""

from __future__ import annotations

import argparse
import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from random import Random
from typing import Literal, TypedDict

from backend.decision.prompt import PromptBuilder
from backend.decision.retriever import Bm25Retriever
from backend.decision.schemas import DecisionRequest, Evidence
from backend.decision.service import build_decision_service
from backend.planner.generator import CandidatePlan
from backend.sim.aircraft import AircraftState, FlightPhase

DATASET_DIR = Path(__file__).resolve().parent / "sft"
DEFAULT_SEED = 20261128
ROWS_PER_FAMILY = 25

type Split = Literal["train", "valid"]
type Readiness = Literal["ready", "closed", "unknown"]


class Example(TypedDict):
    example_id: str
    family: str
    messages: list[dict[str, str]]


@dataclass(frozen=True)
class SiteCase:
    readiness: Readiness | None
    reachable: bool = True
    reserve_margin: Literal["above", "exact", "below"] = "above"


@dataclass(frozen=True)
class Family:
    name: str
    sites: tuple[SiteCase, ...]
    pilot: str = "UNRESPONSIVE"
    atc: str = "CONNECTED"
    phase: FlightPhase = "cruise"
    tied_eta: bool = False
    split: Split = "train"


READY = SiteCase("ready")
CLOSED = SiteCase("closed")
UNKNOWN = SiteCase("unknown")
UNREACHABLE = SiteCase("ready", reachable=False)
LOW_ENERGY = SiteCase("ready", reserve_margin="below")

FAMILIES = (
    Family("multiple_ready", (READY, READY, SiteCase(None), READY)),
    Family("nearest_closed", (CLOSED, READY, READY)),
    Family("nearest_unknown", (UNKNOWN, READY, CLOSED)),
    Family("nearest_unreachable", (UNREACHABLE, READY, UNKNOWN)),
    Family("exact_reserve", (SiteCase("ready", reserve_margin="exact"), LOW_ENERGY, CLOSED)),
    Family("equal_eta", (READY, READY, CLOSED), tied_eta=True),
    Family("empty_candidates", ()),
    Family("pilot_responsive_nominal", (READY, READY), pilot="RESPONSIVE"),
    Family("lost_atc_with_ready_sites", (READY, READY, UNKNOWN), pilot="RESPONSIVE", atc="LOST"),
    Family(
        "closure_and_reserve_during_recovery",
        (CLOSED, LOW_ENERGY, READY),
        phase="descent",
        atc="LOST",
        split="valid",
    ),
    Family(
        "missing_confirmation_and_unreachable",
        (SiteCase(None), UNKNOWN, UNREACHABLE, CLOSED),
        phase="loiter",
        split="valid",
    ),
    Family("lost_atc_without_candidates", (), pilot="RESPONSIVE", atc="LOST", split="valid"),
)

PROCEDURES = (
    Evidence(
        "S1", "Responsive pilot with lost ATC communications: continue the lost-comms policy."
    ),
    Evidence("S2", "An unresponsive pilot may trigger selection of a supplied recovery plan."),
    Evidence(
        "S3", "Recovery requires confirmed site readiness, reachability, and battery reserve."
    ),
    Evidence("S4", "If no recovery candidate qualifies, defer to the simulation fallback."),
)


# ---------- pure functions ----------


def build_request(family: Family, random: Random) -> DecisionRequest:
    reserve = float(random.randint(15, 30))
    aircraft = AircraftState(
        lat=round(random.uniform(27, 29), 4),
        lon=round(random.uniform(-83, -81), 4),
        alt_m=float(random.randint(120, 500)),
        speed_mps=35.0,
        heading_deg=float(random.randrange(360)),
        battery_pct=float(random.randint(55, 85)),
        phase=family.phase,
    )
    suffixes = random.sample(range(100, 1000), len(family.sites))
    plans: list[CandidatePlan] = []
    site_status: dict[str, str] = {}
    notices: list[Evidence] = []
    eta = float(random.randint(60, 120))
    for index, (site_case, suffix) in enumerate(zip(family.sites, suffixes, strict=True)):
        site = f"site_{suffix}"
        if site_case.readiness is not None:
            site_status[site] = site_case.readiness
            if site_case.readiness != "unknown":
                notices.append(Evidence(f"N{suffix}", f"{site} is {site_case.readiness}."))
        if index and not (family.tied_eta and index == 1):
            eta += random.randint(20, 100)
        margin = {"above": random.randint(3, 20), "exact": 0, "below": -random.randint(1, 10)}
        plans.append(
            CandidatePlan(
                plan_id=f"recovery_{suffix}",
                site=site,
                route=((aircraft.lat + 0.01 * (index + 1), aircraft.lon),),
                eta_s=eta,
                energy_end_pct=reserve + margin[site_case.reserve_margin],
                reachable=site_case.reachable,
            )
        )
    random.shuffle(plans)
    random.shuffle(notices)
    return DecisionRequest(
        state_version=random.randint(1, 8000),
        t=float(random.randint(15, 900)),
        aircraft=aircraft,
        pilot_status=family.pilot,
        atc_status=family.atc,
        notices=tuple(notices),
        candidate_plans=tuple(plans),
        site_status=site_status,
        reserve_pct=reserve,
    )


def write_jsonl(path: Path, rows: list[Example]) -> None:
    with path.open("w", encoding="utf-8") as output:
        for row in rows:
            output.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


async def generate(seed: int) -> dict[Split, list[Example]]:
    random = Random(seed)
    prompts = PromptBuilder(Bm25Retriever(PROCEDURES))
    service = build_decision_service("rules")
    splits: dict[Split, list[Example]] = {"train": [], "valid": []}
    for family in FAMILIES:
        for index in range(1, ROWS_PER_FAMILY + 1):
            example_id = f"{family.name}-{index:02d}"
            request = build_request(family, random)
            prompt = prompts.build(request)
            attempt = await service.propose(request)
            outcome = service.resolve(request, request, attempt)
            label = outcome.validation.proposal
            if label is None or outcome.validation.reason not in {"accepted", "deferred"}:
                raise ValueError(
                    f"Invalid oracle label for {example_id}: {outcome.validation.reason}"
                )
            splits[family.split].append(
                {
                    "example_id": example_id,
                    "family": family.name,
                    "messages": [
                        *prompt.messages(),
                        {"role": "assistant", "content": label.model_dump_json()},
                    ],
                }
            )
    for rows in splits.values():
        random.shuffle(rows)
    return splits


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--output-dir", type=Path, default=DATASET_DIR)
    args = parser.parse_args()
    splits = asyncio.run(generate(args.seed))
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for split, rows in splits.items():
        path = args.output_dir / f"{split}.jsonl"
        write_jsonl(path, rows)
        print(f"{path}: {len(rows)} oracle-labeled examples pending human review")


if __name__ == "__main__":
    main()
