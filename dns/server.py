#!/usr/bin/env python3

import ipaddress
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection, HTTPException

from dnslib import A, QTYPE, RCODE, RR
from dnslib.server import BaseResolver, DNSLogger, DNSServer


DNS_IP = "10.10.6.53"
DOMAIN = "cdn.test."
TTL = 5

EDGES = {
    "edge1": "10.10.3.10",
    "edge2": "10.10.4.10",
    "edge3": "10.10.5.10",
}

CLIENT_A = ipaddress.ip_network("10.10.1.0/24")
CLIENT_B = ipaddress.ip_network("10.10.2.0/24")

health = {name: False for name in EDGES}
last_check = 0.0
health_lock = threading.Lock()
stop_event = threading.Event()


def check_edge(name):
    """Check HTTP responsiveness without accessing the content cache."""
    connection = HTTPConnection(EDGES[name], 80, timeout=0.7)

    try:
        connection.request("GET", "/healthz")
        response = connection.getresponse()
        body = response.read(16)
        return name, response.status == 200 and body == b"ok\n"
    except (OSError, HTTPException):
        return name, False
    finally:
        connection.close()


def refresh_health(pool):
    global last_check

    results = dict(pool.map(check_edge, EDGES))

    with health_lock:
        changed = results != health or last_check == 0.0
        health.update(results)
        last_check = time.monotonic()

    if changed:
        summary = ", ".join(
            f"{name}={'UP' if available else 'DOWN'}"
            for name, available in results.items()
        )
        print(f"HEALTH: {summary}", flush=True)


def monitor_health():
    with ThreadPoolExecutor(max_workers=3) as pool:
        while not stop_event.wait(2):
            refresh_health(pool)


def preferred_edges(client_ip):
    address = ipaddress.ip_address(client_ip)

    if address in CLIENT_A:
        return ["edge1", "edge3", "edge2"]

    if address in CLIENT_B:
        return ["edge2", "edge3", "edge1"]

    return ["edge3", "edge1", "edge2"]


class CDNResolver(BaseResolver):
    def resolve(self, request, handler):
        reply = request.reply()

        # This lab server does not perform recursive Internet lookups.
        reply.header.ra = 0

        if request.q.qclass != 1:
            reply.header.rcode = RCODE.REFUSED
            return reply

        if str(request.q.qname).lower() != DOMAIN:
            reply.header.rcode = RCODE.NXDOMAIN
            return reply

        # The lab provides IPv4 A records only.
        if request.q.qtype != QTYPE.A:
            return reply

        client_ip = handler.client_address[0]

        with health_lock:
            available = health.copy()
            recent = time.monotonic() - last_check < 5

        selected = None

        if recent:
            for name in preferred_edges(client_ip):
                if available[name]:
                    selected = name
                    break

        if selected is None:
            reply.header.rcode = RCODE.SERVFAIL
            print(f"DNS: {client_ip} -> no healthy edge", flush=True)
            return reply

        reply.add_answer(
            RR(
                request.q.qname,
                QTYPE.A,
                rclass=1,
                ttl=TTL,
                rdata=A(EDGES[selected]),
            )
        )

        print(
            f"DNS: {client_ip} -> {selected} ({EDGES[selected]})",
            flush=True,
        )
        return reply


def main():
    # Establish initial health before answering queries.
    with ThreadPoolExecutor(max_workers=3) as pool:
        refresh_health(pool)

    threading.Thread(target=monitor_health, daemon=True).start()

    resolver = CDNResolver()
    logger = DNSLogger(log="error", prefix=False)

    udp_server = DNSServer(
        resolver, address=DNS_IP, port=53, logger=logger
    )
    tcp_server = DNSServer(
        resolver, address=DNS_IP, port=53, tcp=True, logger=logger
    )

    udp_server.start_thread()
    tcp_server.start_thread()

    print(f"DNS listening on {DNS_IP}:53 for {DOMAIN}", flush=True)

    try:
        while udp_server.isAlive() and tcp_server.isAlive():
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        udp_server.stop()
        tcp_server.stop()


if __name__ == "__main__":
    main()
