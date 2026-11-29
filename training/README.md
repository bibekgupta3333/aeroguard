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
in the notes. All delivered review entries are pending. The sampler reads the saved splits and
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

After the human spot-check, install `mlx-lm==0.31.3` in an Apple silicon Python environment.
Use the same `MLX_PYTHON` and `RUN_DIR` when training and exporting. Export also requires a
llama.cpp checkout with Gemma 3 support and its converter dependencies in `GGUF_PYTHON`.
The export script fuses to standard weights before using llama.cpp for GGUF conversion.
[MLX LoRA and fusion](https://github.com/ml-explore/mlx-lm/blob/v0.31.3/mlx_lm/LORA.md) ·
[llama.cpp converter](https://github.com/ggml-org/llama.cpp/blob/master/convert_hf_to_gguf.py)

```sh
export MLX_PYTHON=/path/to/mlx-env/bin/python
export GGUF_PYTHON=/path/to/gguf-env/bin/python
training/train_lora.sh
training/export_ollama.sh /path/to/llama.cpp/convert_hf_to_gguf.py
ollama create aeroguard-gemma3:1b -f training/artifacts/gemma3-1b/ollama/Modelfile
ollama show aeroguard-gemma3:1b
```

Training enables completion-only loss. Export prepares an F16 GGUF and a Modelfile that folds the
system instruction into the first user turn, matching the training chat format. Allow space for
both fused weights and the GGUF during conversion. The Ollama import uses a separate tag. To try
the optional model through the same decision checks, pass `model="aeroguard-gemma3:1b"` to
`build_decision_service("llm", ...)`. [Ollama GGUF import](https://docs.ollama.com/import)

The optional scripts were checked with test doubles for MLX and the converter. Real training,
weight conversion, and import of a fused model require the optional toolchain and a reviewed
dataset. Validation loss measures fit against the synthetic oracle labels.

## Tests

Run `.venv/bin/python -m pytest tests/training` from the repository root.

| Case      | Coverage                                                                                  |
| --------- | ----------------------------------------------------------------------------------------- |
| TC-SFT-01 | Reproducible splits, family isolation, unique prompts, shuffled plan IDs and order        |
| TC-SFT-02 | Every saved label matches the backend oracle and resolves through validation and fallback |
| TC-SFT-03 | Reproducible 20% review sample with original labels and overwrite protection              |
