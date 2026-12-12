"""
PROJECT EVRPTW - High-Performance ALNS Destroy and Repair Operators
Calibrated for active 120 kW DC charging station usage (2-4 stops) across 6-vehicle fleet.
"""

import copy
import random
from typing import List, Tuple, Dict, Optional
import config
from models import ProblemInstance, FeasibilityChecker, RouteEvaluation, find_best_station_insertion


def strip_charging_stations(route: List[int], instance: ProblemInstance) -> List[int]:
    return [nid for nid in route if instance.nodes[nid].type != "charging_station"]


def optimize_route_charging(route: List[int], checker: FeasibilityChecker) -> List[int]:
    """Cost-based charge-station cleanup/repair. Never add a station solely due to distance or customer count.
    If one station is insufficient, try a second, but retain only a fully feasible candidate.
    """
    inst = checker.inst
    original = list(route)
    stripped = strip_charging_stations(original, inst)
    candidates = [original, stripped]
    ev_stripped = checker.evaluate_route(stripped)
    # Existing stations may not be essential; try selective removals too.
    for i, n in enumerate(original):
        if n in inst.station_ids:
            candidates.append(original[:i] + original[i+1:])
    if not ev_stripped.is_feasible and ev_stripped.soc_violation_kwh > 0:
        repaired = find_best_station_insertion(checker, stripped)
        if repaired is not None:
            candidates.append(repaired)
    feasible = [(checker.evaluate_route(r).total_cost_tl, r) for r in candidates if checker.evaluate_route(r).is_feasible]
    if feasible:
        return min(feasible, key=lambda x: x[0])[1]
    # Preserve infeasible original only as a candidate for penalized heuristic search.
    return original


# =====================================================================
# DESTROY OPERATORS
# =====================================================================

def shaw_removal(
    routes: List[List[int]],
    q_remove: int,
    instance: ProblemInstance,
    p_power: float = 3.0,
    rng: Optional[random.Random] = None
) -> Tuple[List[List[int]], List[int]]:
    if rng is None:
        rng = random.Random()

    customers = [nid for r in routes for nid in r if instance.nodes[nid].type == "customer"]
    if not customers:
        return routes, []

    q_remove = min(q_remove, len(customers))
    removed = [rng.choice(customers)]

    max_dist = 60.0
    max_tw = config.SHIFT_END_MIN

    while len(removed) < q_remove:
        ref_id = rng.choice(removed)
        ref_node = instance.nodes[ref_id]
        remaining = [c for c in customers if c not in removed]
        if not remaining:
            break

        scores = []
        for cand_id in remaining:
            cand_node = instance.nodes[cand_id]
            d_norm = instance.dist(ref_id, cand_id) / max_dist
            tw_norm = abs(ref_node.tw_early_min - cand_node.tw_early_min) / max_tw
            q_norm = abs(ref_node.demand_kg - cand_node.demand_kg) / 1500.0
            score = 0.55 * d_norm + 0.35 * tw_norm + 0.10 * q_norm
            scores.append((score, cand_id))

        scores.sort(key=lambda x: x[0])
        idx = int((rng.random() ** p_power) * len(scores))
        removed.append(scores[min(idx, len(scores) - 1)][1])

    removed_set = set(removed)
    new_routes = []
    for r in routes:
        new_r = [nid for nid in r if nid not in removed_set]
        cleaned = [new_r[0]]
        for nid in new_r[1:]:
            if nid == 0 and cleaned[-1] == 0:
                continue
            cleaned.append(nid)
        if any(instance.nodes[n].type == "customer" for n in cleaned):
            new_routes.append(cleaned)

    return new_routes, removed


def worst_cost_removal(
    routes: List[List[int]],
    q_remove: int,
    checker: FeasibilityChecker,
    p_power: float = 3.0,
    rng: Optional[random.Random] = None
) -> Tuple[List[List[int]], List[int]]:
    if rng is None:
        rng = random.Random()

    inst = checker.inst
    savings = []

    for r_idx, r in enumerate(routes):
        base_cost = checker.evaluate_route(r).penalized_objective
        for pos, nid in enumerate(r):
            if inst.nodes[nid].type == "customer":
                temp_r = r[:pos] + r[pos + 1:]
                saving = base_cost - checker.evaluate_route(temp_r).penalized_objective
                savings.append((saving, nid))

    if not savings:
        return routes, []

    savings.sort(key=lambda x: x[0], reverse=True)
    q_remove = min(q_remove, len(savings))
    removed = []

    while len(removed) < q_remove and savings:
        idx = int((rng.random() ** p_power) * len(savings))
        selected_cid = savings[min(idx, len(savings) - 1)][1]
        removed.append(selected_cid)
        savings = [item for item in savings if item[1] != selected_cid]

    removed_set = set(removed)
    new_routes = []
    for r in routes:
        new_r = [nid for nid in r if nid not in removed_set]
        if any(inst.nodes[n].type == "customer" for n in new_r):
            new_routes.append(new_r)

    return new_routes, removed


def random_removal(
    routes: List[List[int]],
    q_remove: int,
    instance: ProblemInstance,
    rng: Optional[random.Random] = None
) -> Tuple[List[List[int]], List[int]]:
    if rng is None:
        rng = random.Random()

    customers = [nid for r in routes for nid in r if instance.nodes[nid].type == "customer"]
    if not customers:
        return routes, []

    q_remove = min(q_remove, len(customers))
    removed = rng.sample(customers, q_remove)
    removed_set = set(removed)

    new_routes = []
    for r in routes:
        new_r = [nid for nid in r if nid not in removed_set]
        if any(instance.nodes[n].type == "customer" for n in new_r):
            new_routes.append(new_r)

    return new_routes, removed


