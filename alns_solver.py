"""
PROJECT EVRPTW - Adaptive Large Neighborhood Search (ALNS) Core Solver
Implements:
- Two-Stage Optimization: Phase 1 (Fleet Size Reduction to 6 vehicles) + Phase 2 (Cost & Energy Minimization)
- Simulated Annealing acceptance criterion (cooling rate alpha = 0.995)
- Adaptive roulette wheel weight adjustment (reaction factor r = 0.1, segment = 50)
- Convergence and iteration history logging for academic visualization
"""

import copy
import math
import random
import time
from typing import List, Dict, Tuple, Optional
import config
from models import ProblemInstance, FeasibilityChecker, build_nearest_neighbor_solution
import alns_operators


class ALNSSolver:
    def __init__(
        self,
        instance: ProblemInstance,
        checker: Optional[FeasibilityChecker] = None,
        seed: int = config.RANDOM_SEED
    ):
        self.inst = instance
        self.checker = checker or FeasibilityChecker(instance)
        self.rng = random.Random(seed)

        # Destroy Operators
        self.destroy_operators = [
            ("Shaw_Removal", alns_operators.shaw_removal),
            ("Worst_Cost_Removal", alns_operators.worst_cost_removal),
            ("Random_Removal", alns_operators.random_removal),
        ]

        # Repair Operators
        self.repair_operators = [
            ("Greedy_Insertion", alns_operators.greedy_repair),
            ("Regret2_Insertion", alns_operators.regret2_repair),
            ("Regret3_Insertion", alns_operators.regret3_repair),
        ]

        # Operator Weights and Scores
        self.destroy_weights = [1.0] * len(self.destroy_operators)
        self.repair_weights = [1.0] * len(self.repair_operators)

        self.destroy_scores = [0.0] * len(self.destroy_operators)
        self.repair_scores = [0.0] * len(self.repair_operators)

        self.destroy_counts = [0] * len(self.destroy_operators)
        self.repair_counts = [0] * len(self.repair_operators)

    def select_operator(self, weights: List[float]) -> int:
        total = sum(weights)
        if total <= 1e-9:
            return self.rng.randint(0, len(weights) - 1)
        r = self.rng.uniform(0, total)
        cum = 0.0
        for idx, w in enumerate(weights):
            cum += w
            if r <= cum:
                return idx
        return len(weights) - 1

    def update_weights(self):
        """Roulette wheel adaptive weight update at the end of each segment (r = 0.10)."""
        r = config.ALNS_REACTION_FACTOR
        for i in range(len(self.destroy_weights)):
            if self.destroy_counts[i] > 0:
                p_i = self.destroy_scores[i] / self.destroy_counts[i]
                self.destroy_weights[i] = (1.0 - r) * self.destroy_weights[i] + r * p_i
            self.destroy_scores[i] = 0.0
            self.destroy_counts[i] = 0

        for i in range(len(self.repair_weights)):
            if self.repair_counts[i] > 0:
                p_i = self.repair_scores[i] / self.repair_counts[i]
                self.repair_weights[i] = (1.0 - r) * self.repair_weights[i] + r * p_i
            self.repair_scores[i] = 0.0
            self.repair_counts[i] = 0

    def reduce_fleet_to_target(
        self,
        current_routes: List[List[int]],
        target_vehicles: int = 6,
        max_attempts: int = 40
    ) -> List[List[int]]:
        """
        Actively attempts to eliminate routes until fleet size <= target_vehicles (6).
        Selects route with smallest customer count/demand, strips its customers,
        and uses Regret-3 insertion to absorb them into the remaining routes.
        """
        routes = [list(r) for r in current_routes if any(self.inst.nodes[n].type == "customer" for n in r)]
        if len(routes) <= target_vehicles:
            return routes

        for attempt in range(max_attempts):
            if len(routes) <= target_vehicles:
                break

            # Sort routes by demand ascending (lightest route first)
            routes.sort(key=lambda r: sum(self.inst.nodes[n].demand_kg for n in r if self.inst.nodes[n].type == "customer"))
            target_route = routes.pop(0)
            removed_customers = [n for n in target_route if self.inst.nodes[n].type == "customer"]

            # Try to absorb into remaining routes with regret-3 (max_routes fixed to target)
            repaired = alns_operators.regret3_repair(
                routes,
                removed_customers,
                self.checker,
                max_routes=target_vehicles
            )
            val = self.checker.validate_solution(repaired)

            if val["is_feasible"] and val["num_vehicles"] <= target_vehicles:
                routes = repaired
                break
            else:
                # If failed, try with regret-2 or restore and re-shuffle
                repaired2 = alns_operators.regret2_repair(
                    routes,
                    removed_customers,
                    self.checker,
                    max_routes=target_vehicles
                )
                val2 = self.checker.validate_solution(repaired2)
                if val2["is_feasible"] and val2["num_vehicles"] <= target_vehicles:
                    routes = repaired2
                    break
                else:
                    # Restore and try removing different route
                    routes.append(target_route)
                    self.rng.shuffle(routes)

        return routes

    def solve(
        self,
        initial_routes: Optional[List[List[int]]] = None,
        max_iterations: int = 600,
        target_vehicles: int = 6,
        verbose: bool = True
    ) -> Dict:
        start_time = time.perf_counter()

        # Step 1: Initial Solution (Nearest Neighbor if not provided)
        if initial_routes is None:
            initial_routes = build_nearest_neighbor_solution(self.inst, self.checker)

        val_init = self.checker.validate_solution(initial_routes)
        if verbose:
            print(f"--- ALNS Başlatılıyor ---")
            print(f"Başlangıç Çözümü: {val_init['num_vehicles']} Araç | "
                  f"{val_init['total_distance_km']} km | {val_init['total_cost_tl']} TL | "
                  f"Şarj Durakları: {val_init['total_station_visits']}")

        current_routes = copy.deepcopy(initial_routes)
        current_val = val_init
        current_cost = current_val["penalized_objective"]

        # Step 2: Phase 1 - Active Fleet Reduction to 6 vehicles
        if current_val["num_vehicles"] > target_vehicles:
            if verbose:
                print(f"Filo küçültme adımı: {current_val['num_vehicles']} araçtan {target_vehicles} araca indiriliyor...")
            reduced = self.reduce_fleet_to_target(current_routes, target_vehicles=target_vehicles)
            val_red = self.checker.validate_solution(reduced)
            if val_red["is_feasible"] and val_red["num_vehicles"] <= target_vehicles:
                current_routes = reduced
                current_val = val_red
                current_cost = current_val["penalized_objective"]
                if verbose:
                    print(f"-> Başarılı: Filo {val_red['num_vehicles']} araca düşürüldü! Maliyet: {val_red['total_cost_tl']} TL")

        best_routes = copy.deepcopy(current_routes)
        best_val = copy.deepcopy(current_val)
        best_cost = current_cost

        # Simulated Annealing Setup
        # T_0 chosen so that a 5% worsening solution is accepted with P = 0.50
        T = max(150.0, current_cost * 0.05 / math.log(2.0))
        alpha = config.ALNS_COOLING_RATE

        iteration_history = []
        iteration_history.append({
            "iter": 0,
            "best_cost": round(best_val["total_cost_tl"], 2),
            "current_cost": round(current_val["total_cost_tl"], 2),
            "num_vehicles": best_val["num_vehicles"],
            "station_visits": best_val["total_station_visits"],
            "temperature": round(T, 2),
        })

        # Main ALNS Iteration Loop
        for it in range(1, max_iterations + 1):
            # Select Destroy and Repair Operators via Roulette Wheel
            d_idx = self.select_operator(self.destroy_weights)
            r_idx = self.select_operator(self.repair_weights)

            d_name, d_func = self.destroy_operators[d_idx]
            r_name, r_func = self.repair_operators[r_idx]

            self.destroy_counts[d_idx] += 1
            self.repair_counts[r_idx] += 1

            # Dynamic destroy size: 8% to 25% of customers
            q_remove = self.rng.randint(6, 16)

            # Apply Destroy
            if d_name == "Shaw_Removal":
                partial_routes, removed = d_func(current_routes, q_remove, self.inst, rng=self.rng)
            elif d_name == "Worst_Cost_Removal":
                partial_routes, removed = d_func(current_routes, q_remove, self.checker, rng=self.rng)
            else:
                partial_routes, removed = d_func(current_routes, q_remove, self.inst, rng=self.rng)

            # Apply Repair (keep max_routes <= target_vehicles to prevent fleet bloat)
            cand_routes = r_func(partial_routes, removed, self.checker, max_routes=target_vehicles)
            cand_val = self.checker.validate_solution(cand_routes)
            cand_cost = cand_val["penalized_objective"]

            delta = cand_cost - current_cost

            # Acceptance Criterion: Simulated Annealing
            accepted = False
            score_to_add = 0.0

            if cand_cost < best_cost and cand_val["is_feasible"] and cand_val["num_vehicles"] <= target_vehicles:
                # Global Best Found!
                best_routes = copy.deepcopy(cand_routes)
                best_val = copy.deepcopy(cand_val)
                best_cost = cand_cost
                current_routes = copy.deepcopy(cand_routes)
                current_val = copy.deepcopy(cand_val)
                current_cost = cand_cost
                accepted = True
                score_to_add = config.ALNS_SIGMA1
            elif cand_cost < current_cost:
                # Better than current
                current_routes = copy.deepcopy(cand_routes)
                current_val = copy.deepcopy(cand_val)
                current_cost = cand_cost
                accepted = True
                score_to_add = config.ALNS_SIGMA2
            else:
                # Worse solution: accept with probability exp(-delta / T)
                prob = math.exp(-delta / max(1e-6, T))
                if self.rng.random() < prob:
                    current_routes = copy.deepcopy(cand_routes)
                    current_val = copy.deepcopy(cand_val)
                    current_cost = cand_cost
                    accepted = True
                    score_to_add = config.ALNS_SIGMA3

            self.destroy_scores[d_idx] += score_to_add
            self.repair_scores[r_idx] += score_to_add

            # Cool Temperature
            T *= alpha

            # Periodic Adaptive Weight Update
            if it % config.ALNS_SEGMENT_LENGTH == 0:
                self.update_weights()

            # Record convergence periodically
            if it % 10 == 0 or it == max_iterations:
                iteration_history.append({
                    "iter": it,
                    "best_cost": round(best_val["total_cost_tl"], 2),
                    "current_cost": round(current_val["total_cost_tl"], 2),
                    "num_vehicles": best_val["num_vehicles"],
                    "station_visits": best_val["total_station_visits"],
                    "temperature": round(T, 2),
                })

            if verbose and (it % 100 == 0 or it == max_iterations):
                print(f"Iter {it:4d} | En İyi: {best_val['total_cost_tl']:8.2f} TL | "
                      f"Araç: {best_val['num_vehicles']} | Şarj: {best_val['total_station_visits']} | "
                      f"Mesafe: {best_val['total_distance_km']:6.2f} km | T: {T:6.2f}")

        elapsed_sec = time.perf_counter() - start_time

        # Deterministic charging cleanup, only accept feasible cost improvements.
        cleaned_routes = [alns_operators.optimize_route_charging(r, self.checker) for r in best_routes]
        cleaned_val = self.checker.validate_solution(cleaned_routes)
        if cleaned_val["is_feasible"] and cleaned_val["total_cost_tl"] < best_val["total_cost_tl"] - 0.001:
            best_routes = cleaned_routes
        # Final detailed route evaluation with steps
        final_val = self.checker.validate_solution(best_routes, record_steps=True)
        if not iteration_history or iteration_history[-1]["iter"] != max_iterations:
            iteration_history.append({"iter": max_iterations, "best_cost": final_val["total_cost_tl"],
              "current_cost": current_val["total_cost_tl"], "num_vehicles": final_val["num_vehicles"],
              "station_visits": final_val["total_station_visits"], "temperature": round(T,2)})
        else:
            iteration_history[-1]["best_cost"] = final_val["total_cost_tl"]
            iteration_history[-1]["station_visits"] = final_val["total_station_visits"]

        return {
            "algorithm": "Hybrid ALNS (Adaptive Large Neighborhood Search)",
            "total_iterations": max_iterations,
            "elapsed_seconds": round(elapsed_sec, 2),
            "is_feasible": final_val["is_feasible"],
            "num_vehicles": final_val["num_vehicles"],
            "total_distance_km": final_val["total_distance_km"],
            "total_energy_consumed_kwh": final_val["total_energy_consumed_kwh"],
            "total_energy_recharged_kwh": final_val["total_energy_recharged_kwh"],
            "total_station_visits": final_val["total_station_visits"],
            "total_co2_emissions_kg": final_val["total_co2_emissions_kg"],
            "total_cost_tl": final_val["total_cost_tl"],
            "tw_compliance_rate_pct": final_val["tw_compliance_rate_pct"],
            "tw_violation_count": final_val["tw_violation_count"],
            "soc_violation_kwh": final_val["soc_violation_kwh"],
            "best_routes": best_routes,
            "route_evaluations": final_val["route_evaluations"],
            "iteration_history": iteration_history,
            "operator_stats": {
                "destroy": {name: round(w, 3) for (name, _), w in zip(self.destroy_operators, self.destroy_weights)},
                "repair": {name: round(w, 3) for (name, _), w in zip(self.repair_operators, self.repair_weights)},
            }
        }
