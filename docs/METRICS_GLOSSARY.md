# Ground Control — Metrics Glossary

Formal definition of all metrics used across the Ground Control experiment suite.
Every metric listed here has a specified valid range. Values outside the range indicate
a computation error and should be treated as bugs, not results.

**Last updated:** May 2026  
**Related fix:** `EXP_030/simulation.py` `DTNMetrics.record_delivery` — see note on `bulk_miss_%`.

---

## Primary Metrics

### `Use%` / `useful_delivery_%`

**Definition:** fraction of all packets generated that were delivered to a ground station
within their TTL deadline.

$$\text{Use\%} = \frac{|\{p : \text{delivered}(p) \wedge t_\text{delivery}(p) \le t_\text{deadline}(p)\}|}{|\{p : t_\text{deadline}(p) \le T_\text{sim}\}|} \times 100$$

**Valid range:** [0, 100]  
**Notes:**
- Denominator is restricted to packets whose deadline falls within the simulation
  window (`deadline_tick ≤ num_ticks`). Packets created near the end of the
  simulation with long TTLs (e.g., bulk at TTL 900 s) may have deadlines beyond
  the simulation end and are excluded from both numerator and denominator.
- This is the **main KPI** of the entire experiment suite.

---

### `useful_command_%`

**Definition:** fraction of command packets with deadline within the sim window that
were delivered on time.

$$\text{useful\_command\_\%} = \frac{|\text{cmd delivered within deadline and within sim}|}{|\text{cmd with deadline} \le T_\text{sim}|} \times 100$$

**Valid range:** [0, 100]  
**Priority:** command packets are priority 0 (highest). Under admission control, bulk
and telemetry are dropped before commands.  
**SLA target (EXP-048):** ≥ 99.5%

---

### `useful_telemetry_%`

**Definition:** as `useful_command_%` for telemetry class (priority 1).

**Valid range:** [0, 100]  
**TTL:** 300 s (10 ticks at 30 s/tick)

---

### `useful_bulk_%`

**Definition:** as `useful_command_%` for bulk class (priority 2, lowest).

**Valid range:** [0, 100]  
**TTL:** 900 s (30 ticks at 30 s/tick)  
**Known historical issue:** In results files from EXP-040 (pre-fix), values slightly above
100% were recorded (e.g., 106.29%). This caused `bulk_miss_%` to appear negative. See
below.

---

### `bulk_miss_%`

**Definition:** fraction of bulk-class packets not delivered within deadline.

$$\text{bulk\_miss\_\%} = 100 - \text{useful\_bulk\_\%}$$

**Valid range:** [0, 100]  
**Never negative.** A negative value indicates a computation bug.

**Root cause of historical negative values (fixed May 2026):**  
In `EXP_030/simulation.py`, `DTNMetrics.record_delivery` counted a packet as
"delivered within deadline" (numerator) whenever `tick ≤ deadline_tick` — even if
`deadline_tick > num_ticks`. However, the denominator (`deadline_in_sim`) only counted
packets with `deadline_tick ≤ num_ticks`. The mismatch caused:

```
useful_bulk_% = delivered_within_deadline_bulk / deadline_in_sim_bulk * 100
             > 100%  when some delivered packets had deadline_tick > num_ticks
```

**Fix:** `record_delivery` now guards the per-type counter with:
```python
within_and_eligible = within and (pkt.deadline_tick <= self.num_ticks)
```
This aligns numerator and denominator. A defensive `max(0, min(100, ...))` clip
was also added in `EXP_040/simulation.py` as a secondary safeguard (matching
the pattern already present in `EXP_041/simulation.py`).

**Interpretation:**  
- `bulk_miss_%` = 0%: all eligible bulk delivered on time (very high efficiency)  
- `bulk_miss_%` = 50%: half of bulk dropped/expired — typical in stressed regimes  
- `bulk_miss_%` > 70%: system is heavily overloaded for bulk class

---

### `worst_quarter_drop_%`

**Definition:** the maximum drop rate observed across four 25-minute windows of the
simulation (Q1: 0–25 min, Q2: 25–50 min, Q3: 50–75 min, Q4: 75–100 min).

$$\text{worst\_quarter} = \max_{q \in \{Q1,Q2,Q3,Q4\}} \frac{\text{drops in quarter } q}{\text{generated in quarter } q} \times 100$$

**Valid range:** [0, 100]  
**SLA target (EXP-048):** < 0.5%  
**Notes:** This metric captures worst-case temporal behavior, which may differ
significantly from the average. In EXP-044, the Q4 drop rate reached 85.78%
while the average was much lower. It is the preferred SLA metric for mission-critical
command delivery.