# =====================================================================
# FAST REPAIR OPERATORS
# =====================================================================

def fast_insert_cost(
    route: List[int],
    cid: int,
    checker: FeasibilityChecker
) -> Tuple[float, int, List[int]]:
    inst = checker.inst
    c_demand = inst.nodes[cid].demand_kg
    base_ev = checker.evaluate_route(route)

    if base_ev.total_demand_kg + c_demand > config.VEHICLE_PAYLOAD_CAPACITY_KG:
        return float("inf"), -1, []

    best_delta = float("inf")
    best_cand = None

    for pos in range(1, len(route)):
        cand = route[:pos] + [cid] + route[pos:]
        ev = checker.evaluate_route(cand)

        if ev.cap_violation_kg > 0 or ev.tw_violation_min > 0:
            continue

        if ev.is_feasible:
            delta = ev.penalized_objective - base_ev.penalized_objective
            if delta < best_delta:
                best_delta = delta
                best_cand = cand
        elif ev.soc_violation_kwh > 0:
            repaired = optimize_route_charging(cand, checker)
            ev_rep = checker.evaluate_route(repaired)
            if ev_rep.is_feasible:
                delta = ev_rep.penalized_objective - base_ev.penalized_objective
                if delta < best_delta:
                    best_delta = delta
                    best_cand = repaired

    if best_cand is not None:
        return best_delta, 0, best_cand
    return float("inf"), -1, []


def greedy_repair(
    routes: List[List[int]],
    unassigned: List[int],
    checker: FeasibilityChecker,
    max_routes: Optional[int] = None
) -> List[List[int]]:
    curr_routes = [list(r) for r in routes]
    remaining = list(unassigned)

    while remaining:
        best_delta = float("inf")
        best_cid = None
        best_r_idx = -1
        best_route = None

        for cid in remaining:
            for r_idx, r in enumerate(curr_routes):
                delta, _, cand = fast_insert_cost(r, cid, checker)
                if delta < best_delta:
                    best_delta = delta
                    best_cid = cid
                    best_r_idx = r_idx
                    best_route = cand

        if best_cid is not None and best_r_idx != -1:
            curr_routes[best_r_idx] = best_route
            remaining.remove(best_cid)
        else:
            cid = remaining.pop(0)
            if max_routes is not None and len(curr_routes) >= max_routes:
                best_p_cost = float("inf")
                best_p_route = None
                best_p_idx = 0
                for r_idx, r in enumerate(curr_routes):
                    for pos in range(1, len(r)):
                        cand = r[:pos] + [cid] + r[pos:]
                        rep = optimize_route_charging(cand, checker)
                        cost = checker.evaluate_route(rep).penalized_objective
                        if cost < best_p_cost:
                            best_p_cost = cost
                            best_p_route = rep
                            best_p_idx = r_idx
                if best_p_route is not None:
                    curr_routes[best_p_idx] = best_p_route
            else:
                new_r = optimize_route_charging([0, cid, 0], checker)
                curr_routes.append(new_r)

    return [optimize_route_charging(r, checker) for r in curr_routes if any(checker.inst.nodes[n].type == "customer" for n in r)]


def regret_repair(
    routes: List[List[int]],
    unassigned: List[int],
    checker: FeasibilityChecker,
    k_regret: int = 2,
    max_routes: Optional[int] = None
) -> List[List[int]]:
    curr_routes = [list(r) for r in routes]
    remaining = list(unassigned)

    while remaining:
        regret_list = []

        for cid in remaining:
            options = []
            for r_idx, r in enumerate(curr_routes):
                delta, _, cand = fast_insert_cost(r, cid, checker)
                if delta < float("inf"):
                    options.append((delta, r_idx, cand))

            if max_routes is None or len(curr_routes) < max_routes:
                new_r = optimize_route_charging([0, cid, 0], checker)
                ev_new = checker.evaluate_route(new_r)
                if ev_new.is_feasible:
                    options.append((ev_new.total_cost_tl, len(curr_routes), new_r))

            if not options:
                regret_list.append((float("inf"), cid, -1, []))
                continue

            options.sort(key=lambda x: x[0])
            c1 = options[0][0]
            if len(options) == 1:
                regret_val = c1 * 1.5
            else:
                effective_k = min(k_regret, len(options))
                regret_val = sum(options[i][0] - c1 for i in range(1, effective_k))

            regret_list.append((regret_val, cid, options[0][1], options[0][2]))

        if not regret_list:
            break

        regret_list.sort(key=lambda x: x[0], reverse=True)
        chosen_regret, chosen_cid, target_idx, target_route = regret_list[0]

        if target_idx == -1:
            cid = chosen_cid
            remaining.remove(cid)
            new_r = optimize_route_charging([0, cid, 0], checker)
            curr_routes.append(new_r)
        elif target_idx < len(curr_routes):
            curr_routes[target_idx] = target_route
            remaining.remove(chosen_cid)
        else:
            curr_routes.append(target_route)
            remaining.remove(chosen_cid)

    return [optimize_route_charging(r, checker) for r in curr_routes if any(checker.inst.nodes[n].type == "customer" for n in r)]


def regret2_repair(routes: List[List[int]], unassigned: List[int], checker: FeasibilityChecker, max_routes: Optional[int] = None):
    return regret_repair(routes, unassigned, checker, k_regret=2, max_routes=max_routes)


def regret3_repair(routes: List[List[int]], unassigned: List[int], checker: FeasibilityChecker, max_routes: Optional[int] = None):
    return regret_repair(routes, unassigned, checker, k_regret=3, max_routes=max_routes)
