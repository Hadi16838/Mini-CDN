#!/usr/bin/env bash
set -euo pipefail

if [[ "$EUID" -ne 0 ]]; then
    echo "Run with: sudo bash scripts/reconnect-edges.sh"
    exit 1
fi

cd "$(dirname "${BASH_SOURCE[0]}")/.."
ip -n cdn-r2 link show >/dev/null

for number in 1 2 3; do
    service="edge${number}"
    subnet=$((number + 2))
    router_if="r2e${number}"

    container_id="$(docker compose ps -q "$service")"

    if [[ -z "$container_id" ]]; then
        echo "$service is not running."
        exit 1
    fi

    pid="$(docker inspect -f '{{.State.Pid}}' "$container_id")"
    mode="$(docker inspect -f '{{.HostConfig.NetworkMode}}' "$container_id")"

    if [[ "$pid" -le 0 || "$mode" != "none" ]]; then
        echo "$service must be running with network_mode: none."
        exit 1
    fi

    # Rebuild the virtual cable if the container lost its interface.
    if ! nsenter -t "$pid" -n ip link show cdn0 >/dev/null 2>&1; then
        if ip -n cdn-r2 link show "$router_if" >/dev/null 2>&1; then
            ip -n cdn-r2 link delete "$router_if"
        fi

        ip -n cdn-r2 link add "$router_if" \
            type veth peer name cdn0 netns "$pid"
    fi

    ip -n cdn-r2 addr replace "10.10.${subnet}.1/24" \
        dev "$router_if"
    ip -n cdn-r2 link set "$router_if" up

    nsenter -t "$pid" -n ip addr replace \
        "10.10.${subnet}.10/24" dev cdn0
    nsenter -t "$pid" -n ip link set cdn0 up
    nsenter -t "$pid" -n ip route replace default \
        via "10.10.${subnet}.1"

    echo "$service connected at 10.10.${subnet}.10"
done
