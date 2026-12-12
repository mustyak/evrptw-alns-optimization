"""
PROJECT EVRPTW - Core Data Models, Feasibility Checker & Initial Heuristics
Implements Node, Route, Vehicle, Solution, FeasibilityChecker (millisecond-level validation),
and Initial Heuristics (Nearest Neighbor with Dynamic Recharging & Greedy Insertion).
"""

from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple
import time
import math
import config
import instance_generator


@dataclass
class Node:
    id: int
    type: str  # 'depot', 'customer', 'charging_station'
    name: str
    district: str
    lat: float
    lon: float
    demand_kg: float = 0.0
    service_time_min: float = 0.0
    tw_early_min: float = 0.0
    tw_late_min: float = 660.0
    power_kw: float = 0.0


@dataclass
class StepLog:
    node_id: int
    node_type: str
    arrival_time_min: float
    start_service_min: float
    departure_time_min: float
    waiting_time_min: float
    arrival_soc_kwh: float
    departure_soc_kwh: float
    recharged_kwh: float
    recharge_time_min: float
    remaining_load_kg: float
    cum_distance_km: float


@dataclass
class RouteEvaluation:
    nodes: List[int]
    is_feasible: bool
    total_distance_km: float
    total_time_min: float
    total_demand_kg: float
    total_energy_consumed_kwh: float
    total_energy_recharged_kwh: float
    num_station_visits: int
    tw_violation_min: float
    tw_violation_count: int
    soc_violation_kwh: float
    cap_violation_kg: float
    co2_emissions_kg: float
    total_cost_tl: float
    penalized_objective: float
    step_logs: List[StepLog] = field(default_factory=list)


class ProblemInstance:
    def __init__(self, data: Dict):
        self.metadata = data["metadata"]
        self.nodes: Dict[int, Node] = {}
        for n in data["nodes"]:
            self.nodes[n["id"]] = Node(
                id=n["id"],
                type=n["type"],
                name=n["name"],
                district=n["district"],
                lat=n["lat"],
                lon=n["lon"],
                demand_kg=n.get("demand_kg", 0.0),
                service_time_min=n.get("service_time_min", 0.0),
                tw_early_min=n.get("tw_early_min", 0.0),
                tw_late_min=n.get("tw_late_min", config.SHIFT_END_MIN),
                power_kw=n.get("power_kw", 0.0),
            )
        self.depot_id: int = 0
        self.customer_ids: List[int] = [c["id"] for c in data["customers"]]
        self.station_ids: List[int] = [s["id"] for s in data["charging_stations"]]
        self.dist_matrix: List[List[float]] = data["distance_matrix_km"]
        self.time_matrix: List[List[float]] = data["time_matrix_min"]

    @classmethod
    def load_default(cls) -> "ProblemInstance":
        data = instance_generator.generate_istanbul_evrptw_instance(config.RANDOM_SEED)
        return cls(data)

    def dist(self, i: int, j: int) -> float:
        return self.dist_matrix[i][j]

    def travel_time(self, i: int, j: int) -> float:
        return self.time_matrix[i][j]

    def energy_consumption(self, i: int, j: int, current_load_kg: float) -> float:
        """
        Delta B_ij = (alpha + beta * q_ij) * d_ij
        Load and distance dependent battery consumption in kWh.
        """
        d = self.dist_matrix[i][j]
        rate = config.ALPHA_KWH_PER_KM + config.BETA_LOAD_FACTOR * max(0.0, current_load_kg)
        return d * rate


