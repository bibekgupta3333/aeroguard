#!/usr/bin/env bash
set -euo pipefail

training_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

if [[ "${1:-}" == "--help" ]]; then
    cat <<'EOF'
Usage: training/train_lora.sh
Train a Gemma 3 1B instruction adapter on Apple silicon after dataset review.
Set AEROGUARD_GEMMA_BASE to a local Gemma 3 1B IT checkpoint or use google/gemma-3-1b-it.
Set MLX_PYTHON to the Python with mlx-lm installed, RUN_DIR to a fresh output
directory, SFT_DIR to the dataset directory, REVIEW_FILE to its human review packet,
or ITERS to the iteration count. Pending or mismatched reviews block training.
EOF
    exit 0
fi
if (( $# != 0 )); then
    echo "Usage: training/train_lora.sh [--help]" >&2
    exit 2
fi

model="${AEROGUARD_GEMMA_BASE:-google/gemma-3-1b-it}"
mlx_python="${MLX_PYTHON:-python3}"
data_dir="${SFT_DIR:-$training_dir/sft}"
run_dir="${RUN_DIR:-$training_dir/artifacts/gemma3-1b}"
review_file="${REVIEW_FILE:-$training_dir/review_sample.json}"
iterations="${ITERS:-300}"
if [[ ! "$iterations" =~ ^[1-9][0-9]*$ ]]; then
    echo "ITERS must be a positive integer." >&2
    exit 2
fi

if [[ "$(uname -sm)" != "Darwin arm64" ]]; then
    echo "MLX LoRA training requires native Apple silicon macOS." >&2
    exit 1
fi
for split in train valid; do
    if [[ ! -s "$data_dir/$split.jsonl" ]]; then
        echo "Missing dataset split: $data_dir/$split.jsonl" >&2
        exit 1
    fi
done
# Review is checked before downloading weights or creating any run artifacts.
"$mlx_python" "$training_dir/preflight.py" \
    --dataset-dir "$data_dir" --review "$review_file" --require-reviewed >/dev/null
if [[ -e "$run_dir" ]]; then
    echo "Run directory already exists: $run_dir. Choose a fresh RUN_DIR." >&2
    exit 1
fi
"$mlx_python" -m mlx_lm lora --help >/dev/null
if [[ "$model" == "google/gemma-3-1b-it" ]]; then
    model="$("$mlx_python" -c '
from huggingface_hub import snapshot_download

print(snapshot_download(
    "google/gemma-3-1b-it",
    allow_patterns=["*.json", "model*.safetensors", "tokenizer.model", "*.jinja"],
))
')"
elif [[ ! -d "$model" ]]; then
    echo "Use google/gemma-3-1b-it or a local directory with matching weights." >&2
    exit 1
fi
model="$(cd -- "$model" && pwd)"
mkdir -p -- "$(dirname -- "$run_dir")"
mkdir -- "$run_dir"
mkdir -- "$run_dir/data"
cp -- "$data_dir/train.jsonl" "$data_dir/valid.jsonl" "$run_dir/data/"
cp -- "$review_file" "$run_dir/review.json"
# Bind the exact copied training inputs to the review and retain their checksums.
"$mlx_python" "$training_dir/preflight.py" \
    --dataset-dir "$run_dir/data" --review "$run_dir/review.json" \
    --require-reviewed --output "$run_dir/dataset-audit.json" >/dev/null
"$mlx_python" - "$model" "$run_dir" "$iterations" <<'PYCONFIG'
import importlib.metadata
import hashlib
import json
import sys
from pathlib import Path
from transformers import AutoTokenizer

model, run_dir, iterations = sys.argv[1:]
run = Path(run_dir)
tokenizer = AutoTokenizer.from_pretrained(model)
lengths = [
    len(tokenizer.apply_chat_template(json.loads(line)["messages"], tokenize=True))
    for split in ("train", "valid")
    for line in (run / "data" / f"{split}.jsonl").read_text().splitlines()
]
if max(lengths) > 2048:
    raise SystemExit("Example exceeds 2048 tokens; refusing silent training truncation.")
config = {
    "base_model": model,
    "base_sha256": {str(path.relative_to(model)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(Path(model).rglob("*")) if path.is_file()
        and path.suffix in {".safetensors", ".json", ".model", ".jinja"} and ".cache" not in path.parts},
    "iterations": int(iterations), "seed": 42,
    "max_seq_length": 2048, "max_example_tokens": max(lengths),
    "learning_rate": 1e-4, "batch_size": 1, "num_layers": 8,
    "completion_only_loss": True,
    "packages": {name: importlib.metadata.version(name) for name in ("mlx", "mlx-lm", "transformers")},
}
(run / "training-config.json").write_text(json.dumps(config, indent=2) + "\n")
PYCONFIG
"$mlx_python" -m mlx_lm lora \
    --model "$model" \
    --train --fine-tune-type lora --mask-prompt \
    --data "$run_dir/data" \
    --adapter-path "$run_dir/adapters" \
    --num-layers 8 --batch-size 1 --max-seq-length 2048 --grad-checkpoint \
    --learning-rate 1e-4 --steps-per-report 10 --steps-per-eval 50 --val-batches -1 \
    --save-every 50 --iters "$iterations" --seed 42 2>&1 | tee "$run_dir/training.log"
test -s "$run_dir/adapters/adapters.safetensors"
test -s "$run_dir/adapters/adapter_config.json"
printf '%s\n' "$model" > "$run_dir/base-model.txt"
# This marker is written only after the trainer exits successfully and artifacts exist.
"$mlx_python" - "$run_dir" <<'PYCOMPLETE'
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
run = Path(sys.argv[1])
audit = json.loads((run / "dataset-audit.json").read_text())
for split, expected in audit["dataset_sha256"].items():
    if hashlib.sha256((run / "data" / f"{split}.jsonl").read_bytes()).hexdigest() != expected:
        raise SystemExit("Training inputs changed during execution.")
if hashlib.sha256((run / "review.json").read_bytes()).hexdigest() != audit["review_sha256"]:
    raise SystemExit("Review packet changed during execution.")
artifacts = ("adapters/adapters.safetensors", "adapters/adapter_config.json", "training-config.json", "dataset-audit.json", "base-model.txt", "data/train.jsonl", "data/valid.jsonl", "review.json")
manifest = {"completed_at": datetime.now(timezone.utc).isoformat(), "sha256": {
    name: hashlib.sha256((run / name).read_bytes()).hexdigest() for name in artifacts
}}
(run / "completed.json").write_text(json.dumps(manifest, indent=2) + "\n")
PYCOMPLETE
