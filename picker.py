#!/usr/bin/env python3
"""Pick clean residential VPN Gate nodes and emit a Mihomo subscription.

Standalone starter for the vpngate-residential-picker project.
Only the Python standard library is needed.

What it does
------------
1. Downloads the public VPN Gate server list (volunteer-run OpenVPN servers).
2. Keeps TCP servers in Japan / Korea whose ISP is a residential broadband
   provider (NTT, KDDI, SoftBank, J:COM, So-net, ...) and drops anything
   flagged as hosting / datacenter.
3. TCP-probes each candidate port and ranks survivors by advertised speed
   and current session count.
4. Writes a ranked candidate list (YAML) you can paste into your own
   Mihomo / Clash config. A one-click subscription emitter is the next
   step; it needs one real-device import test before it can be trusted.

What it deliberately does NOT do
---------------------------------
- No credentials of any kind are read, stored, or emitted. The generated
  subscription contains only public VPN Gate servers.
- No paid front proxy / airport subscription is bundled. Users who cannot
  reach VPN Gate directly (e.g. from mainland China) must add their own
  front proxy in front of the generated proxies; see README.md.
- It does not connect to any VPN server. Probing is a plain TCP connect
  to check the port is open; it proves nothing about tunnel quality.
  Test the chosen node on your own device before trusting it.

Usage
-----
    python3 picker.py --country JP --top 8 --out candidates.yaml

Options
-------
    --country   JP and/or KR (repeatable), default: JP
    --top       nodes per country in the output, default: 8
    --out       output YAML path, default: candidates.yaml
    --no-probe  skip the TCP probe (faster; keeps unprobed nodes)

Exit codes: 0 = subscription written, 1 = no eligible node found,
2 = the public list could not be downloaded.
"""

import argparse
import base64
import csv
import io
import json
import re
import socket
import sys
import urllib.request

LIST_URL = "https://www.vpngate.net/api/iphone/"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"

# Residential broadband ISPs, matched against the ISP / operator strings
# the public list reports. Datacenter / hosting ASNs are never listed here.
RESIDENTIAL_ISPS = {
    "JP": ["NTT", "OPEN COMPUTER NETWORK", "KDDI", "DION", "SOFTBANK",
           "JCOM", "JUPITER TELECOMMUNICATION", "SO-NET", "SONY NETWORK",
           "BIGLOBE", "OPTAGE", "K-OPTICOM", "TOKAI",
           "CHUBU TELECOMMUNICATIONS"],
    "KR": ["KOREA TELECOM", "KORNET", "SK BROADBAND", "LG U+",
           "LG UPLUS", "LG POWERCOMM", "LG DACOM", "LG HELLOVISION"],
}

# Best-effort ISP check without an API key: the public list itself reports
# the operator; ip-api.com is used only to confirm hosting / proxy flags.
IP_API_BATCH = "http://ip-api.com/batch?fields=query,status,proxy,hosting,isp,org,as,countryCode,city"


def fetch_server_list():
    # vpngate.net's HTTPS endpoint intermittently returns an empty reply
    # from some networks (observed 2026-12-14 from a datacenter VM);
    # plain HTTP works from the same network, so fall back to it.
    # The list itself is public data, no credentials are involved.
    last_exc = None
    for url in (LIST_URL, LIST_URL.replace("https://", "http://")):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                text = resp.read().decode("utf-8", errors="ignore")
            break
        except Exception as exc:  # noqa: BLE001 - try the next URL
            last_exc = exc
    else:
        raise last_exc
    lines = [ln for ln in text.splitlines() if ln and not ln.startswith("*")]
    if lines:
        lines[0] = lines[0].lstrip("#")
    return list(csv.DictReader(io.StringIO("\n".join(lines))))


def parse_config(config_b64):
    try:
        cfg = base64.b64decode(config_b64).decode("utf-8", "replace")
    except Exception:
        return None
    remote = re.search(r"^remote\s+(\S+)\s+(\d+)", cfg, re.M)
    proto = re.search(r"^proto\s+(\w+)", cfg, re.M)
    if not remote:
        return None
    return {
        "host": remote.group(1),
        "port": int(remote.group(2)),
        "proto": proto.group(1).lower() if proto else None,
        "config_b64": config_b64,
    }