class FeasibilityChecker:
    """
    Millisecond-level exact route and solution evaluator for E-VRPTW.
    Verifies payload capacity, hard time windows [e_i, l_i], and battery SoC >= SoC_min (12 kWh).
    """

    def __init__(self, instance: ProblemInstance):
        self.inst = instance

    def evaluate_route(
        self,
        route_nodes: List[int],
        is_diesel: bool = False,
        record_steps: bool = False
    ) -> RouteEvaluation:
        if not route_nodes:
            route_nodes = [0, 0]
        if route_nodes[0] != 0:
            route_nodes = [0] + route_nodes
        if route_nodes[-1] != 0:
            route_nodes = route_nodes + [0]

        # 1. Total payload demand on this route
        total_demand = sum(
            self.inst.nodes[nid].demand_kg
            for nid in route_nodes
            if self.inst.nodes[nid].type == "customer"
        )
        cap_violation = max(0.0, total_demand - config.VEHICLE_PAYLOAD_CAPACITY_KG)

        current_load = total_demand
        current_time = config.SHIFT_START_MIN
        current_soc = config.BATTERY_CAPACITY_KWH
        total_dist = 0.0
        total_energy_consumed = 0.0
        total_energy_recharged = 0.0
        num_station_visits = 0
        tw_violation_min = 0.0
        tw_violation_count = 0
        soc_violation_kwh = 0.0
        step_logs: List[StepLog] = []

        if record_steps:
            step_logs.append(
                StepLog(
                    node_id=0,
                    node_type="depot",
                    arrival_time_min=0.0,
                    start_service_min=0.0,
                    departure_time_min=0.0,
                    waiting_time_min=0.0,
                    arrival_soc_kwh=current_soc,
                    departure_soc_kwh=current_soc,
                    recharged_kwh=0.0,
                    recharge_time_min=0.0,
                    remaining_load_kg=current_load,
                    cum_distance_km=0.0,
                )
            )

        for idx in range(len(route_nodes) - 1):
            u = route_nodes[idx]
            v = route_nodes[idx + 1]
            node_v = self.inst.nodes[v]

            d_uv = self.inst.dist(u, v)
            t_uv = self.inst.travel_time(u, v)
            e_uv = self.inst.energy_consumption(u, v, current_load)

            total_dist += d_uv
            total_energy_consumed += e_uv
            arr_time = current_time + t_uv
            arr_soc = current_soc - e_uv

            # Check SoC constraint for Electric Vehicle
            if not is_diesel:
                if arr_soc < config.MIN_SOC_KWH - 1e-6:
                    soc_violation_kwh += (config.MIN_SOC_KWH - arr_soc)

            recharged_kwh = 0.0
            recharge_time_min = 0.0
            waiting_time = 0.0

            if node_v.type == "customer":
                if arr_time < node_v.tw_early_min:
                    waiting_time = node_v.tw_early_min - arr_time
                    start_service = node_v.tw_early_min
                else:
                    start_service = arr_time
                    if arr_time > node_v.tw_late_min + 1e-6:
                        tw_violation_min += (arr_time - node_v.tw_late_min)
                        tw_violation_count += 1

                dep_time = start_service + node_v.service_time_min
                dep_soc = arr_soc
                current_load = max(0.0, current_load - node_v.demand_kg)

            elif node_v.type == "charging_station":
                num_station_visits += 1
                start_service = arr_time
                if not is_diesel:
                    # Smart partial/target fast recharge: estimate remaining energy needed + safety buffer
                    rem_energy_needed = 0.0
                    sim_load = current_load
                    for k in range(idx + 1, len(route_nodes) - 1):
                        n1, n2 = route_nodes[k], route_nodes[k + 1]
                        rem_energy_needed += self.inst.energy_consumption(n1, n2, sim_load)
                        if self.inst.nodes[n2].type == "customer":
                            sim_load = max(0.0, sim_load - self.inst.nodes[n2].demand_kg)
                        elif self.inst.nodes[n2].type == "charging_station":
                            break

                    desired_soc = min(
                        config.BATTERY_CAPACITY_KWH,
                        max(
                            config.BATTERY_CAPACITY_KWH * config.TARGET_RECHARGE_SOC_RATIO,
                            rem_energy_needed + config.MIN_SOC_KWH + 4.0,
                        ),
                    )
                    effective_arr_soc = max(0.0, arr_soc)
                    recharged_kwh = max(0.0, desired_soc - effective_arr_soc)
                    recharge_time_min = recharged_kwh / config.CHARGING_RATE_KWH_PER_MIN
                    dep_soc = effective_arr_soc + recharged_kwh
                    total_energy_recharged += recharged_kwh
                else:
                    dep_soc = arr_soc

                dep_time = start_service + recharge_time_min

            else:  # Depot return (v == 0)
                start_service = arr_time
                if arr_time > config.SHIFT_END_MIN + 1e-6:
                    tw_violation_min += (arr_time - config.SHIFT_END_MIN)
                    tw_violation_count += 1
                dep_time = arr_time
                dep_soc = arr_soc

            current_time = dep_time
            current_soc = dep_soc

            if record_steps:
                step_logs.append(
                    StepLog(
                        node_id=v,
                        node_type=node_v.type,
                        arrival_time_min=round(arr_time, 2),
                        start_service_min=round(start_service, 2),
                        departure_time_min=round(dep_time, 2),
                        waiting_time_min=round(waiting_time, 2),
                        arrival_soc_kwh=round(arr_soc, 2),
                        departure_soc_kwh=round(dep_soc, 2),
                        recharged_kwh=round(recharged_kwh, 2),
                        recharge_time_min=round(recharge_time_min, 2),
                        remaining_load_kg=round(current_load, 2),
                        cum_distance_km=round(total_dist, 2),
                    )
                )

        is_feasible = (
            cap_violation <= 1e-6
            and tw_violation_min <= 1e-6
            and soc_violation_kwh <= 1e-6
        )

        # Cost & Emission Calculation
        if not is_diesel:
            co2_kg = total_energy_consumed * config.EMISSION_FACTOR_EV_KG_PER_KWH
            dist_cost = total_dist * config.COST_PER_KM_EV
            fixed_cost = config.FIXED_VEHICLE_COST_EV if len(route_nodes) > 2 else 0.0
            energy_cost = total_energy_consumed * config.COST_PER_KWH
            carbon_cost = co2_kg * config.CARBON_TAX_PER_KG
            total_cost = dist_cost + fixed_cost + energy_cost + carbon_cost
        else:
            co2_kg = total_dist * config.EMISSION_FACTOR_DIESEL_KG_PER_KM
            dist_cost = total_dist * config.COST_PER_KM_DIESEL
            fixed_cost = config.FIXED_VEHICLE_COST_DIESEL if len(route_nodes) > 2 else 0.0
            carbon_cost = co2_kg * config.CARBON_TAX_PER_KG
            total_cost = dist_cost + fixed_cost + carbon_cost

        penalty = (
            cap_violation * config.PENALTY_CAP_VIOLATION_PER_KG
            + tw_violation_min * config.PENALTY_TW_VIOLATION_PER_MIN
            + soc_violation_kwh * config.PENALTY_SOC_VIOLATION_PER_KWH
        )

        return RouteEvaluation(
            nodes=route_nodes,
            is_feasible=is_feasible,
            total_distance_km=round(total_dist, 3),
            total_time_min=round(current_time, 2),
            total_demand_kg=round(total_demand, 2),
            total_energy_consumed_kwh=round(total_energy_consumed, 3),
            total_energy_recharged_kwh=round(total_energy_recharged, 3),
            num_station_visits=num_station_visits,
            tw_violation_min=round(tw_violation_min, 3),
            tw_violation_count=tw_violation_count,
            soc_violation_kwh=round(soc_violation_kwh, 3),
            cap_violation_kg=round(cap_violation, 3),
            co2_emissions_kg=round(co2_kg, 3),
            total_cost_tl=round(total_cost, 2),
            penalized_objective=round(total_cost + penalty, 2),
            step_logs=step_logs,
        )

    def validate_solution(
        self,
        routes: List[List[int]],
        is_diesel: bool = False,
        record_steps: bool = False
    ) -> Dict:
        t0 = time.perf_counter()
        active_routes = [r for r in routes if len(r) > 2 or (len(r) > 0 and any(x != 0 for x in r))]

        visited_customers = []
        route_evals: List[RouteEvaluation] = []

        for r in active_routes:
            ev = self.evaluate_route(r, is_diesel=is_diesel, record_steps=record_steps)
            route_evals.append(ev)
            for nid in ev.nodes:
                if self.inst.nodes[nid].type == "customer":
                    visited_customers.append(nid)

        unique_visited = set(visited_customers)
        missing_customers = set(self.inst.customer_ids) - unique_visited
        duplicate_count = len(visited_customers) - len(unique_visited)

        total_dist = sum(e.total_distance_km for e in route_evals)
        total_energy = sum(e.total_energy_consumed_kwh for e in route_evals)
        total_recharged = sum(e.total_energy_recharged_kwh for e in route_evals)
        total_co2 = sum(e.co2_emissions_kg for e in route_evals)
        total_cost = sum(e.total_cost_tl for e in route_evals)
        total_tw_viol_min = sum(e.tw_violation_min for e in route_evals)
        total_tw_viol_count = sum(e.tw_violation_count for e in route_evals)
        total_soc_viol = sum(e.soc_violation_kwh for e in route_evals)
        total_cap_viol = sum(e.cap_violation_kg for e in route_evals)
        total_station_visits = sum(e.num_station_visits for e in route_evals)

        penalized_obj = sum(e.penalized_objective for e in route_evals) + (
            (len(missing_customers) + duplicate_count) * config.PENALTY_UNASSIGNED_CUSTOMER
        )

        all_routes_feasible = all(e.is_feasible for e in route_evals)
        is_complete = (len(missing_customers) == 0 and duplicate_count == 0)
        is_feasible = all_routes_feasible and is_complete

        elapsed_ms = (time.perf_counter() - t0) * 1000.0

        return {
            "is_feasible": is_feasible,
            "is_complete": is_complete,
            "num_vehicles": len(route_evals),
            "visited_customers_count": len(unique_visited),
            "missing_customers": sorted(list(missing_customers)),
            "duplicate_customers_count": duplicate_count,
            "total_distance_km": round(total_dist, 2),
            "total_energy_consumed_kwh": round(total_energy, 2),
            "total_energy_recharged_kwh": round(total_recharged, 2),
            "total_station_visits": total_station_visits,
            "total_co2_emissions_kg": round(total_co2, 2),
            "total_cost_tl": round(total_cost, 2),
            "penalized_objective": round(penalized_obj, 2),
            "tw_violation_min": round(total_tw_viol_min, 2),
            "tw_violation_count": total_tw_viol_count,
            "tw_compliance_rate_pct": round(
                100.0 * max(0, config.NUM_CUSTOMERS - total_tw_viol_count) / max(1, config.NUM_CUSTOMERS), 2
            ),
            "soc_violation_kwh": round(total_soc_viol, 2),
            "cap_violation_kg": round(total_cap_viol, 2),
            "eval_time_ms": round(elapsed_ms, 3),
            "route_evaluations": route_evals,
        }


