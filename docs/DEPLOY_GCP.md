# GCP single-VM deployment preparation (WBS 12.2)

Status: **prepared, not deployed or publicly verified**. No cloud resources have been
created by this work. A project, billing/credits, operator access, and a real `DOMAIN`
have not been supplied. Do not mark the public-deployment task complete from these files.

## Proposed topology

One CPU-only Compute Engine VM runs Docker Compose. Start with `e2-standard-4`, a
50 GB balanced persistent boot disk, and Debian 12; `MACHINE_TYPE` and `BOOT_DISK_GB`
are parameters in the plan generator. This is a starting capacity proposal, not a
measured latency or cost commitment. Build on the VM to match its Linux architecture.

```mermaid
flowchart LR
    B[Browser] -->|HTTPS 443 / HTTP redirect 80| C[Caddy]
    C -->|UI, /api, /ws| A[API + built Vite UI; one worker]
    A -->|Docker network; port 11434 not published| O[Ollama CPU]
    A --> R[(runs volume; UID 10001)]
    O --> M[(models volume)]
    C --> T[(persistent Caddy TLS state)]
```

The image builds Vite with Node 22, then installs runtime dependencies in Python 3.12
and copies `backend/`, `data/scenarios/`, and the build into `/app/frontend/dist`.
It excludes processed data, raw/intermediate downloads, local weights, training outputs,
Git metadata, and `.env` files. Retrieval uses scenario policy cards when the external
corpus is absent. The real-case cards/processed statistics are not included in this image.

The parent has implemented the frontend mount after API/WebSocket routers and the
backend-only `/health` and `/api/health` aliases. Compose checks `/health`.
`/api/readiness` separately queries Ollama's HTTP `/api/tags` endpoint and returns
200 when `gemma3:1b` is present, or 503 when unavailable. This checks server/model
availability, not a completed inference or deadline performance. Verify the built
image's routing and readiness behavior before public exposure.

Compose starts an isolated root one-shot `runs-init` to set the named volume directory
to UID/GID 10001 and mode 0700. The backend then runs as `10001:10001`, with a read-only
root filesystem, writable `/app/runs`, temporary `/tmp`, and **`--workers 1`**. Existing
volumes with files owned by another UID need an operator-reviewed ownership migration;
the init changes only the volume's top directory. Do not scale workers or VM replicas:
run/session state and the adsb.fi request budget are currently process-local.

