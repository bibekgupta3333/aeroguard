# AeroGuard

_Simulation research prototype_

**If the only pilot becomes unresponsive, how could a simulated eVTOL recover?**

The project’s processed FAA dataset contains 1,134 reports. It classifies 581 as “In Route.”

---

## The model proposes. The simulator flies.

_Simulation research prototype_

- The planner supplies candidate routes, ETAs, and projected arrival energy.
- `gemma3:1b` via local Ollama uses notices and retrieved procedures to select a supplied plan ID or defer on recovery requests.
- A deterministic validator checks the latest state. Rejection, deferral, or a missed deadline invokes fallback. The simulator keeps ticking during the 3 s wall-clock decision window.

---

## Live map · Recovery and pilot authority

_Simulation research prototype_

- **S1.** Pilot unresponsive, A closed, B confirmed ready. Follow `recovery_B` from proposal and evidence through validation, route activation, and simulated landing.
- **S3.** ATC contact lost, pilot responsive. Follow the lost-comms policy and keep the existing route.

---

## When conditions change

_Simulation research prototype_

- **S4.** B closes mid-recovery. A new notice confirms C ready, and the simulator can reroute to C after validation.
- **S2.** B and C remain unknown. The decision defers, and fallback loiters and squawks `7700` in simulation.
- **S5.** C is confirmed ready but fails the energy check. B meets the 20% projected arrival reserve.

---

## What we measure

_Simulation research prototype_

- Compare `rules` and `llm` (`gemma3:1b` + retrieval) on the same five scenario seeds.
- Track correct decisions, unnecessary takeovers, unsupported assumptions, rejections, deadline misses, safe landings, and median latency.
- Show recorded results with run counts. Report fallback outcomes alongside model proposals. LoRA is future work.
