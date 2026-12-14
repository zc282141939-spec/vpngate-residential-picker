# vpngate-residential-picker

Pick clean residential VPN Gate nodes, ranked and ready to test.

VPN Gate publishes a list of volunteer-run OpenVPN servers. Most of them are
useless for anything that checks IP quality: datacenter exits, overloaded
relays, dead ports. This tool keeps only the ones that look like what they
are — a home broadband line in Japan or Korea — and ranks them so you test
the best candidates first.

## Why this exists

It is the tool behind a daily workflow: screening the public VPN Gate list
for residential exits, TCP-probing them, and building a small set of
candidates to try on a phone. The screening rules come from months of real
use — residential ISP first, hosting/datacenter out, TCP only, speed and
session count as the ranking signal, and a live port check before anything
is trusted.

## Install

Python 3.10+, no third-party packages:

```bash
git clone https://github.com/<you>/vpngate-residential-picker.git
cd vpngate-residential-picker
python3 picker.py --country JP --top 8
```

## Usage

```bash
# Japan only, 8 candidates
python3 picker.py --country JP --top 8 --out candidates.yaml

# Japan + Korea
python3 picker.py --country JP --country KR --top 8

# Skip the TCP probe (faster, keeps unprobed nodes)
python3 picker.py --no-probe
```

Output is a ranked `candidates.yaml`: IP, port, ISP, advertised speed,
current sessions, VPN Gate score, and whether the port answered a TCP
connect. Paste a candidate into your own Mihomo / Clash config and test it
on your own device. A port answering TCP proves the port is open — it says
nothing about tunnel quality, speed, or whether the exit is clean. Test
before trusting.

## How screening works

1. Download the public list from `https://www.vpngate.net/api/iphone/`.
2. Keep TCP servers in the requested countries whose operator is a
   residential broadband ISP (NTT, KDDI, SoftBank, J:COM, So-net, Sony,
   BIGLOBE, Korea Telecom, LG U+, SK Broadband, ...).
3. Drop anything flagged as hosting / datacenter.
4. TCP-probe the port, rank by advertised speed then session count.

## What this tool will never contain

- No credentials. No passwords, tokens, API keys, or subscription links.
  The output holds only public VPN Gate servers.
- No paid front proxy. Users who cannot reach VPN Gate directly (for
  example from mainland China, where direct OpenVPN is blocked) need their
  own front proxy in front of these nodes. That is your setup, not this
  repo's.
- No tracking, no telemetry, no accounts.

## Changelog

- **v0.1.1 (2026-12-14)** — maintenance fix, verified live: the VPN Gate
  HTTPS list endpoint returns an empty reply from some networks, so the
  downloader now falls back to HTTP. The ISP filter was also fixed: the
  list's Operator field is a hostname, not an ISP, so residential
  filtering now uses the ip-api ISP lookup instead (it previously dropped
  every node). Also fixed `--country` being counted twice when given
  explicitly. Tested 2026-12-14: 97 list rows, 21 JP + 31 KR residential
  TCP candidates, top 6 all port-open (Chubu, Sony, SoftBank, LG
  POWERCOMM, KORNET, SK Broadband).

## Roadmap

- **v0.1 (this starter)** — screening + ranked candidate list.
- **v0.1.1** — HTTPS fallback + ISP-filter fix (done, see above).
- **v0.2** — one-click Mihomo subscription output, validated by a real
  import test on a phone.
- **v0.3** — scheduled rescreening, dead-node rotation, and a short
  changelog of what changed each run.

## Status

Honest status: v0.1 is a working starter, not a finished product. The
screening logic is the same approach used daily since December 2026, but
the repo itself is new. It needs real use — people running it, filing
issues, and a few releases — before it is a credible open-source project.
That is the plan: publish it, use it daily, fix what breaks, and only
then use it as the basis for any application.
