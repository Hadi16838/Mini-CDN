# Mini CDN

A routed POC of DNS-based request selection and Nginx edge caching. Two client subnets reach three edge caches and an origin through two Linux routers. Python dnslib chooses a healthy edge using the client's source subnet. All components run inside one Ubuntu VM.

Repository: https://github.com/Hadi16838/Mini-CDN

## Submission status

The implementation and a reduced evaluation have been demonstrated. `Technical_Report_DRAFT.pdf` describes verified existing results and missing evidence. It is not the final submission report. The required three-condition, three-run evaluation, real packet captures and annotated screenshots, approved proposal PDF and demo-video link must be supplied before marking the submission complete. No data has been generated to replace missing experiments.

See `Architecture.md`, `AI_USE.md`, `Evaluation_Preliminary.csv`, `Observed_Results.md`, `Packet_Evidence_Guide.md`, `Evaluation_Method.md` and `Demo_Script.md`.

## Dependencies

Use Ubuntu with administrator access, Docker Engine and the Docker Compose plugin. Internet access is needed to install packages and pull the image; the running POC is local.

```bash
sudo apt update
sudo apt install -y python3 python3-dnslib iproute2 iputils-ping traceroute curl dnsutils util-linux wireshark tshark tcpdump
docker --version
docker compose version
python3 -c 'import dnslib; print("dnslib ready")'
```

Commands use `sudo docker`, so Docker-group membership is not required. Capture uses privileged dumpcap; open the Wireshark graphical reader as your normal user. Record OS, Python, Docker, Compose and Nginx versions. The image tag `nginx:stable-alpine` moves; retain its image ID/digest for exact reproduction.

## Important files

| Path | Role |
|---|---|
| compose.yaml | Origin and three edge containers with network_mode none |
| scripts/01-routing.sh | Client/router namespaces, addresses, forwarding and static routes |
| scripts/02-connect-servers.sh | First attachment of origin and edge links |
| scripts/03-dns-network.sh | DNS namespace and client resolver settings |
| scripts/reconnect-origin.sh, scripts/reconnect-edges.sh | Repair manual container interfaces after restart |
| dns/server.py | DNS listeners, subnet policy and HTTP health monitor |
| edgeN/conf.d/default.conf | Active configuration for edge N |
| origin/metrics/default.conf | Origin configuration copied into the container |
| scripts/04-generate-content.py | Recreate 1,000 equal-sized SVG/JavaScript objects |
| scripts/05-generate-workload.py | Generate seeded Zipf request CSVs |
| scripts/06-run-workload.py, scripts/07-run-parallel.py | Sequential worker and parallel workload coordinator |
| scripts/08-capture-evidence.py | Real DNS, MISS/HIT and failure demonstration capture |
| scripts/09-repeat-evaluation.py | Repeated paired experiments and statistical aggregation |

The edgeN/default.conf, edgeN/routed.conf and compose.before-*.yaml files are historical backups. DNS is a Python namespace process, not a Compose service. The containers use an existing Nginx image; no custom Dockerfile is required.

## Clean startup

Run from the project root on a clean VM or after a full reboot. The setup scripts deliberately stop when their interfaces/namespaces already exist. For a saved or partially running lab, use the recovery section instead.

```bash
git clone https://github.com/Hadi16838/Mini-CDN.git
cd Mini-CDN
python3 scripts/04-generate-content.py
sudo docker compose up -d
sudo bash scripts/01-routing.sh
sudo bash scripts/02-connect-servers.sh
sudo bash scripts/03-dns-network.sh
sudo docker compose exec -T origin sh -c \
  'cat > /etc/nginx/conf.d/default.conf' < origin/metrics/default.conf
sudo docker compose exec --interactive=false -T origin nginx -t
sudo docker compose exec --interactive=false -T origin nginx -s reload
```

Set the delay profile used by the recorded reduced evaluation:

```bash
sudo ip netns exec cdn-r1 tc qdisc replace dev r1r2 root netem delay 20ms
sudo ip netns exec cdn-r2 tc qdisc replace dev r2r1 root netem delay 20ms
sudo ip netns exec cdn-r2 tc qdisc replace dev r2e1 root netem delay 5ms
sudo ip netns exec cdn-r2 tc qdisc replace dev r2e2 root netem delay 15ms
sudo ip netns exec cdn-r2 tc qdisc replace dev r2e3 root netem delay 30ms
sudo ip netns exec cdn-r2 tc qdisc replace dev r2org root netem delay 80ms
```

