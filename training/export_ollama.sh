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
if [[ ! -s "$run_dir/completed.json" || ! -s "$run_dir/base-model.txt" || ! -s "$run_dir/adapters/adapters.safetensors" ||
    ! -s "$run_dir/adapters/adapter_config.json" ]]; then
    echo "No completed MLX training run in $run_dir." >&2
    exit 1
fi
if [[ -e "$export_dir" ]]; then
    echo "Export already exists at $export_dir." >&2
    exit 1
fi
# Verify completion and adapter provenance before converting or publishing weights.
"$mlx_python" - "$run_dir" <<'PYVERIFY'
import hashlib
import json
import sys
from pathlib import Path
run = Path(sys.argv[1])
manifest = json.loads((run / "completed.json").read_text())
required = {"adapters/adapters.safetensors", "adapters/adapter_config.json", "training-config.json", "dataset-audit.json", "base-model.txt", "data/train.jsonl", "data/valid.jsonl", "review.json"}
if set(manifest["sha256"]) != required:
    raise SystemExit("Training completion manifest is incomplete.")
for name, expected in manifest["sha256"].items():
    if hashlib.sha256((run / name).read_bytes()).hexdigest() != expected:
        raise SystemExit(f"Training artifact changed after completion: {name}")
if json.loads((run / "dataset-audit.json").read_text())["ready"] is not True:
    raise SystemExit("Training dataset was not approved.")
config = json.loads((run / "training-config.json").read_text())
base = Path((run / "base-model.txt").read_text().strip())
if not config.get("base_sha256"):
    raise SystemExit("Missing base-model fingerprints.")
current_base = {str(path.relative_to(base)): hashlib.sha256(path.read_bytes()).hexdigest()
    for path in sorted(base.rglob("*")) if path.is_file()
    and path.suffix in {".safetensors", ".json", ".model", ".jinja"} and ".cache" not in path.parts}
if current_base != config["base_sha256"]:
    raise SystemExit("Base model files changed after training.")
PYVERIFY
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
"$gguf_python" - "$stage/ollama" "$run_dir/completed.json" <<'PYEXPORT'
import hashlib
import json
import sys
from pathlib import Path
export, completed = map(Path, sys.argv[1:])
manifest = {"training_completed_sha256": hashlib.sha256(completed.read_bytes()).hexdigest(),
    "gguf_sha256": hashlib.sha256((export / "gemma3-1b-f16.gguf").read_bytes()).hexdigest()}
(export / "export-manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
PYEXPORT
# Rename fails if another exporter has already published a populated directory.
"$gguf_python" -c 'import os, sys; os.rename(sys.argv[1], sys.argv[2])' "$stage/ollama" "$export_dir"
printf 'Import under a separate Ollama tag with:\n  ollama create aeroguard-gemma3:1b -f "%s/Modelfile"\n' "$export_dir"
