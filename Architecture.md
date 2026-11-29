# Mini CDN architecture and addressing plan

The POC runs inside one Ubuntu VM. Linux network namespaces represent two clients, two routers and the DNS service. Four Docker containers run Nginx: one origin and three edge caches. The containers use `network_mode: none`; scripts attach their network interfaces to the routed topology. This document was checked against repository commit 0ae94f48b13997d00c45a9eb94779cb3dd9c31df.

## Physical and logical topology

```mermaid
flowchart TD
    A["Client A · 10.10.1.10/24"] ---|"10.10.1.0/24"| R1["R1 · cdn-r1"]
    B["Client B · 10.10.2.10/24"] ---|"10.10.2.0/24"| R1
    R1 ---|"10.10.12.1/30 ↔ 10.10.12.2/30"| R2["R2 · cdn-r2"]
    R2 ---|"10.10.3.0/24"| E1["Edge 1 · 10.10.3.10"]
    R2 ---|"10.10.4.0/24"| E2["Edge 2 · 10.10.4.10"]
    R2 ---|"10.10.5.0/24"| E3["Edge 3 · 10.10.5.10"]
    R2 --- BR["srvbr · 10.10.6.1/24"]
    BR --- O["Origin · 10.10.6.10"]
    BR --- D["DNS · 10.10.6.53"]
```

Each line represents a virtual link or bridge attachment. `srvbr` is a Linux bridge inside R2, not an additional router. All devices are virtual; no Internet connection is needed for the running POC after dependencies and images are installed.

## Addressing and interfaces

| Subnet | Endpoint and interface | Router interface and address | Default gateway |
|---|---|---|---|
| 10.10.1.0/24 | cdn-client-a, ca0: 10.10.1.10/24 | R1 r1a0: 10.10.1.1/24 | 10.10.1.1 |
| 10.10.2.0/24 | cdn-client-b, cb0: 10.10.2.10/24 | R1 r1b0: 10.10.2.1/24 | 10.10.2.1 |
| 10.10.12.0/30 | R1 r1r2: 10.10.12.1/30 | R2 r2r1: 10.10.12.2/30 | Transit link |
| 10.10.3.0/24 | edge1 cdn0: 10.10.3.10/24 | R2 r2e1: 10.10.3.1/24 | 10.10.3.1 |
| 10.10.4.0/24 | edge2 cdn0: 10.10.4.10/24 | R2 r2e2: 10.10.4.1/24 | 10.10.4.1 |
| 10.10.5.0/24 | edge3 cdn0: 10.10.5.10/24 | R2 r2e3: 10.10.5.1/24 | 10.10.5.1 |
| 10.10.6.0/24 | origin cdn0: 10.10.6.10/24 | R2 srvbr: 10.10.6.1/24, bridge port r2org | 10.10.6.1 |
| 10.10.6.0/24 | cdn-dns dns0: 10.10.6.53/24 | R2 srvbr: 10.10.6.1/24, bridge port r2dns | 10.10.6.1 |

The bridge ports `r2org` and `r2dns` do not need independent IPv4 addresses. Routers have IPv4 forwarding enabled. R1 routes the edge and server subnets through 10.10.12.2. R2 routes 10.10.1.0/24 and 10.10.2.0/24 through 10.10.12.1.

## Services and ports

| Service | Address | Transport and port | Purpose |
|---|---|---|---|
| DNS redirector | 10.10.6.53 | UDP 53 and TCP 53 | Answer A queries for cdn.test |
| Edge HTTP servers | 10.10.3.10, 10.10.4.10, 10.10.5.10 | TCP 80 | Proxy/cache HTTP objects; GET /healthz |
| Origin HTTP server | 10.10.6.10 | TCP 80 | Serve original files and log origin response bytes |
| Connectivity diagnostics | Routed interfaces | ICMP; no TCP/UDP port | Ping and ICMP traceroute |

Clients use temporary source ports. The final routed configuration does not depend on the old localhost ports 8080–8083. `/healthz` is an HTTP path on port 80, not another port.

## Request and response flows

1. A client queries 10.10.6.53 for `cdn.test`. The request crosses R1 and R2. The DNS process examines the querying client's source subnet and returns a healthy edge address with a short TTL (configured as 5 seconds in the demonstrated server).
2. Client A normally receives edge1; client B normally receives edge2. The client opens a TCP connection to the returned address on port 80 and sends HTTP GET.
3. On a cache MISS, the edge creates a separate HTTP connection to 10.10.6.10. This edge-to-origin traffic is routed by R2. The edge stores a cacheable response and sends it to the client with `X-Cache: MISS` and an `X-Edge` identifier.
4. On a fresh cache HIT, the edge serves its stored response and returns `X-Cache: HIT`. That content request does not reach the origin.
5. DNS health checks request each edge's `/healthz`. An unhealthy preferred edge is excluded from new selections. Demonstrated preferences: A uses edge1, then edge3, then edge2; B uses edge2, then edge3, then edge1.
6. A resumed healthy edge becomes eligible again. Existing TCP connections do not migrate between edges, and cached DNS answers may continue to reference an old address until expiry.

DNS returns an address; it does not forward HTTP traffic. Selection is a configured subnet policy with health checks, not measured CPU load or automatic nearest-edge discovery. A successful `/healthz` response confirms the edge HTTP process responds; it does not independently prove origin availability.

## Network delay configuration

The recorded reduced evaluation used 20 ms outgoing delay on both R1 `r1r2` and R2 `r2r1`. This adds approximately 40 ms to a round trip across that link. Recorded outgoing regional delays on R2 were: `r2e1` 5 ms, `r2e2` 15 ms, `r2e3` 30 ms, and `r2org` 80 ms. These regional rules each affect one direction. Observed RTT also includes scheduling and processing time.

For repeated experiments, save `tc qdisc show` output and measured ping RTT for every condition. Keep workload, cache preparation, concurrency and other interfaces fixed when varying one link's delay. Do not label configured one-way delay as measured RTT.

## Configuration responsibility

| Component | File or command responsibility |
|---|---|
| Clients and routers | scripts/01-routing.sh creates namespaces, addresses, routes and forwarding |
| Origin and edge links | scripts/02-connect-servers.sh attaches containers and assigns server-side addresses |
| Repair after container restart | scripts/reconnect-edges.sh and scripts/reconnect-origin.sh restore manual interfaces |
| DNS network | scripts/03-dns-network.sh creates DNS namespace/link and client resolver settings |
| DNS policy | dns/server.py performs health checks and selects addresses |
| Edge caching | edge1/conf.d/default.conf, edge2/conf.d/default.conf, edge3/conf.d/default.conf |
| Origin metrics | origin/metrics/default.conf; demonstrated configuration copied into the running origin container |

Container restart can discard manually attached network interfaces. Nginx reload and Docker pause/unpause are used for configuration changes and failure demonstrations without deliberately rebuilding the topology.