Start DNS in a dedicated terminal and leave it running:

```bash
sudo ip netns exec cdn-dns python3 -u dns/server.py
```

In another terminal, from the project root:

```bash
sudo docker compose ps
sudo ip -n cdn-r1 route
sudo ip -n cdn-r2 route
sudo ip netns exec cdn-client-a traceroute -n -I -m 5 -w 1 10.10.3.10
sudo ip netns exec cdn-client-a dig @10.10.6.53 cdn.test A +short
sudo ip netns exec cdn-client-b dig @10.10.6.53 cdn.test A +short
sudo ip netns exec cdn-client-a curl --noproxy '*' --max-time 10 -i http://cdn.test/cache-test.txt
```

Normal answers: A gets 10.10.3.10; B gets 10.10.4.10. The traceroute crosses 10.10.1.1 and 10.10.12.2. A new cache entry reports MISS and a subsequent fresh cached request HIT; old entries can report EXPIRED. The capture helper creates a unique filename for an unambiguous MISS/HIT demonstration.

## Resume and repair

If VirtualBox saved the machine state, resume it and verify services first. Do not recreate working namespaces. If namespaces and R2 srvbr exist but containers were restarted:

```bash
sudo docker compose up -d
sudo bash scripts/reconnect-origin.sh
sudo bash scripts/reconnect-edges.sh
```

Reapply delay rules on recreated interfaces. Reinstall the origin metrics configuration after container recreation. Start DNS again only if its process is absent. If all namespaces disappeared after reboot, use clean startup. Use pause/unpause for simulated failure: restart may discard the manual network interface. Test and reload Nginx for configuration changes.

## Capture and evaluation

With the lab running:

```bash
sudo python3 scripts/08-capture-evidence.py
```

Timestamped .pcapng, .json and .capture.log files are saved at the repository root. Inspect the capture log for drops, then follow Packet_Evidence_Guide.md to take real Wireshark screenshots.

Generate missing workloads using scripts/05-generate-workload.py with `--requests 10000 --alpha 0.6 --seed 42`, then repeat for alpha 0.8 and 1.0. The alpha 1 filename is zipf-a1-n10000-s42.csv.

```bash
sudo python3 scripts/09-repeat-evaluation.py --requests 1000 --runs 3 --delays 0 20 50 --alpha 0.8 --cache-percent 20
```

This is explicitly a reduced 1,000-request evaluation. Use `--requests 10000` for the original request count. The original scenario additionally asks for alpha 0.6/0.8/1 and capacities 5/20/50 percent; a single alpha/capacity invocation does not complete that matrix. Retain every actual run; do not claim unperformed combinations.

The helper creates empty cache paths/zones per trial, reloads Nginx, runs an origin comparison, pauses edge1 after half the CDN requests complete and measures recovery with separate probes during the second half. It restores original edge configurations and transit qdiscs during cleanup. Existing regional qdiscs remain fixed and are recorded. Interrupt with Ctrl+C and wait for cleanup. Emergency recovery: unpause edge1, restore edge configs from the run's backups directory, test/reload Nginx and restore transit qdiscs from the saved before files.

Results under results/repeated-* include per-request CSVs, tagged origin logs, ping/qdisc evidence and aggregate.csv with mean and sample standard deviation across trials. Fewer than three valid runs for a metric is incomplete evidence. Worker shards are not independent experimental repetitions. See Evaluation_Method.md.

## Limitations

Health checks test edge HTTP responsiveness, not origin reachability or CPU load. Selection is a configured subnet policy. HTTP is unencrypted on TCP 80. Each benchmark request opens a new connection; it does not model browser pooling. CDN timings include DNS resolution while origin uses its IP. Offload byte counts cover response bodies, excluding protocol headers. Nginx max_size is enforced asynchronously and includes metadata. The current config does not enable proxy_cache_revalidate. Video content segments are omitted; the required demonstration video is a separate deliverable.

## Preserve and stop

Saving VM state preserves processes and namespaces. For a deliberate shutdown, stop DNS with Ctrl+C, save results, run `sudo docker compose stop` and shut down Ubuntu. A full reboot requires recreating namespaces. Copy out results and evidence before deleting anything.

## References

- https://nginx.org/en/docs/http/ngx_http_proxy_module.html
- https://docs.docker.com/reference/cli/docker/compose/exec/
- https://www.wireshark.org/docs/man-pages/dumpcap.html
