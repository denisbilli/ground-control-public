# Ground Control — LEO Network Policy Simulator

[![pytest](https://github.com/denisbilli/ground-control-public/actions/workflows/pytest.yml/badge.svg)](https://github.com/denisbilli/ground-control-public/actions/workflows/pytest.yml)

> **Research demo repository.** This repository accompanies the whitepaper
> *"Ground Control: Falsification-Driven Design of LEO Satellite Network Policies"*
> and contains a reproducible simulation engine with selected results.
>
> This is **not** the full private research repository. Advanced optimisation
> modules, the complete 50-experiment suite, and commercial scoring components
> are intentionally excluded. See [What is not included](#what-is-not-included).

[![License: PolyForm NC 1.0](https://img.shields.io/badge/License-PolyForm_NC_1.0-lightgrey.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/)

---

## What is Ground Control?

Ground Control is a discrete-time simulation engine for LEO satellite network
**policy analysis**. It models a Walker-Star constellation with RF and laser
inter-satellite links (ISL), a configurable set of ground stations, per-satellite
packet buffers with TTL expiry, and four routing policies:

| Policy | Description |
|:-------|:------------|
| `direct` | Deliver only on same-step satellite–ground contact. No packet carry-over between simulation steps. |
| `dtn` | DTN store-and-forward: buffer packets, retry on next ground contact. |
| `greedy_mesh` | Forward toward nearest ground station via available ISL hops. |
| `topology_gateway` | Dynamic gateway election + shortest-path ISL routing. |

The engine computes paper-aligned metrics per traffic class (`command`, `telemetry`,
`bulk`): `useful_*_pct`, `bulk_miss_pct`, `drop_pct`, `ttl_drop_pct`,
`worst_quarter_drop_pct`, and standard PDR / latency / hop-count KPIs.

---

## Key results (from the whitepaper)

| Finding | Result | Experiment |
|:--------|:------:|:----------:|
| DTN store-and-forward over baseline in stressed-radio regime | **+76 pp** | EXP-008 |
| "Smart" routing (congestion-aware, deadline-aware, oracle) over vanilla DTN | **< 0.5 pp** | EXP-009–011 |
| Reducing gateways from 12 to 10 (−2 GW) | **−9.3 pp** command delivery | EXP-050 |
| Reducing gateways from 12 to 4 | **−49.9 pp** command delivery | EXP-050 |
| Buffer sensitivity 25→200 pkt/sat | **< 0.3 pp** difference | EXP-050 |
| Laser ISL advantage over radio at same topology | **+15 pp** (not +35 pp) | EXP-022 |

**The dominant insight:** in validated OneWeb/TLE stress tests, gateway count is the
dominant robustness stressor. Across the broader experimental path, DTN policy remains
the largest gain contributor from baseline to optimized configuration — every gateway
removed is irreversible geometric coverage loss that no routing sophistication can
compensate.

See [paper/PAPER.pdf](paper/PAPER.pdf) for full methodology, falsification
protocol, and all 50 experiments.

---

## Quick start

```bash
git clone https://github.com/denisbilli/ground-control-public.git
cd ground-control-public
python -m venv .venv && source .venv/bin/activate   # macOS / Linux
pip install -e ".[dev]"
```

**Run a single simulation:**
```bash
ground-control run \
    --scenario examples/oneweb_demo.json \
    --out runs/demo_run
# → runs/demo_run/summary.json
```

**Compare multiple policies:**
```bash
ground-control compare \
    --scenario examples/oneweb_demo.json \
    --policies direct,dtn,topology_gateway \
    --out runs/demo_compare
# → runs/demo_compare/compare.json
```

**Quick demo (bash script):**
```bash
chmod +x demo.sh && ./demo.sh
```

Output `summary.json` includes all paper-compatible metrics:

```json
{
  "policy": "topology_gateway",
  "packet_delivery_ratio": 0.9951,
  "useful_bulk_pct": 99.51,
  "bulk_miss_pct": 0.49,
  "drop_pct": 0.0,
  "worst_quarter_drop_pct": 0.0,
  "bottleneck": "missing_ground_visibility"
}
```

---

## Scenario format

Scenarios are JSON files describing the constellation, ground stations, link model,
routing policy, and traffic model. See
[examples/oneweb_demo.json](examples/oneweb_demo.json) for a
60-satellite / 12-gateway OneWeb-inspired reference scenario.

**Priority vocabulary:** `command` > `telemetry` > `bulk`. Legacy aliases
(`critical`→`command`, `high`→`telemetry`, `normal`/`low`→`bulk`) are normalised
automatically at load time — existing scenario files do not need to be updated.

**`allow_store_and_forward` semantics:**

- `true`: packets survive across simulation steps (full DTN carry-over)
- `false` *or* policy `direct`: packets not delivered within the step they were
  generated are dropped at step end. This is "no carry-over across steps", not
  "no buffer at all" — a packet may still transit through a buffer and be
  delivered within the same step.

The `direct` policy always forces `allow_store_and_forward=false` regardless of
the JSON value.

---

## Repository structure

```
ground-control-public/
│
├── paper/
│   ├── PAPER.pdf              # Full whitepaper
│   └── figures/               # Figures generated from private repository (PNG, 300 DPI)
│
├── ground_control/            # Core simulation engine (pip-installable)
│   ├── models.py              # Datamodel: Scenario, Satellite, Packet, ...
│   ├── dtn.py                 # DTN buffer + PRIORITY_ORDER + normalize_priority()
│   ├── metrics.py             # Metric computation + bottleneck classification
│   ├── simulator.py           # Discrete-time simulation loop
│   ├── routing.py             # Routing policies (direct / dtn / greedy_mesh / topology_gateway)
│   ├── topology.py            # Link building, satellite graph (networkx)
│   ├── scenario_loader.py     # JSON → Scenario with validation and priority normalisation
│   └── cli.py                 # CLI entry point (run / compare)
│
├── examples/
│   └── oneweb_demo.json       # 60-sat / 12-GW OneWeb-inspired scenario
│
├── docs/
│   └── METRICS_GLOSSARY.md    # Definition of all output metrics
│
├── tests/
│   └── test_core.py           # Invariant tests: bounds, policy semantics, normalisation
│
├── demo.sh                    # Quick comparison demo
├── pyproject.toml             # pip-installable package
└── LICENSE                    # PolyForm Noncommercial 1.0.0
```

---

## What is not included

This repository is a **research demo**, not the full private codebase. The
following components are intentionally excluded:

| Component | Reason not included |
|:----------|:--------------------|
| Full experiment suite (EXP-001 → EXP-050) | Core research asset; 50 incremental experiments with all intermediate results and methodology |
| Advanced gateway placement optimiser | Candidate commercial component |
| OAT/Sobol sensitivity sweep pipeline | Research infrastructure with commercial potential |
| Operational report generation | Client engagement tooling |
| SLA scoring + risk register | Commercial scoring logic |
| Multi-seed statistical comparison | Advanced analysis infrastructure |
| Detailed product roadmap | Business-sensitive |

The paper ([paper/PAPER.pdf](paper/PAPER.pdf)) documents all results and
methodology. The simulation engine included here is sufficient to reproduce
the scenario structure and verify the metric semantics.

---

## Relationship to the paper

The simulator in this repository uses a **synthetic orbital model** (circular
Walker-Star orbit, fixed initial phase, no SGP4 propagation). Experiments
EXP-040 → EXP-050 in the full research repository use **real OneWeb TLE data
+ SGP4**, which produces different absolute numbers.

The MVP simulator is appropriate for:
- Understanding the simulation methodology and policy semantics
- Running your own scenario variations and sensitivity checks
- Verifying metric definitions and invariants

It is **not** directly comparable to the paper's quantitative results (e.g.,
"84.07% useful_command_pct" from EXP-050), which require real orbital data.

---

## Reproducibility note

The model is deterministic given a fixed `random_seed` in the scenario JSON.
Some figures were generated from the full private repository, including experiments
based on synthetic Walker-Star scenarios and real OneWeb TLE + SGP4 runs; they are
not reproducible from this demo simulator alone.

---

## Citation

If you use this software, please cite it as:

```
Denis Billi, "Ground Control — Falsification-Driven Design of LEO Satellite Network Policies",
Technical Report, May 2026. https://github.com/denisbilli/ground-control-public
```

Preferred machine-readable citation metadata is available in [CITATION.cff](CITATION.cff).

---

## License

**Code:** [PolyForm Noncommercial License 1.0.0](LICENSE) — free for personal,
academic, and research use. Commercial use requires written permission.

**Paper and figures:** [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/)

© 2025–2026 Denis Billi

For collaboration, research access, or commercial licensing enquiries, open an
issue or contact the repository owner directly.
