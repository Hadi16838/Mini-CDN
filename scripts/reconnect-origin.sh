#!/usr/bin/env bash
set -euo pipefail

if [[ "$EUID" -ne 0 ]]; then
    echo "Run with: sudo bash scripts/reconnect-origin.sh"
    exit 1
fi

cd "$(dirname "${BASH_SOURCE[0]}")/.."

# Router 2's origin/DNS bridge must already exist.
ip -n cdn-r2 link show srvbr >/dev/null

container_id="$(docker compose ps -q origin)"
if [[ -z "$container_id" ]]; then
    echo "Origin is not running."
    exit 1
fi

pid="$(docker inspect -f '{{.State.Pid}}' "$container_id")"
mode="$(docker inspect -f '{{.HostConfig.NetworkMode}}' "$container_id")"

if [[ "$pid" -le 0 || "$mode" != "none" ]]; then
    echo "Origin must be running with network_mode: none."
    exit 1
fi

# Recreate the virtual cable only when origin's endpoint is missing.
if ! nsenter -t "$pid" -n ip link show cdn0 >/dev/null 2>&1; then
    if ip -n cdn-r2 link show r2org >/dev/null 2>&1; then
        ip -n cdn-r2 link delete r2org
    fi

    ip -n cdn-r2 link add r2org type veth \
        peer name cdn0 netns "$pid"
fi

ip -n cdn-r2 link set srvbr up
ip -n cdn-r2 addr replace 10.10.6.1/24 dev srvbr
ip -n cdn-r2 link set r2org master srvbr
ip -n cdn-r2 link set r2org up

nsenter -t "$pid" -n ip link set lo up
nsenter -t "$pid" -n ip addr replace 10.10.6.10/24 dev cdn0
nsenter -t "$pid" -n ip link set cdn0 up
nsenter -t "$pid" -n ip route replace default via 10.10.6.1

echo "Origin connected at 10.10.6.10."
