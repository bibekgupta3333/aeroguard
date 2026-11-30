# Third-party notices

Verified against the working tree and the linked primary sources on **2026-11-30**.
Maintainer: Bibek Gupta <bibekgupta3333@gmail.com>.

## Scope of the MIT license

[LICENSE](LICENSE) licenses AeroGuard's original source code and accompanying original
documentation under MIT. Third-party software, datasets, map content, model weights,
and provider services retain their own terms. MIT does not grant rights in those materials
or authorize access to third-party services. AeroGuard is a simulation research prototype;
these notices do not establish operational aviation suitability or provider endorsement.

Raw downloaded datasets, intermediate exports, the generated AeroGround retrieval corpus,
and model weights/adapters are not vendored in tracked source. Downloads and training
artifacts may exist locally in ignored directories. The repository does include derived
`data/processed/ntsb_emergency_cases.csv` and `faa_incap_stats.json`, along with synthetic
scenario/SFT fixtures. Those distinctions matter when packaging a source release or image;
an ignored local file is not automatically excluded from a deployment image.

## Gemma models and optional adaptation

Inference uses Google's Gemma 3 1B through Ollama (`gemma3:1b`). The optional training
workflow targets [google/gemma-3-1b-it](https://huggingface.co/google/gemma-3-1b-it);
the documented local quantized base is the
[MLX community conversion](https://huggingface.co/mlx-community/gemma-3-1b-it-4bit),
revision `2d44e83dc9e80843d22fb941d3d699a0b1351aa6`. Both model cards identify the Gemma
license. Converting, quantizing, or adapting weights does not make them MIT.

The [Gemma Terms of Use](https://gemma.ai/resources/terms/) govern Gemma 3 and derivatives,
including hosted access. Distribution requires applicable use restrictions, a copy of the
agreement for recipients, and notices on modified files. Non-hosted distributions also
require the prescribed Notice text file. Follow the prohibited-use policy incorporated
in those terms. This document is not a substitute for those distribution materials or
enforceable service terms. Their implementation for a public model service is **pending**.

AeroGuard integrates and may fine-tune an existing Google model; it does not claim to have
created or pretrained Gemma. Human SFT review remains pending; no completed custom training
or independent ownership of the base weights is claimed here. Before distributing adapters,
fused weights, GGUFs, or an image containing weights, verify the exact artifact's terms and
ship the required notices. Source-code licensing alone does not complete that work.

## Datasets and scenario information

**AeroGround — tpattanayak.** The download script retrieves `aeroground_sft/train.jsonl`.
`scripts/prepare_data.py` extracts only source passages from `input` for retrieval, retaining
citation/domain metadata. Generated answers are not used for training. Synthetic SFT labels
come from AeroGuard's rule oracle, with human review required before training.
The [publisher's dataset card](https://huggingface.co/datasets/tpattanayak/aeroground) and
[license breakdown](https://huggingface.co/datasets/tpattanayak/aeroground/blob/main/LICENSE.md)
distinguish government source text, Meta Llama 3-generated answers, and CC BY 4.0 annotations
and packaging. Preserve AeroGround attribution and original source citations for retained
metadata; do not describe the whole dataset as MIT or unrestricted. The current card uses
other source-field names too; the local pipeline's `input` contract describes the downloaded
snapshot. Passage-level provenance and any third-party exceptions must be checked before
publishing a retrieval corpus or exposing passages in a hosted demo: **pending**.

**NTSB.** Courtesy: National Transportation Safety Board. The pipeline downloads the
[aviation database](https://data.ntsb.gov/avdata/filedirectory/DownloadFile?fileID=avall.zip),
combines accident/cause narratives, and derives category-tagged case snippets for scenario
design and case cards. Investigation hindsight is not aircraft knowledge or an SFT label.
The [NTSB reproduction policy](https://www.ntsb.gov/about/policies/Pages/Policies.aspx)
permits reuse of its staff's official-duty text, while preserving third-party copyright
exceptions and separate logo/seal permissions. Derived snippets are shortened/category-tagged
by AeroGuard and must not be presented as complete official findings. Recheck included
snippets for third-party notices before public release; no endorsement is implied.

**FAA / CAMI / U.S. DOT National Transportation Library.** The pipeline uses the
[Pilot Incapacitation Data Registry Dataset: 1997–2021](https://rosap.ntl.bts.gov/view/dot/77907)
(2024, DOT/FAA/AM-25/01, DOI [10.21949/1529675](https://doi.org/10.21949/1529675)),
including its de-identified XLSX supporting file. AeroGuard derives aggregate phase,
diversion, and incapacitation statistics for scenario design. This does not grant rights
to unrelated third-party material, establish medical conclusions, or imply FAA endorsement.
Keep the dataset citation with redistributed aggregates; do not reconstruct identities.

## Live aircraft observations: adsb.fi

Attribution: flight observations from [adsb.fi](https://www.adsb.fi/).
The application uses the radius `/api/v3/lat/.../lon/.../dist/...` and selected-aircraft
`/api/v2/hex/...` endpoints. The
[provider's official API terms](https://github.com/adsbfi/opendata/blob/main/README.md)
limit open-data use to personal, noncommercial purposes, require attribution and a home-page
link, prohibit licensing/selling/renting/leasing the service or data, and set a public limit
of **one request per second**. Specified error responses count toward limits. Access is
best-effort and may be suspended; commercial or higher-rate requirements need provider contact.

The current service coordinates requests and caches observations within one worker; multiple
workers/replicas require an aggregate request budget. A cache is not permission to exceed
provider limits. Snapshots have a 120-second application retention setting, but bounded
auxiliary caches and any fork/run provenance need separate retention review; this is not
a promise that all observations are deleted after 120 seconds.

**Public hosted demo, redistribution/replay, recordings/screenshots containing observations,
commercial use, and long-term retention permissions: pending.** The published terms do not
establish an unrestricted archival grant or a specific permitted retention duration. Do not
infer permission from a successful unauthenticated request or from this repository's MIT
license. Obtain confirmation for the intended public use, or use synthetic observations
for that deployment and its recordings.

## OpenStreetMap map content and tiles

Map attribution: **© [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)**.
OSM database rights use ODbL; they are separate from Leaflet's software license. The browser
currently requests `https://tile.openstreetmap.org/{z}/{x}/{y}.png` with visible attribution.
Follow both the [copyright/licensing page](https://www.openstreetmap.org/copyright) and
[standard raster Tile Usage Policy](https://operations.osmfoundation.org/policies/tiles/).
Preserve visible attribution in maps and exported media. Honor cache headers (or the policy's
minimum seven-day cache where headers cannot be read), browser identification and Referer;
do not strip Referer, bypass caches, bulk-download, prefetch areas, or provide offline tile
archives from this service. Normal browser defaults are recognized by the policy.

The community tile service has no SLA or unlimited-capacity entitlement. Public deployment
header/cache behavior and expected load are **pending verification**; use an appropriately
licensed provider or self-hosted tiles when requirements exceed the service policy.

## Software dependencies and distribution

The following is a high-level inventory, not a complete bundled-license manifest. Exact
frontend resolutions and integrity values are recorded in `frontend/package-lock.json`;
use `npm ci` to reproduce that resolution. The root `package-lock.json` separately locks
Prettier. Lockfiles do not by themselves satisfy license obligations or guarantee an
identical build. Python runtime ranges in `requirements.txt` are not a complete dependency
lock; the optional MLX toolchain has separate pins in `training/requirements-mlx.txt`.

| Component used                                           | Recorded license / primary notice                                                                                                                              |
| -------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| React / React DOM 18.3.1                                 | [MIT; Facebook and affiliates](https://github.com/facebook/react/blob/v18.3.1/LICENSE)                                                                         |
| Leaflet 1.9.4                                            | [BSD-2-Clause; Volodymyr Agafonkin and CloudMade](https://github.com/Leaflet/Leaflet/blob/v1.9.4/LICENSE)                                                      |
| React Leaflet 4.2.1                                      | [Hippocratic-2.1; Paul Le Cam and contributors](https://github.com/PaulLeCam/react-leaflet/blob/v4.2.1/LICENSE.md)                                             |
| Lucide React 0.468.0                                     | [ISC, with Feather/MIT portions; Lucide contributors and Cole Bemis](https://github.com/lucide-icons/lucide/blob/0.468.0/LICENSE)                              |
| Zustand 5.1.0; Zod 4.6.7; Vite 7.3.8; Tailwind CSS 4.3.4 | MIT according to the frontend lockfile; retain each installed package's license                                                                                |
| TypeScript 5.9.3; Playwright test 1.58.2                 | Apache-2.0 according to the frontend lockfile; retain applicable LICENSE/NOTICE files                                                                          |
| FastAPI                                                  | [MIT](https://github.com/fastapi/fastapi/blob/master/LICENSE)                                                                                                  |
| HTTPX; Uvicorn                                           | [BSD-3-Clause HTTPX](https://github.com/encode/httpx/blob/master/LICENSE.md); [BSD-3-Clause Uvicorn](https://github.com/encode/uvicorn/blob/master/LICENSE.md) |
| pandas                                                   | [BSD-3-Clause, with its upstream notices](https://github.com/pandas-dev/pandas/blob/main/LICENSE)                                                              |

Other installed runtime/tooling dependencies include Pydantic, PyYAML, openpyxl, pytest,
Black, Ruff, Prettier, Ollama, MLX/MLX-LM, Transformers, Hugging Face Hub, and the separate
llama.cpp converter. Their own license files and those of transitive dependencies govern
any redistribution. They are not relicensed by AeroGuard.

**React Leaflet is not MIT.** Its versioned license imposes human-rights conditions and
requires recipients to receive that license and copyright notice. A browser bundle or
container release must preserve the actual third-party license texts and required notices;
links in this inventory alone do not complete distribution obligations. Review the exact
release artifact and that license's applicability before claiming the whole bundle has
unrestricted MIT permissions: **pending**.

These notices document sources and unresolved release conditions. They are not a legal
opinion, a comprehensive license clearance, or a guarantee of compliance. Recheck upstream
terms and the actual packaged dependencies/data when releasing or changing providers.