Ollama has no host port mapping and no GPU request. It is bounded to three CPUs and
8 GiB RAM/no additional swap, one loaded model, one parallel inference, a queue of four,
and a 2048-token default context. These are resource caps, not a guarantee of fitting
every request. Only `gemma3:1b` is pulled by the one-shot `model-init`; it waits for the
Ollama server and must succeed before the backend starts. There is no LoRA environment
variable or custom-model activation. The network permits outbound downloads, but
Ollama is accessible only through Docker networking, not a published host port.
[Ollama CPU container instructions](https://docs.ollama.com/docker),
[concurrency/context settings](https://docs.ollama.com/faq), and
[Compose dependency conditions](https://docs.docker.com/compose/how-tos/startup-order/).

Cold loads and CPU generation may exceed the application's three-second wall deadline.
The simulator must continue advancing and deterministic validation/fallback remain active.
Measure accepted proposals, deadline misses, and flight outcomes separately. Increasing
the VM size does not itself establish model benefit or justify changing safety deadlines.

## Operator prerequisites and spending

Use an authenticated operator workstation or Cloud Shell with the Google Cloud CLI.
Check `gcloud auth list`, select the intended account, and identify the project explicitly.
An administrator must confirm billing linkage, available credits and expiry, regional
quota, organization policies, and permissions to enable APIs and create Compute Engine,
network, firewall, and address resources. The VM plan uses no attached service account;
there are no cloud credentials to bake into containers. IAP/OS Login permissions still
need to be granted to the human operator, including IAP tunnel access and OS Admin Login
for the bootstrap's sudo commands. See
[Compute Engine prerequisites](https://cloud.google.com/compute/docs/instances/create-start-instance)
and [IAP TCP forwarding/IAM](https://cloud.google.com/iap/docs/using-tcp-forwarding).

Estimate VM runtime, persistent disk, external IPv4, egress, and any snapshots before
executing the plan. Use the [official pricing calculator](https://cloud.google.com/products/calculator)
with the actual region and usage duration. Configure billing alerts and an explicit
operator stop/review time. Alerts-only budgets are not hard spending caps; do not assume
credits or free-tier eligibility cover this machine. Check any spend-cap feature's
service eligibility separately. Stopping containers does not stop VM billing; stopping
the VM can still leave disk and IP charges. The plan preserves the boot disk when the
instance is deleted, so inventory retained resources deliberately.
[Official budget documentation](https://cloud.google.com/billing/docs/how-to/budgets).

## Generate a plan without making cloud calls

From the repository root, substitute real values:

```sh
export PROJECT_ID=your-project-id
export ZONE=us-central1-a
export INSTANCE_NAME=aeroguard-demo
export DOMAIN=demo.your-domain.example
export MACHINE_TYPE=e2-standard-4
bash deploy/gcp-plan.sh
```

This script only prints shell-quoted commands. It does not invoke `gcloud`, even if
installed. Review the printed commands individually before an authorized operator runs
them; do not pipe the output directly into a shell. They assume fresh resource names
and an unused subnet CIDR (`SUBNET_CIDR`, default `10.42.0.0/24`). The plan is not an
idempotent infrastructure reconciler or automatic rollback tool. Record resources if
execution stops partway through.

The plan proposes a dedicated custom VPC/subnet, reserved regional IPv4, one VM, and
two target-tagged ingress rules: public TCP **80/443**, and TCP **22 only from
35.235.240.0/20** for IAP. It creates no all-internet SSH rule. Use
`gcloud compute ssh ... --tunnel-through-iap` and OS Login; check higher-level firewall
policies too. This keeps administrative SSH behind IAP; it does **not** put the web app
behind IAP authentication. The parent has implemented browser-session ownership for
fork/run access and WebSockets, with HttpOnly, SameSite=Strict cookies and Secure on
HTTPS. These session protections are not an identity login or an IAP web-access gate;
this deployment adds neither. Public audience/access policy remains an operator decision.
[IAP firewall requirements](https://cloud.google.com/iap/docs/using-tcp-forwarding) and
[VM creation flags](https://cloud.google.com/sdk/gcloud/reference/compute/instances/create).

## Install and transfer reviewed source

After an operator provisions the reviewed plan, SSH via IAP. Transfer only reviewed,
committed source from the operator workstation; the archive example intentionally omits
raw/processed data, runs, weights, training artifacts, and credentials:

```sh
git archive --format=tar.gz --output=/tmp/aeroguard-deploy.tar.gz HEAD \
  Dockerfile .dockerignore compose.yaml deploy requirements.txt backend \
  data/scenarios frontend LICENSE THIRD_PARTY_NOTICES.md
gcloud compute scp /tmp/aeroguard-deploy.tar.gz "$INSTANCE_NAME:~/aeroguard-deploy.tar.gz" \
  --project="$PROJECT_ID" --zone="$ZONE" --tunnel-through-iap
gcloud compute ssh "$INSTANCE_NAME" --project="$PROJECT_ID" --zone="$ZONE" --tunnel-through-iap
```

On the VM:

```sh
mkdir -p ~/aeroguard
tar -xzf ~/aeroguard-deploy.tar.gz -C ~/aeroguard
cd ~/aeroguard
sudo bash deploy/install-docker.sh
```

The bootstrap is scoped to a fresh Debian 12 host and installs Docker Engine plus the
Compose plugin from Docker's signed apt repository. It changes the target host only
when an operator explicitly runs it; the plan does not attach it as startup metadata.
It does not add users to the privileged Docker group. Audit upgrades and pin package
versions for a repeatable release. See [Docker's Debian installation instructions](https://docs.docker.com/engine/install/debian/).

Do not upload `.env` files, service-account keys, tokens, private SSH keys, or model weights
with the source archive. Do not place them in Git, Docker build arguments, or cloud startup
metadata. The Compose `.env` below needs only a public hostname and optional public image
references. If later integrations require secrets, provision them separately with an
appropriate secret-management design.

## DNS, TLS, and startup

Point `DOMAIN`'s A record to the reserved address printed by the plan. Remove conflicting
AAAA records unless IPv6 is deliberately configured. Verify DNS and inbound TCP 80/443
end-to-end; outbound DNS/HTTPS is needed for registries, model downloads, and certificate
issuance. Caddy obtains and renews certificates and proxies UI/API/WebSockets to the
backend. Its `/data` and `/config` volumes persist TLS state. The Caddyfile does not enable
access logging of aircraft/API payloads. See [Caddy automatic HTTPS](https://caddyserver.com/docs/automatic-https)
and [WebSocket-capable reverse proxy](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy).

### Forwarded HTTPS and session-cookie trust

The Dockerfile explicitly starts Uvicorn with `--proxy-headers --forwarded-allow-ips '*'`.
Caddy terminates TLS and sets `X-Forwarded-Proto` for the backend's HTTP connection;
Uvicorn must trust that header so `request.url.scheme` is `https`. The parent application's
HttpOnly, SameSite=Strict session cookie can then receive `Secure` on HTTPS requests.
Do not remove these flags or replace the container command without preserving them.
[Uvicorn proxy settings](https://www.uvicorn.org/settings/) describe the wildcard trust.

The wildcard trusts every direct peer, not just Caddy by identity. Its boundary is the
trusted Docker host and both Compose networks: `edge` joins Caddy/backend, while
`inference` joins backend/Ollama/model-init. Caddy is the **only public ingress**. Neither
backend port 8000 nor Ollama port 11434 is published; Dockerfile `EXPOSE 8000` does not
publish a port. Do not attach untrusted containers to these networks, expose the backend
through another proxy, or add `8000:8000`/host networking. Docker administrators and the
other inference-network containers remain trusted peers. If that boundary changes,
restrict trusted proxy addresses and revalidate cookies before exposure. Caddy's default
forwarded-header handling replaces untrusted client-supplied forwarding information;
do not configure arbitrary clients as Caddy `trusted_proxies`.

Verify in an actual HTTPS browser session that the session response includes
`Set-Cookie` with `Secure`, `HttpOnly`, and `SameSite=Strict`, and that the cookie remains
usable for same-origin API/WSS requests. Confirm a spoofed client `X-Forwarded-Proto: http`
cannot downgrade the HTTPS cookie through Caddy. These end-to-end checks have not run
in this preparation session; the presence of command-line flags is not proof of cookie
behavior in deployment.

On the VM, using the real hostname:

```sh
cd ~/aeroguard
umask 077
printf 'DOMAIN=%s\n' 'demo.your-real-domain.example' > .env
sudo docker compose config --quiet
sudo docker compose build
sudo docker compose up -d
sudo docker compose ps -a
sudo docker compose logs --tail=80 model-init backend caddy
```

The first pull needs network access and may take time. A failed init blocks the backend;
inspect the error and retry `sudo docker compose up -d` after fixing it. The server health
check (`ollama list`) establishes reachability, not model-loaded status. Inspect the model
explicitly with `sudo docker compose exec ollama ollama show gemma3:1b`. A manual retry is
`sudo docker compose exec ollama ollama pull gemma3:1b`. Obtain/accept the applicable Gemma
terms before use. No training or model export is part of deployment.

Default Node/Python/Caddy/Ollama image tags are mutable, and Python dependencies use
ranges. Before a public release, resolve and record tested image digests, model digest,
application revision, dependency resolutions, VM type, region, and container limits.
`CADDY_IMAGE` and `OLLAMA_IMAGE` support digest-qualified image references in `.env`.
The frontend uses `npm ci` with its committed lockfile; this alone does not make the
entire deployment reproducible. Retain bundled third-party licenses as described in
[THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

## Verification and remaining release evidence

Run from an independent client after startup:

```sh
curl --fail --show-error "https://$DOMAIN/health"
curl --fail --show-error "https://$DOMAIN/api/health"
curl --fail --show-error "https://$DOMAIN/api/readiness"
curl --fail --show-error "https://$DOMAIN/api/scenarios"
```

Also verify the built UI and a direct SPA route, an actual WebSocket session over WSS,
a deterministic rules-mode scenario, and an LLM scenario with validator/fallback reporting.
Check that only 80/443 are published (`sudo docker compose ps`), backend port 8000 and
Ollama port 11434 are not internet-accessible, and the run volume is writable as 10001
(`sudo docker compose exec backend id`). Verify run-file persistence across container
recreation. Test unavailable-model behavior and CPU load without bypassing deadlines.
Record URL, timestamp, source revision, health/readiness bodies, model identity, and the
observed results; do not replace missing evidence with a successful Compose render.

This single VM is not highly available. Docker restarts exited containers; a health check
alone does not restart an unhealthy process. Named volumes survive `compose down` without
`--volumes` but are not backups. Back up allowed run artifacts and Caddy state privately
before host replacement. Logs rotate at 10 MB × 3 per service. The parent bounds retained
completed/failed runs in process memory to 32 and each run journal to 20,000 messages;
the journal raises a capacity error at that limit rather than rotating indefinitely.
Journals use coalesced atomic checkpoints off the live event loop. These bounds are not
an aggregate disk-byte quota, automatic deletion policy, or backup. Monitor disk across
all retained journal files, active runs, RAM, restarts, deadlines, and billing; establish
permitted retention before accumulating aircraft-derived journals.

Public exposure remains pending provider-use/attribution review, intended audience and
session-access review, Gemma hosted-service obligations, and actual readiness/TLS/WSS
checks. adsb.fi permission for public hosting/retention is not established by these files;
use a separately verified synthetic/demo configuration when live-data permission is absent.
Refer to [third-party notices](../THIRD_PARTY_NOTICES.md). No live provider permission,
deployment success, or legal clearance is inferred from this preparation.

Local preparation validation: Compose v2.40.0 rendering/configuration assertions, Bash
syntax checks, ShellCheck, and Markdown/YAML formatting checks passed. Ordinary sandbox
calls to the Docker socket are restricted; the parent obtained escalated access to
daemon **28.5.1** and completed the authorized image build and container smoke test.

### Parent-reported local container evidence (2026-11-30)

Built image ID: `sha256:aeda7a2a6f5166fab0af1acbe43829d75a9d0f9478fd768b6bd111e0653f1403`.
This is the local image ID, not a published registry digest. The smoke test served the
built backend image on localhost port **8011**, using the host's Gemma through
`host.docker.internal` rather than the Compose Ollama service.

| Check                                     | Reported result                                       |
| ----------------------------------------- | ----------------------------------------------------- |
| `/health` and `/api/health`               | HTTP 200                                              |
| `/api/readiness`                          | HTTP 200 with the host model available                |
| Root UI                                   | HTTP 200, `text/html`                                 |
| Start a rules-mode run                    | HTTP 201; session cookie present                      |
| Stop the run                              | HTTP 200                                              |
| Container identity (`docker exec ... id`) | UID 10001                                             |
| Run journal                               | File exists in the container's configured run storage |

## Full isolated local-stack verification

The parent subsequently ran `DOMAIN=localhost docker compose -p aeroguard-verify up -d --build`.
Ollama became healthy, model initialization completed, the run-volume initializer exited
successfully, and the backend became healthy before Caddy started. This used native ARM64
containers on the Mac's Docker VM; it does not measure a GCP instance.

With Caddy's local root certificate passed only to the verification client's SSL context:

- HTTPS UI, `/health`, `/api/health` and `/api/readiness` returned 200.
- A rules run returned 201 and an HttpOnly session cookie with `Secure` set through the proxy.
- A real WSS connection received telemetry and a stopped terminal message.
- Owner replay returned 200; replay without the cookie returned 404.
- Recreating only the backend preserved both journal files in the named volume; health returned 200 afterward.
- Backend and Ollama had no host-published ports in the Compose stack; Caddy published 80/443.

No root certificate was installed in the host trust store. This verifies local CA TLS/WSS,
not public DNS or publicly trusted certificates. Session ownership intentionally fails closed
after restart; retained files alone do not restore access to a private run.

A short CPU-only LLM run in this stack recorded one deadline and no accepted proposal during
its 12-second observation before operator stop. The interface remained responsive. It does
not establish CPU suitability for the 3-second decision deadline; benchmark the chosen GCP
hardware and account for model warmup before selecting a public runtime or considering a GPU.

Tested service references were:

```sh
CADDY_IMAGE=caddy@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
OLLAMA_IMAGE=ollama/ollama@sha256:7e8c7ba387b11b09dcce1eff1118b1ab433564ed263434a7730c209f2ee346f4
```

These can be selected explicitly through deployment configuration. Default tags and Python
ranges remain mutable, so resolve dependencies and verify the model digest for the actual release.

`gcloud` is still absent locally, and GCP access/project/domain confirmation has not been
received. VM creation, public TLS/cookie/WSS checks, hosted-service obligations and deployment
completion remain open. WBS 12.2 is prepared and locally exercised, **not publicly deployed**.
