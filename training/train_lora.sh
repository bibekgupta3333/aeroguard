#!/usr/bin/env bash
set -euo pipefail

training_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

if [[ "${1:-}" == "--help" ]]; then
    cat <<'EOF'
Usage: training/train_lora.sh
Train a Gemma 3 1B instruction adapter on Apple silicon after dataset review.
Set AEROGUARD_GEMMA_BASE to a local Gemma 3 1B IT checkpoint or use google/gemma-3-1b-it.
Set MLX_PYTHON to the Python with mlx-lm installed, RUN_DIR to a fresh output
directory, SFT_DIR to the dataset directory, or ITERS to the iteration count.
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
"$mlx_python" -m mlx_lm lora \
    --model "$model" \
    --train --fine-tune-type lora --mask-prompt \
    --data "$data_dir" \
    --adapter-path "$run_dir/adapters" \
    --num-layers 8 --batch-size 1 --max-seq-length 2048 --grad-checkpoint \
    --iters "${ITERS:-300}" --seed 42
test -s "$run_dir/adapters/adapters.safetensors"
test -s "$run_dir/adapters/adapter_config.json"
printf '%s\n' "$model" > "$run_dir/base-model.txt"
