# AeroGuard training

WBS 1.5 produces 300 synthetic simulation examples in MLX chat JSONL. The nine training families
have 225 rows. Three held-out families have 75 rows. Both splits include plan selection, deferral
and lost-comms continuation. Candidate and notice order is shuffled, and the site and matching
plan suffixes are reassigned per example. The seed controls generation and ordering.

The generator uses the runtime `PromptBuilder` with a small synthetic procedure corpus and obtains
labels from `DecisionService` in rules mode. The service checks each label through its normal
validator and fallback path. Candidate metrics are synthetic decision inputs, including boundary and
disagreement cases. They are fixtures for the selection policy. The `family` and `example_id`
fields are review metadata outside the model's chat messages. No downloaded source data is required.

## Regenerate the dataset or sample

Run from the repository root with the existing Python dependencies installed.

```sh
.venv/bin/python -m training.gen_sft
.venv/bin/python -m training.sample_review --output training/review_sample_new.json
```

The delivered `review_sample.json` contains five rows per family (45 train and 15 validation).
For WBS 1.6, compare each proposal with the request. Check the pilot and ATC state, latest site
readiness, reachability, reserve, ETA and plan ID, then record a review status and any corrections
in the notes. All delivered review entries are pending. Each completed entry must have
`review_status: "approved"`, a nonempty `reviewed_by`, and a timezone-aware ISO `reviewed_at`.
These are human review records. Agents must not fill them as though a human has reviewed the packet.
The training launcher now checks coverage of at least 20% of each family, exact correspondence
between the review packet and saved examples, reviewer-bound hashes of both full splits, unique
prompts/IDs, and disjoint split families. Pending packets now contain `dataset_sha256`; this
binds unsampled rows too. Duplicate JSON keys and type mismatches are rejected.
A rejected or changed label needs correction and another human review before training. The sampler reads the saved splits and
refuses to overwrite an existing review packet.
If review calls for label corrections, apply them to a copy of the splits and point `SFT_DIR`
at that copy for training.

## Optional Gemma 3 1B LoRA and Ollama import