def tcp_probe(ip, port, timeout=6):
    sock = socket.socket()
    sock.settimeout(timeout)
    try:
        sock.connect((ip, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def check_hosting_flags(ips):
    """Return {ip: {hosting, proxy, isp, ...}}; empty dict on any failure."""
    if not ips:
        return {}
    body = json.dumps([{"query": ip} for ip in ips]).encode()
    req = urllib.request.Request(
        IP_API_BATCH, data=body,
        headers={"Content-Type": "application/json", "User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode())
    except Exception:
        return {}
    return {x.get("query"): x for x in data if isinstance(x, dict)}


def screen(rows, countries):
    pools = {c: {} for c in countries}
    for row in rows:
        country = row.get("CountryShort")
        if country not in pools:
            continue
        ip = row.get("IP")
        if not ip:
            continue
        try:
            score = int(row["Score"])
            sessions = int(row["NumVpnSessions"])
            speed_mbps = int(row["Speed"]) / 1e6
        except (TypeError, ValueError):
            continue
        parsed = parse_config(row.get("OpenVPN_ConfigData_Base64", ""))
        if not parsed or parsed["proto"] != "tcp":
            continue
        # NOTE: the public list's Operator field is a hostname/owner
        # ("DESKTOP-... 's owner"), not the ISP, so ISP filtering
        # happens later in main(), using the ip-api lookup. Filtering
        # here on Operator would drop every node (fixed 2026-12-14).
        cand = {"country": country, "ip": ip, "hostname": row.get("HostName"),
                "operator": row.get("Operator"), "score": score,
                "sessions": sessions, "speed_mbps": round(speed_mbps, 1),
                "port": parsed["port"], "config_b64": parsed["config_b64"]}
        if ip not in pools[country] or score > pools[country][ip]["score"]:
            pools[country][ip] = cand
    return pools


def to_candidates_yaml(nodes):
    out = ["# Ranked VPN Gate residential candidates.",
           "# Public servers only. No credentials inside.",
           "# Test each node on your own device before trusting it.",
           "# 'port_open' is a plain TCP connect check, not a tunnel test.",
           "candidates:"]
    for node in nodes:
        out.append(f"  - name: VG-{node['country']}-{node['ip']}")
        out.append(f"    ip: {node['ip']}")
        out.append(f"    port: {node['port']}")
        out.append(f"    protocol: tcp")
        out.append(f"    isp: {node.get('isp') or node['operator']}")
        out.append(f"    country: {node['country']}")
        out.append(f"    advertised_mbps: {node['speed_mbps']}")
        out.append(f"    sessions: {node['sessions']}")
        out.append(f"    vpngate_score: {node['score']}")
        out.append(f"    port_open: {node['port_open']}")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--country", action="append", default=None,
                    help="country to include (repeatable, e.g. --country JP --country KR)")
    ap.add_argument("--top", type=int, default=8,
                    help="nodes per country in the output")
    ap.add_argument("--out", default="candidates.yaml")
    ap.add_argument("--no-probe", action="store_true",
                    help="skip the TCP port probe")
    args = ap.parse_args()
    countries = [c.upper() for c in (args.country or ["JP"])]

    try:
        rows = fetch_server_list()
    except Exception as exc:
        print(f"could not download the VPN Gate list: {exc}", file=sys.stderr)
        return 2
    print(f"list rows: {len(rows)}")

    pools = screen(rows, countries)
    all_ips = [ip for c in countries for ip in pools[c]]
    flags = check_hosting_flags(all_ips)

    chosen = []
    for country in countries:
        cands = []
        for ip, cand in pools[country].items():
            info = flags.get(ip, {})
            # NOTE: ip-api marks every VPN Gate exit as proxy=True, so
            # proxy is not a useful filter here; hosting + ISP are.
            if info.get("hosting") is True:
                continue
            isp = (info.get("isp") or "").upper()
            cand["isp"] = info.get("isp") or cand["operator"]
            # ISP is the only reliable residential signal in the list.
            # When ip-api answered, require a residential ISP; when it
            # did not answer, keep the node (marked by its operator).
            if isp and not any(k in isp for k in RESIDENTIAL_ISPS[country]):
                continue
            cands.append(cand)
        cands.sort(key=lambda x: (-x["speed_mbps"], x["sessions"]))
        for cand in cands[:args.top]:
            if args.no_probe:
                cand["port_open"] = None
            else:
                cand["port_open"] = tcp_probe(cand["ip"], cand["port"])
                if not cand["port_open"]:
                    continue
            chosen.append(cand)
        print(f"{country}: {len(cands)} residential TCP candidates, "
              f"kept {len([c for c in chosen if c['country'] == country])}")

    if not chosen:
        print("no eligible node found", file=sys.stderr)
        return 1
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(to_candidates_yaml(chosen))
    print(f"wrote {args.out} with {len(chosen)} nodes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
