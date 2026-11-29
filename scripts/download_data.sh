#!/usr/bin/env bash
# Download raw datasets (re-runnable). Requires: curl, unzip, mdbtools (brew install mdbtools)
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/raw/aeroground data/raw/ntsb data/raw/faa_incap data/interim

curl -sSL -o data/raw/aeroground/train.jsonl \
  "https://huggingface.co/datasets/tpattanayak/aeroground/resolve/main/aeroground_sft/train.jsonl"
curl -sSL -o data/raw/faa_incap/pilot_incapacitation.xlsx \
  "https://rosap.ntl.bts.gov/view/dot/77907/dot_77907_DS2.xlsx"
curl -sSL -o data/raw/ntsb/avall.zip \
  "https://data.ntsb.gov/avdata/filedirectory/DownloadFile?fileID=avall.zip"

unzip -oq data/raw/ntsb/avall.zip -d data/raw/ntsb/
for t in events narratives; do
  mdb-export data/raw/ntsb/avall.mdb "$t" > "data/interim/ntsb_$t.csv"
done
echo "done -> data/raw, data/interim"
