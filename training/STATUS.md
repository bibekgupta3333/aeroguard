# Fine-tuning execution status

Author: bibekgupta3333@gmail.com  
Updated: 2026-11-29

**Prepared; awaiting human label review. No custom adapter has been trained.**

## Verified locally

- Installed MLX-LM 0.32.2, MLX 0.32.5 and Transformers 5.24.1 in the ignored `training/artifacts/venv`.
- Downloaded `mlx-community/gemma-3-1b-it-4bit`, a conversion of Google's Gemma 3 1B instruction model, at revision `2d44e83dc9e80843d22fb941d3d699a0b1351aa6`. This is the prepared base, not an AeroGuard-trained model.
- Loaded the base on the Mac GPU and ran a text-generation smoke test.
- Applied its chat tokenizer to all 300 examples: 382–730 tokens; none exceed the 2048-token training budget.
- Audited 225 training and 75 validation examples: unique IDs/prompts and disjoint scenario families. The review sample has 60 entries, all pending.
- Installed llama.cpp conversion dependencies in a separate ignored `training/artifacts/gguf-venv`; converter help executes successfully. Converter revision: `9a278b02b83d476d7c9758c8c91e32392f896e66`.
- Confirmed training fails before accessing model weights or creating a run when review is pending. Export rejects incomplete runs.

## Base Ollama decision benchmark

Executed all 75 saved validation examples through the installed `gemma3:1b`, temperature 0, JSON format, 200 generated-token cap and 3-second wall deadline. Candidate-specific schema restrictions were disabled for this diagnostic. Every attempt is scored, including malformed answers.

| Measure                        | Observed result               |
| ------------------------------ | ----------------------------- |
| Attempted cases                | 75 across 3 held-out families |
| Strict decision + plan matches | 0 / 75                        |
| Invalid proposal responses     | 75 / 75                       |
| Deadline misses                | 0 / 75                        |
| HTTP failures                  | 0 / 75                        |
| Median response time           | 1,480 ms                      |
| p95 response time              | 1,641 ms                      |

Inspected responses echoed the input and exhausted the token budget before producing a complete proposal. This is an observed baseline under the diagnostic configuration, not a measure of the guarded simulator's recovery success. The application's output schema supplies stronger constraints. Model/parser formatting and reasoning both need evaluation after tuning.

Raw local evidence: `training/artifacts/base-eval/ollama-validation.json`. The report includes per-case responses and per-family scores. The earlier failed attempt to obtain MLX test loss required an adapter path, so no MLX validation-loss result is claimed.

## Verification

`make check` passed: Ruff, Black, Prettier and **175 tests passed, 2 skipped**.
Training-specific tests cover review binding, input mutations, incomplete exports and mocked evaluator failures.
Shell syntax and embedded Python syntax checks also pass. No actual LoRA update, fusion or trained-model import has run.

## Required next steps

1. A human reviews `training/review_sample.json`, records approval or corrections, reviewer identity, and a timezone-aware review date for each sampled entry. Corrected examples need a matching reviewed packet.
2. Run the preflight and training commands in [README.md](README.md). The launcher copies reviewed inputs, checks their token lengths and records training logs/checkpoints. Only a successful run writes `completed.json`.
3. Fuse and convert the completed adapter using the verified converter environment; import as `aeroguard-gemma3:1b`.
4. Compare base/adapted answers using the held-out evaluator, then run the existing guarded simulator evaluation in `llm_lora` mode. Publish errors and fallback attribution before claiming improvement.
5. Enable the app's `AEROGUARD_LORA_MODEL` setting after those checks. Model weights, adapters, environments and raw training logs stay out of Git.

The repository's `AGENTS.md` requires labels from “the rule oracle plus human review.” No review approval has been invented or recorded by an agent.
