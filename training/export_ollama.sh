#!/usr/bin/env bash
set -euo pipefail

training_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

if [[ "${1:-}" == "--help" ]]; then
    cat <<'EOF'
Usage: training/export_ollama.sh /path/to/llama.cpp/convert_hf_to_gguf.py
Fuse the completed MLX run and prepare an Ollama import directory.
Set RUN_DIR and MLX_PYTHON as for training, and GGUF_PYTHON to the Python
with the llama.cpp converter dependencies installed.
EOF
    exit 0
fi
if (( $# != 1 )) || [[ ! -f "$1" ]]; then
    echo "Pass the path to llama.cpp's convert_hf_to_gguf.py." >&2
    exit 2
fi

converter="$1"
mlx_python="${MLX_PYTHON:-python3}"
gguf_python="${GGUF_PYTHON:-python3}"
run_dir="${RUN_DIR:-$training_dir/artifacts/gemma3-1b}"
export_dir="$run_dir/ollama"
if [[ ! -s "$run_dir/base-model.txt" || ! -s "$run_dir/adapters/adapters.safetensors" ||
    ! -s "$run_dir/adapters/adapter_config.json" ]]; then
    echo "No completed MLX training run in $run_dir." >&2
    exit 1
fi
if [[ -e "$export_dir" ]]; then
    echo "Export already exists at $export_dir." >&2
    exit 1
fi
"$gguf_python" "$converter" --help >/dev/null
stage="$(mktemp -d "$run_dir/.export.XXXXXX")"
trap 'rm -rf -- "$stage"' EXIT
IFS= read -r model < "$run_dir/base-model.txt"
"$mlx_python" -m mlx_lm fuse \
    --model "$model" --adapter-path "$run_dir/adapters" \
    --save-path "$stage/fused" --dequantize
# Use the original SentencePiece model even if the fast tokenizer saved only tokenizer.json.
if [[ ! -f "$stage/fused/tokenizer.model" && -f "$model/tokenizer.model" ]]; then
    cp -- "$model/tokenizer.model" "$stage/fused/tokenizer.model"
fi
mkdir -- "$stage/ollama"
"$gguf_python" "$converter" "$stage/fused" \
    --outfile "$stage/ollama/gemma3-1b-f16.gguf" --outtype f16
test -s "$stage/ollama/gemma3-1b-f16.gguf"
cp -- "$training_dir/Modelfile" "$stage/ollama/Modelfile"
# Rename fails if another exporter has already published a populated directory.
"$gguf_python" -c 'import os, sys; os.rename(sys.argv[1], sys.argv[2])' "$stage/ollama" "$export_dir"
printf 'Import under a separate Ollama tag with:\n  ollama create aeroguard-gemma3:1b -f "%s/Modelfile"\n' "$export_dir"
