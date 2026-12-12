# Electric Vehicle Routing Problem with Time Windows (E-VRPTW) & ALNS Optimization Engine

> **Türkçe Özet:** 65 müşteri ve 6 adet 120 kW hızlı DC şarj istasyonu içeren sentetik kentsel lojistik ağı için Karma Tamsayılı Doğrusal Programlama (MILP) formülasyonlu fizibilite doğrulayıcısı, çok operatörlü Uyarlamalı Büyük Komşuluk Arama (ALNS) meta-sezgiseli ve deterministik ara şarj sadeleştirme algoritması.

---

## Problem Definition

Urban commercial fleet electrification requires jointly optimizing **route sequencing**, **hard customer time windows**, **vehicle cargo capacity**, **load-dependent battery state-of-charge (SoC)**, and **en-route 120 kW DC fast charging** decisions.

This engine solves a synthetic 65-customer, 6-DC-station urban distribution instance (`seed=42`, 8,670 kg total demand) under realistic physical & economic constraints:

- **Fleet & Payload:** 1,500 kg max payload per EV (analytical lower bound: $\lceil 8670 / 1500 \rceil = 6$ vehicles).
- **Battery & Consumption:** 80 kWh pack, 15% safety reserve (12.0 kWh floor), load-dependent consumption $\Delta B_{ij} = (0.68 + 0.00020 \cdot \text{load}_{kg}) \cdot d_{ij}$.
- **Fast Charging:** 120 kW DC stations (2.0 kWh/min) charging up to 88% target SoC (70.4 kWh).
- **Distance & Speed:** Haversine distance $\times 1.55$ urban tortuosity factor at 42 km/h average speed.
- **Multi-Component Objective:** Daily fixed vehicle cost + distance cost + electricity cost + CO2e carbon price.

---

## System Architecture

```text
+----------------------------------------------------------------------+
|                instance_generator.py & dataset_65.json               |
|    Synthetic 65-customer + 6 DC station network (seed=42, 8670 kg)   |
+----------------------------------+-----------------------------------+
                                   |
                                   v
+----------------------------------------------------------------------+
|                 models.py (Feasibility & Energy Engine)              |
|  - Hard Time Windows (08:00 - 19:30, 0-690 min)                      |
|  - Payload Capacity (<= 1,500 kg) & Load-Dependent kWh Drain         |
|  - Battery Floor (>= 12 kWh) & 120 kW DC Charging Duration           |
+----------------------------------+-----------------------------------+
                                   |
          +------------------------+------------------------+
          v                                                 v
+-------------------------------+       +------------------------------+
|  alns_solver.py & operators   |       |     benchmarks.py & ga_valid |
|  - Destroy: Random, Shaw,     |       |  - Diesel Clarke-Wright+2opt |
|    Worst Cost, Route Removal  |       |  - EV Nearest Neighbor       |
|  - Repair: Greedy & Regret-2  |       |  - Feasible Intra-Route GA   |
|  - Simulated Annealing +      |       +--------------+---------------+
|    Roulette-Wheel Adaptation  |                      |
|  - Deterministic Station      |                      |
|    Pruning (charge cleanup)   |                      |
+---------------+---------------+                      |
                +------------------+-------------------+
                                   v
+----------------------------------------------------------------------+
|           build_outputs.py & tests/test_consistency.py               |
|  Single-source-of-truth validator -> verified_results.json & CSV/PNG |
+----------------------------------------------------------------------+
```

---

## Verified Benchmark Results

All metrics below are computed by `build_outputs.py` and verified by `tests/test_consistency.py` against `output/verified_results.json` (zero hard constraint violations, 100.0% time-window compliance):

| Method | Technology | Vehicles | Distance (km) | Energy (kWh) | DC Visits | Daily Cost (TL) | Daily CO2e (kg) | Cost Saving vs Diesel | CO2e Reduction |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| Clarke-Wright + 2-opt | Euro-6 Diesel | 7 | 334.66 | — | — | 13,472.26 | 274.42 | Baseline | Baseline |
| Nearest Neighbor | Electric | 7 | 578.08 | 443.88 | 3 | 12,087.57 | 155.36 | 10.28% | 43.39% |
| Feasible Intra-Route GA | Electric | 7 | 574.61 | 440.77 | 3 | 12,045.07 | 154.27 | 10.59% | 43.78% |
| **ALNS + Deterministic Pruning** | **Electric** | **6** | **338.81** | **273.80** | **1** | **8,647.20** | **95.83** | **35.81%** | **65.08%** |

---

## Tech Stack

- **Language:** Python 3.11+
- **Core:** Standard Library (`dataclasses`, `math`, `json`, `csv`, `unittest`)
- **Visualization:** `matplotlib` (route schematic, SoC profile, cost & emissions comparison charts)

---

## Setup & Usage

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
```

Run the independent consistency & feasibility test suite:

```bash
python -m unittest discover -s tests -v
```

Re-evaluate the archived 150-iteration ALNS routes + deterministic recharge pruning and regenerate `output/`:

```bash
python build_outputs.py --mode archived --output-dir output
```

Run a fresh ALNS optimization search from scratch:

```bash
python build_outputs.py --mode solve --iterations 150 --output-dir output_solve
```

---

## Modeling Assumptions & Limitations

- Dataset (`dataset_65.json`) is 100% synthetic (`seed=42`); coordinates represent a synthetic urban grid, and distances use Haversine $\times 1.55$ rather than a live road-routing graph.
- Charging power is constant at 120 kW (no charger queuing or nonlinear CC-CV taper modeled).
- Tariffs, diesel costs, and grid emission factors are scenario assumptions for comparative analysis.
- Six vehicles equals the analytical payload lower bound ($\lceil 8670 / 1500 \rceil = 6$); global optimality of the route sequence is not claimed.
