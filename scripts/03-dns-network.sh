#!/usr/bin/env bash
set -euo pipefail

if [[ "$EUID" -ne 0 ]]; then
    echo "Run with: sudo bash scripts/03-dns-network.sh"
    exit 1
fi

# Check that our existing network is available.
ip -n cdn-r2 link show srvbr >/dev/null
ip -n cdn-client-a link show >/dev/null
ip -n cdn-client-b link show >/dev/null

if ip netns list | awk '{print $1}' | grep -Fxq cdn-dns; then
    echo "cdn-dns already exists. Do not run this setup twice."
    exit 1
fi

# Create the DNS server's network namespace.
ip netns add cdn-dns
ip -n cdn-dns link set lo up

# Connect DNS to the same virtual switch as the origin.
ip -n cdn-r2 link add r2dns \
    type veth peer name dns0 netns cdn-dns

ip -n cdn-r2 link set r2dns master srvbr
ip -n cdn-r2 link set r2dns up

# Assign the DNS address and gateway.
ip -n cdn-dns addr add 10.10.6.53/24 dev dns0
ip -n cdn-dns link set dns0 up
ip -n cdn-dns route add default via 10.10.6.1

# Configure DNS separately for our two lab clients.
for client in cdn-client-a cdn-client-b; do
    mkdir -p "/etc/netns/$client"
    printf 'nameserver 10.10.6.53\noptions timeout:1 attempts:2\n' \
        > "/etc/netns/$client/resolv.conf"
done

echo "DNS network created at 10.10.6.53."
