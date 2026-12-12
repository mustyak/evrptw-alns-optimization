"""
PROJECT EVRPTW - Benchmark Comparison Engine
Baseline solvers (Diesel Clarke-Wright and EV Nearest Neighbor).
Run build_outputs.py for actual end-to-end verified results.
"""

import copy
import json
import math
import os
import random
import time
from typing import List, Dict, Tuple
import config
from models import ProblemInstance, FeasibilityChecker, build_nearest_neighbor_solution
import alns_operators
import alns_solver


# =====================================================================
# 1. CONVENTIONAL DIESEL FLEET VRP (REFERENCE)
# =====================================================================
def solve_diesel_vrp(instance: ProblemInstance, checker: FeasibilityChecker) -> Dict:
    """
    Solves traditional Vehicle Routing Problem with Time Windows for ICE Diesel Fleet.
    No battery capacity or charging station constraints.
    Uses Clarke-Wright Savings heuristic followed by 2-opt intra-route improvement.
    """
    depot = 0
    customers = list(instance.customer_ids)

    # Initial individual routes: [0, c, 0] for all customers
    routes = [[0, c, 0] for c in customers]

    # Calculate Clarke-Wright savings: s_ij = d(0, i) + d(0, j) - d(i, j)
    savings = []
    for i in customers:
        for j in customers:
            if i != j:
                s_ij = instance.dist(0, i) + instance.dist(0, j) - instance.dist(i, j)
                savings.append((s_ij, i, j))
    savings.sort(key=lambda x: x[0], reverse=True)

    # Merge routes based on savings while respecting payload capacity and time windows
    for s_val, i, j in savings:
        r_i_idx, r_j_idx = None, None
        for idx, r in enumerate(routes):
            if r[-2] == i and r_i_idx is None:
                r_i_idx = idx
            if r[1] == j and r_j_idx is None:
                r_j_idx = idx

        if r_i_idx is not None and r_j_idx is not None and r_i_idx != r_j_idx:
            merged = routes[r_i_idx][:-1] + routes[r_j_idx][1:]
            ev = checker.evaluate_route(merged, is_diesel=True)
            if ev.cap_violation_kg <= 1e-6 and ev.tw_violation_min <= 1e-6:
                routes[r_i_idx] = merged
                routes.pop(r_j_idx)

    # Apply 2-opt local search on each route
    improved_routes = []
    for r in routes:
        best_r = list(r)
        improved = True
        while improved:
            improved = False
            best_cost = checker.evaluate_route(best_r, is_diesel=True).total_cost_tl
            for i in range(1, len(best_r) - 2):
                for j in range(i + 1, len(best_r) - 1):
                    new_r = best_r[:i] + list(reversed(best_r[i:j+1])) + best_r[j+1:]
                    ev_new = checker.evaluate_route(new_r, is_diesel=True)
                    if ev_new.is_feasible and ev_new.total_cost_tl < best_cost - 1e-3:
                        best_r = new_r
                        best_cost = ev_new.total_cost_tl
                        improved = True
                        break
                if improved:
                    break
        improved_routes.append(best_r)

    val = checker.validate_solution(improved_routes, is_diesel=True)
    return {
        "method": "Geleneksel Dizel Filolu VRP (Referans)",
        "technology": "İçten Yanmalı Motorlu (Dizel) Ticari Araç",
        "num_vehicles": val["num_vehicles"],
        "total_distance_km": val["total_distance_km"],
        "total_fuel_liters": round(val["total_distance_km"] * 0.28, 2),
        "total_energy_kwh": 0.0,
        "total_station_visits": 0,
        "total_co2_kg": val["total_co2_emissions_kg"],
        "total_cost_tl": val["total_cost_tl"],
        "tw_compliance_rate_pct": val["tw_compliance_rate_pct"],
        "routes": improved_routes
    }


# =====================================================================
# 2. ELECTRIC FLEET - NEAREST NEIGHBOR (ETA NEAREST)
# =====================================================================
def solve_eta_nearest(instance: ProblemInstance, checker: FeasibilityChecker) -> Dict:
    """Standard greedy Nearest Neighbor construction with dynamic charging."""
    routes = build_nearest_neighbor_solution(instance, checker)
    val = checker.validate_solution(routes, is_diesel=False)
    return {
        "method": "Elektrikli Filo - Standart Sezgisel (Nearest)",
        "technology": "Elektrikli Ticari Araç (80 kWh Batarya, 120 kW DC Şarj)",
        "num_vehicles": val["num_vehicles"],
        "total_distance_km": val["total_distance_km"],
        "total_fuel_liters": 0.0,
        "total_energy_kwh": val["total_energy_consumed_kwh"],
        "total_station_visits": val["total_station_visits"],
        "total_co2_kg": val["total_co2_emissions_kg"],
        "total_cost_tl": val["total_cost_tl"],
        "tw_compliance_rate_pct": val["tw_compliance_rate_pct"],
        "routes": routes
    }



# GA benchmark lives in ga_valid.py; ALNS benchmark lives in alns_solver.py.
# Only build_outputs.py is the authoritative report entrypoint.