The existing inference tag is `gemma3:1b`. The optional workflow uses Google's instruction-tuned
`google/gemma-3-1b-it` as the LoRA base. The Ollama tag contains quantized GGUF weights, so training
requires a separate Hugging Face checkpoint. Accept the Gemma terms and authenticate if using the
Hub, or set `AEROGUARD_GEMMA_BASE` to a local copy of the same checkpoint. The resulting adapter
and the fused model are separate artifacts. [Gemma checkpoint](https://huggingface.co/google/gemma-3-1b-it) ·
[Ollama Gemma 3 tags](https://ollama.com/library/gemma3)

After the human spot-check, install the tested toolchain from `training/requirements-mlx.txt`
in an Apple silicon Python environment. The local environment is already installed under
`training/artifacts/venv`. GGUF conversion has a separate `training/artifacts/gguf-venv`
because llama.cpp and MLX require different Transformers versions.
Use the same `MLX_PYTHON` and `RUN_DIR` when training and exporting. Export also requires a
llama.cpp checkout with Gemma 3 support and its converter dependencies in `GGUF_PYTHON`.
The export script fuses to standard weights before using llama.cpp for GGUF conversion.
[MLX LoRA and fusion](https://github.com/ml-explore/mlx-lm/blob/v0.32.2/mlx_lm/LORA.md) ·
[llama.cpp converter](https://github.com/ggml-org/llama.cpp/blob/master/convert_hf_to_gguf.py)

For a fresh checkout, create the MLX environment with `.venv/bin/python -m venv
training/artifacts/venv` and install `training/requirements-mlx.txt` into that environment.
Download the pinned base with Hugging Face `snapshot_download` into the documented base directory,
or use an accessible original Google checkpoint through `AEROGUARD_GEMMA_BASE`.
For conversion, clone the official llama.cpp revision recorded in `STATUS.md`, create a separate
Python environment and install its `requirements/requirements-convert_hf_to_gguf.txt`.

```sh
export MLX_PYTHON="$PWD/training/artifacts/venv/bin/python"
export GGUF_PYTHON="$PWD/training/artifacts/gguf-venv/bin/python"
# Downloaded public MLX conversion of the same instruction-tuned base:
export AEROGUARD_GEMMA_BASE="$PWD/training/artifacts/base-gemma3-1b-4bit"
export RUN_DIR="$PWD/training/artifacts/gemma3-1b"
.venv/bin/python -m training.preflight --require-reviewed
training/train_lora.sh
training/export_ollama.sh training/artifacts/llama.cpp/convert_hf_to_gguf.py
ollama create aeroguard-gemma3:1b -f training/artifacts/gemma3-1b/ollama/Modelfile
ollama show aeroguard-gemma3:1b
```

Training enables completion-only loss and 4-bit QLoRA when the base is quantized. The launcher
copies approved inputs into a fresh run directory, refuses examples exceeding 2048 tokens,
records checksums/configuration/package versions, saves intermediate adapters and a training log,
and writes `completed.json` only after successful training. Failed or interrupted runs require
a fresh `RUN_DIR`. Export verifies completion hashes before producing a GGUF and an export manifest.
The downloaded base is the [MLX community conversion](https://huggingface.co/mlx-community/gemma-3-1b-it-4bit)
at revision `2d44e83dc9e80843d22fb941d3d699a0b1351aa6`; it retains Gemma's license.
All 300 local examples fit the tokenizer: 382–730 tokens, checked before training.

Export prepares an F16 GGUF and a Modelfile that folds the
system instruction into the first user turn, matching the training chat format. Allow space for
both fused weights and the GGUF during conversion. The Ollama import uses a separate tag. To try
the optional model through the same decision checks, pass `model="aeroguard-gemma3:1b"` to
`build_decision_service("llm", ...)`. [Ollama GGUF import](https://docs.ollama.com/import)

The MLX checkpoint loads and baseline inference works on the local GPU. The current review packet
still blocks actual fine-tuning. A custom adapter, fused custom weights and the AeroGuard Ollama
tag have not yet been produced. Validation loss measures fit against the synthetic oracle labels.
See [current training status](STATUS.md) for execution evidence and remaining steps.

## Held-out decision evaluation

Use the same saved validation prompts for the base and adapted models. This evaluator uses raw
JSON format and no candidate-specific output schema, so the measured score is independent of
runtime schema steering. It never executes a proposal or bypasses the flight validator.

```sh
.venv/bin/python -m training.evaluate_ollama \
  --models gemma3:1b aeroguard-gemma3:1b \
  --output training/artifacts/gemma3-1b/held-out-comparison.json
# Activate the separate model in the app only after training, import and evaluation:
AEROGUARD_LORA_MODEL=aeroguard-gemma3:1b .venv/bin/python -m uvicorn backend.app:app --reload
```

The default deadline is the application's 3 seconds. Report decision/plan correctness, state-version
echo, evidence-ID membership, malformed answers, deadline failures, family breakdowns and latency.
Every attempt remains in the denominator. Evidence-ID membership does not establish semantic support.
Only three held-out synthetic families are represented. Report sample sizes and errors; these scores
alone do not establish a real-flight benefit. Base Ollama and dequantized fine-tuned exports can also
have different quantization, which must be disclosed when comparing them.

## Tests

Run `.venv/bin/python -m pytest tests/training` from the repository root.

| Case      | Coverage                                                                                  |
| --------- | ----------------------------------------------------------------------------------------- |
| TC-SFT-01 | Reproducible splits, family isolation, unique prompts, shuffled plan IDs and order        |
| TC-SFT-02 | Every saved label matches the backend oracle and resolves through validation and fallback |
| TC-SFT-03 | Reproducible 20% review sample with original labels and overwrite protection              |
