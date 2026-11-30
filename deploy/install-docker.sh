#!/usr/bin/env bash
# Operator-run bootstrap for a fresh Debian 12 VM; never run automatically by the plan.
set -euo pipefail
if [[ "${1:-}" == "--help" ]]; then
    echo "Usage: sudo bash deploy/install-docker.sh (fresh Debian 12 VM only)"
    exit 0
fi
if (( $# != 0 )) || [[ "$EUID" -ne 0 ]]; then
    echo "Run as root on the target Debian 12 VM; use --help for usage." >&2
    exit 2
fi
# shellcheck source=/dev/null
source /etc/os-release
if [[ "$ID" != "debian" || "$VERSION_ID" != "12" ]]; then
    echo "This bootstrap is scoped to Debian 12." >&2
    exit 1
fi
apt-get update
apt-get install -y ca-certificates curl
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
architecture="$(dpkg --print-architecture)"
printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian bookworm stable\n' \
    "$architecture" > /etc/apt/sources.list.d/docker.list
apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
systemctl enable --now docker
docker compose version