---

### `packet_delivery_ratio` / `pdr_%`

**Definition:** total packets delivered (any class, any latency) / total generated.

$$\text{PDR} = \frac{\text{delivered}}{\text{generated}}$$

**Valid range:** [0, 1] (or [0%, 100%] when expressed as `pdr_%`)  
**Notes:** Does not account for deadline compliance. A packet delivered 1 tick before
its TTL expires counts identically to one delivered in 1 hop. For SLA analysis,
prefer `useful_command_%` or `Use%`.

---

## Secondary Metrics

### `avg_latency_ms` / `p95_latency_ms` / `p99_latency_ms`

Delivery latency in milliseconds. `p95`/`p99` are quantile estimates.

**Valid range:** [0, TTL_ms] for within-deadline packets.  
**Note:** Latency includes both propagation delay and queueing delay (wait ticks in buffer).

---

### `buffer_occupancy` / `mean_buffer_occupancy_per_sat`

Average number of packets buffered per satellite, averaged over all ticks.

**Valid range:** [0, BUFFER_CAP]  
**High values (> 80% of cap):** indicate risk of buffer overflow drops.

---

### `gateway_load_gini`

Gini coefficient of per-gateway packet load distribution. 0 = perfectly balanced, 1 = all load on one GW.

**Valid range:** [0, 1]

---

### `percent_links_saturated`

Fraction of ISL links with utilization > 95% in a given tick, averaged over all ticks.

**Valid range:** [0, 100]

---

### `admission_drops_bulk` / `admission_drops_telemetry` / `admission_drops_command`

Packets dropped by the admission control policy (before entering the buffer) per class.

**Valid range:** [0, ∞)  
**Expected:** `admission_drops_command` = 0 in all well-tuned configurations.

---

### `token_bucket_drops`

Packets dropped at the gateway level due to token bucket rate limiting.

**Valid range:** [0, ∞)

---

### `contact_fraction` / `geometric_ceiling_%`

Fraction of simulation ticks during which a satellite has direct LOS contact with at
least one gateway (without routing). This is the theoretical upper bound for direct
(non-DTN) delivery.

**Valid range:** [0, 100]  
**Insight from EXP-044:** DTN multi-hop amplifies the geometric ceiling by +32 pp
on average (OneWeb topology, 16 GW, 3 000 km range).

---

## Differential Metrics (prefixed `delta_`)

Metrics whose name starts with `delta_` are **differences relative to a baseline** and
may legitimately be negative.

| Metric | Definition |
|:-------|:-----------|
| `delta_pp` | Change in percentage points vs baseline |
| `bulk_miss_delta_pp` | `bulk_miss_%_policy − bulk_miss_%_baseline` |
| `useful_delta_pp` | `useful_delivery_%_policy − useful_delivery_%_baseline` |

**Negative `delta_` values** indicate the policy or configuration performed *worse* than
baseline for that metric. This is expected and informative (e.g., command replication
in EXP-013: `delta_pp = −4.5 pp`).

---

## Metric Bounds Summary

| Metric | Min | Max | Notes |
|:-------|:---:|:---:|:------|
| `Use%` | 0 | 100 | |
| `useful_command_%` | 0 | 100 | |
| `useful_telemetry_%` | 0 | 100 | |
| `useful_bulk_%` | 0 | 100 | See fix note above |
| `bulk_miss_%` | 0 | 100 | Never negative |
| `worst_quarter_drop_%` | 0 | 100 | |
| `packet_delivery_ratio` | 0 | 1 | |
| `pdr_%` | 0 | 100 | |
| `gateway_load_gini` | 0 | 1 | |
| `contact_fraction` | 0 | 100 | |
| `delta_*` | −100 | +100 | Differential — may be negative |
| `avg_latency_ms` | 0 | ∞ | |
| `p95_latency_ms` | 0 | ∞ | |
| `admission_drops_*` | 0 | ∞ | |

---

## Test Coverage

The invariant `useful_%` ∈ [0,100] and `bulk_miss_%` ≥ 0 are verified in:

```
ground_control_mvp/tests/test_metrics_bounds.py
```

Three test classes:
- `TestExp030DTNMetricsBounds` — unit tests on `DTNMetrics` class (importlib of EXP_030)
- `TestExp040BulkMissFormula` — parametric tests on the EXP_040 clip formula
- `TestMvpSimulatorMetricBounds` — integration test on the MVP simulator