def find_best_station_insertion(
    checker: FeasibilityChecker,
    route: List[int]
) -> Optional[List[int]]:
    """
    Given a route that has an SoC violation (but valid capacity), tries inserting a
    DC Fast Charging Station (66..71) at the best position before the violation to make it 100% feasible.
    """
    best_cand = None
    best_cost = float("inf")

    for pos in range(1, len(route)):
        for st_id in checker.inst.station_ids:
            # Avoid consecutive identical station visits
            if route[pos - 1] == st_id or route[pos] == st_id:
                continue
            cand = route[:pos] + [st_id] + route[pos:]
            ev = checker.evaluate_route(cand)
            if ev.is_feasible and ev.total_cost_tl < best_cost:
                best_cost = ev.total_cost_tl
                best_cand = cand

    return best_cand


def build_nearest_neighbor_solution(
    instance: ProblemInstance,
    checker: FeasibilityChecker,
    strict_feasibility: bool = True
) -> List[List[int]]:
    """
    Constructs an initial solution using Nearest Neighbor + Urgent Time-Window heuristic
    with automatic DC Fast Charging Station insertion when SoC approaches minimum threshold.
    """
    unvisited = set(instance.customer_ids)
    routes: List[List[int]] = []

    while unvisited:
        route = [0, 0]
        while True:
            last_node = route[-2]
            best_cust = None
            best_score = float("inf")
            best_route_cand = None

            for cid in unvisited:
                cand_route = route[:-1] + [cid, 0]
                ev = checker.evaluate_route(cand_route)

                if ev.cap_violation_kg > 0 or ev.tw_violation_min > 0:
                    continue

                if not ev.is_feasible and ev.soc_violation_kwh > 0:
                    # Try dynamic charging station insertion
                    repaired = find_best_station_insertion(checker, cand_route)
                    if repaired is not None:
                        cand_route = repaired
                        ev = checker.evaluate_route(cand_route)
                    else:
                        continue

                if ev.is_feasible:
                    cust_node = instance.nodes[cid]
                    # Score combines proximity and time-window urgency
                    dist_step = instance.dist(last_node, cid)
                    urgency = cust_node.tw_early_min * 0.12 + cust_node.tw_late_min * 0.05
                    score = dist_step * 1.5 + urgency
                    if score < best_score:
                        best_score = score
                        best_cust = cid
                        best_route_cand = cand_route

            if best_cust is not None and best_route_cand is not None:
                route = best_route_cand
                unvisited.remove(best_cust)
            else:
                break

        # Safety fallback if a single customer couldn't be added (should never happen)
        if len(route) == 2 and unvisited:
            cid = next(iter(unvisited))
            cand = [0, cid, 0]
            ev = checker.evaluate_route(cand)
            if not ev.is_feasible and ev.soc_violation_kwh > 0:
                repaired = find_best_station_insertion(checker, cand)
                if repaired:
                    cand = repaired
            route = cand
            unvisited.remove(cid)

        routes.append(route)

    return routes


