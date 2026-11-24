#!/usr/bin/env bash
set -euo pipefail

if [[ "$EUID" -ne 0 ]]; then
    echo "Run with: sudo bash scripts/02-connect-servers.sh"
    exit 1
fi

# Locate the project directory regardless of where the script is run.
cd "$(dirname "${BASH_SOURCE[0]}")/.."

# Router 2 must already exist.
if ! ip -n cdn-r2 link show >/dev/null 2>&1; then
    echo "Router 2 is missing. Complete 01-routing.sh first."
    exit 1
fi

# Inspect every container before changing the network.
declare -A server_pids

for service in origin edge1 edge2 edge3; do
    container_id="$(docker compose ps -q "$service")"

    if [[ -z "$container_id" ]]; then
        echo "$service is not running."
        exit 1
    fi

    mode="$(docker inspect -f '{{.HostConfig.NetworkMode}}' "$container_id")"
    pid="$(docker inspect -f '{{.State.Pid}}' "$container_id")"

    if [[ "$mode" != "none" || "$pid" -le 0 ]]; then
        echo "$service must be running with network_mode: none."
        exit 1
    fi

    if nsenter -t "$pid" -n ip link show cdn0 >/dev/null 2>&1; then
        echo "$service already has a lab interface. Stop and inspect."
        exit 1
    fi

    server_pids["$service"]="$pid"
done

# Avoid overwriting an existing or partially created setup.
for interface in srvbr r2e1 r2e2 r2e3 r2org; do
    if ip -n cdn-r2 link show "$interface" >/dev/null 2>&1; then
        echo "Router interface $interface already exists."
        echo "Stop and inspect before rerunning."
        exit 1
    fi
done

# A virtual switch for the origin and future DNS server.
# Its IP is the gateway for this subnet.
ip -n cdn-r2 link add srvbr type bridge
ip -n cdn-r2 addr add 10.10.6.1/24 dev srvbr
ip -n cdn-r2 link set srvbr up

# Connect one container to Router 2.
connect_server() {
    local service="$1"
    local router_if="$2"
    local subnet="$3"
    local pid="${server_pids[$service]}"

    # Put one cable end in Router 2 and the other in the container.
    ip -n cdn-r2 link add "$router_if" \
        type veth peer name cdn0 netns "$pid"

    if [[ "$service" == "origin" ]]; then
        # Origin connects through the switch on subnet 6.
        ip -n cdn-r2 link set "$router_if" master srvbr
    else
        # Each edge has its own directly connected subnet.
        ip -n cdn-r2 addr add "10.10.${subnet}.1/24" \
            dev "$router_if"
    fi

    ip -n cdn-r2 link set "$router_if" up

    # Use Ubuntu's ip tool inside the container's network namespace.
    nsenter -t "$pid" -n ip addr add \
        "10.10.${subnet}.10/24" dev cdn0
    nsenter -t "$pid" -n ip link set cdn0 up
    nsenter -t "$pid" -n ip route replace default \
        via "10.10.${subnet}.1"

    echo "$service connected at 10.10.${subnet}.10"
}

connect_server origin r2org 6
connect_server edge1 r2e1 3
connect_server edge2 r2e2 4
connect_server edge3 r2e3 5

echo "All four servers are connected to Router 2."
