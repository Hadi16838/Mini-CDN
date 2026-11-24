#!/usr/bin/env bash
set -euo pipefail

# This script needs administrator privileges.
if [[ "$EUID" -ne 0 ]]; then
    echo "Run with: sudo bash scripts/01-routing.sh"
    exit 1
fi

# Stop if these namespaces already exist.
# This prevents accidentally modifying an existing lab.
for ns in cdn-client-a cdn-client-b cdn-r1 cdn-r2; do
    if ip netns list | awk '{print $1}' | grep -Fxq "$ns"; then
        echo "Namespace $ns already exists."
        echo "Stop here and inspect the existing setup before rerunning."
        exit 1
    fi
done

# Create two clients and two routers.
for ns in cdn-client-a cdn-client-b cdn-r1 cdn-r2; do
    ip netns add "$ns"
    ip -n "$ns" link set lo up
done

# A reusable function to create a virtual Ethernet cable.
# Arguments: left namespace, interface, IP,
#            right namespace, interface, IP.
connect_link() {
    local left_ns="$1"
    local left_if="$2"
    local left_ip="$3"
    local right_ns="$4"
    local right_if="$5"
    local right_ip="$6"

    ip -n "$left_ns" link add "$left_if" \
        type veth peer name "$right_if" netns "$right_ns"

    ip -n "$left_ns" addr add "$left_ip" dev "$left_if"
    ip -n "$right_ns" addr add "$right_ip" dev "$right_if"

    ip -n "$left_ns" link set "$left_if" up
    ip -n "$right_ns" link set "$right_if" up
}

# Connect Client A to Router 1.
connect_link \
    cdn-client-a ca0 10.10.1.10/24 \
    cdn-r1 r1a0 10.10.1.1/24

# Connect Client B to Router 1.
connect_link \
    cdn-client-b cb0 10.10.2.10/24 \
    cdn-r1 r1b0 10.10.2.1/24

# Connect Router 1 to Router 2.
connect_link \
    cdn-r1 r1r2 10.10.12.1/30 \
    cdn-r2 r2r1 10.10.12.2/30

# Enable packet forwarding inside the two routers.
ip netns exec cdn-r1 sysctl -qw net.ipv4.ip_forward=1
ip netns exec cdn-r2 sysctl -qw net.ipv4.ip_forward=1

# Clients send traffic for other networks to Router 1.
ip -n cdn-client-a route add default via 10.10.1.1
ip -n cdn-client-b route add default via 10.10.2.1

# Router 1 sends traffic for the future server networks to Router 2.
for subnet in 3 4 5 6; do
    ip -n cdn-r1 route add "10.10.${subnet}.0/24" \
        via 10.10.12.2
done

# Router 2 needs routes back to both client networks.
ip -n cdn-r2 route add 10.10.1.0/24 via 10.10.12.1
ip -n cdn-r2 route add 10.10.2.0/24 via 10.10.12.1

echo "Client and router network created successfully."
echo "Testing Client A to Router 2..."
ip netns exec cdn-client-a ping -c 3 -W 2 10.10.12.2
