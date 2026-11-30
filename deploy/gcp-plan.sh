#!/usr/bin/env bash
# Print a reviewable plan only. This script never invokes gcloud or creates resources.
set -euo pipefail

if [[ "${1:-}" == "--help" ]]; then
    cat <<'HELP'
Usage: PROJECT_ID=... ZONE=... INSTANCE_NAME=... DOMAIN=... bash deploy/gcp-plan.sh
Optional: MACHINE_TYPE=e2-standard-4 BOOT_DISK_GB=50 SUBNET_CIDR=10.42.0.0/24
Prints commands for a fresh dedicated VPC, static IP, IAP-only SSH, and one Debian VM.
No commands are executed. Review billing, IAM, quotas, names, and DNS before using the plan.
HELP
    exit 0
fi
if (( $# != 0 )); then
    echo "Unexpected argument; use --help." >&2
    exit 2
fi
: "${PROJECT_ID:?Set PROJECT_ID}"
: "${ZONE:?Set ZONE}"
: "${INSTANCE_NAME:?Set INSTANCE_NAME}"
: "${DOMAIN:?Set DOMAIN to a DNS hostname you control}"
machine_type="${MACHINE_TYPE:-e2-standard-4}"
disk_gb="${BOOT_DISK_GB:-50}"
subnet_cidr="${SUBNET_CIDR:-10.42.0.0/24}"
if [[ ! "$PROJECT_ID" =~ ^[a-z][a-z0-9-]{4,28}[a-z0-9]$ ||
      ! "$ZONE" =~ ^[a-z]+-[a-z]+[0-9]+-[a-z]$ ||
      ! "$INSTANCE_NAME" =~ ^[a-z]([a-z0-9-]{0,38}[a-z0-9])?$ ||
      ! "$machine_type" =~ ^[a-z][a-z0-9-]+$ ||
      ! "$disk_gb" =~ ^[1-9][0-9]*$ ||
      ! "$DOMAIN" =~ ^[a-zA-Z0-9]([a-zA-Z0-9.-]*[a-zA-Z0-9])?$ || "$DOMAIN" != *.* ]]; then
    echo "Invalid project, zone, instance, machine type, disk size, or DNS hostname." >&2
    exit 2
fi
region="${ZONE%-*}"
network="${INSTANCE_NAME}-net"
subnet="${INSTANCE_NAME}-subnet"
address="${INSTANCE_NAME}-ip"
tag="${INSTANCE_NAME}-web"

print_command() {
    printf '%q ' "$@"
    printf '\n'
}

printf '# PLAN ONLY: project %s, zone %s, hostname %s\n' "$PROJECT_ID" "$ZONE" "$DOMAIN"
printf '# Fresh resource names; do not replay blindly over existing infrastructure.\n'
print_command gcloud services enable compute.googleapis.com iap.googleapis.com --project="$PROJECT_ID"
print_command gcloud compute networks create "$network" --subnet-mode=custom --project="$PROJECT_ID"
print_command gcloud compute networks subnets create "$subnet" --network="$network" \
    --region="$region" --range="$subnet_cidr" --project="$PROJECT_ID"
print_command gcloud compute addresses create "$address" --region="$region" --project="$PROJECT_ID"
print_command gcloud compute firewall-rules create "${INSTANCE_NAME}-https" --network="$network" \
    --allow=tcp:80,tcp:443 --source-ranges=0.0.0.0/0 --target-tags="$tag" --project="$PROJECT_ID"
print_command gcloud compute firewall-rules create "${INSTANCE_NAME}-iap-ssh" --network="$network" \
    --allow=tcp:22 --source-ranges=35.235.240.0/20 --target-tags="$tag" --project="$PROJECT_ID"
print_command gcloud compute instances create "$INSTANCE_NAME" --project="$PROJECT_ID" \
    --zone="$ZONE" --machine-type="$machine_type" --subnet="$subnet" --address="$address" \
    --tags="$tag" --image-family=debian-12 --image-project=debian-cloud \
    --boot-disk-size="${disk_gb}GB" --boot-disk-type=pd-balanced --no-boot-disk-auto-delete \
    --metadata=enable-oslogin=TRUE,block-project-ssh-keys=TRUE --no-service-account --no-scopes
print_command gcloud compute addresses describe "$address" --region="$region" \
    --project="$PROJECT_ID" '--format=value(address)'
printf '# Set the DNS A record for %s to that address; omit AAAA unless IPv6 is configured.\n' "$DOMAIN"
print_command gcloud compute ssh "$INSTANCE_NAME" --zone="$ZONE" --project="$PROJECT_ID" --tunnel-through-iap