def build_greedy_insertion_solution(
    instance: ProblemInstance,
    checker: FeasibilityChecker
) -> List[List[int]]:
    """
    Constructs an initial feasible solution using parallel Greedy Best-Insertion heuristic.
    """
    # Sort customers by tightest/earliest time window first
    sorted_customers = sorted(
        instance.customer_ids,
        key=lambda cid: (instance.nodes[cid].tw_early_min, instance.nodes[cid].tw_late_min)
    )

    routes: List[List[int]] = []

    for cid in sorted_customers:
        best_delta_cost = float("inf")
        best_r_idx = -1
        best_new_route = None

        for r_idx, r in enumerate(routes):
            base_ev = checker.evaluate_route(r)
            if base_ev.total_demand_kg + instance.nodes[cid].demand_kg > config.VEHICLE_PAYLOAD_CAPACITY_KG:
                continue

            for pos in range(1, len(r)):
                cand = r[:pos] + [cid] + r[pos:]
                ev = checker.evaluate_route(cand)

                if ev.tw_violation_min > 0 or ev.cap_violation_kg > 0:
                    continue

                if ev.soc_violation_kwh > 0:
                    repaired = find_best_station_insertion(checker, cand)
                    if repaired is not None:
                        cand = repaired
                        ev = checker.evaluate_route(cand)
                    else:
                        continue

                if ev.is_feasible:
                    delta = ev.total_cost_tl - base_ev.total_cost_tl
                    if delta < best_delta_cost:
                        best_delta_cost = delta
                        best_r_idx = r_idx
                        best_new_route = cand

        if best_r_idx != -1 and best_new_route is not None:
            routes[best_r_idx] = best_new_route
        else:
            # Open a new route for cid
            new_r = [0, cid, 0]
            ev = checker.evaluate_route(new_r)
            if not ev.is_feasible and ev.soc_violation_kwh > 0:
                repaired = find_best_station_insertion(checker, new_r)
                if repaired:
                    new_r = repaired
            routes.append(new_r)

    return routes
