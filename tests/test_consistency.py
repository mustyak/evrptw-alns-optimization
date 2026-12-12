import unittest
import sys
import json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from models import ProblemInstance,FeasibilityChecker
from alns_operators import optimize_route_charging
from ga_valid import solve_ga_feasible
import benchmarks

class EndToEndConsistency(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inst=ProblemInstance.load_default();cls.check=FeasibilityChecker(cls.inst)
        cls.archived=json.loads(Path(__file__).resolve().parents[1].joinpath('archived_alns_routes.json').read_text(encoding='utf8'))
    def test_input_data(self):
        self.assertEqual(len(self.inst.customer_ids),65)
        self.assertEqual(len(self.inst.station_ids),6)
        self.assertEqual(sum(self.inst.nodes[x].demand_kg for x in self.inst.customer_ids),8670)
        self.assertGreater(8670,5*1500)
        self.assertLessEqual(8670,6*1500)
    def test_archived_revaluation(self):
        val=self.check.validate_solution(self.archived['routes'])
        self.assertTrue(val['is_feasible'])
        self.assertEqual(val['num_vehicles'],6)
        self.assertAlmostEqual(val['total_cost_tl'],8680.79,places=2)
    def test_charge_cleanup(self):
        cleaned=[optimize_route_charging(r,self.check) for r in self.archived['routes']]
        val=self.check.validate_solution(cleaned)
        self.assertTrue(val['is_feasible'])
        self.assertEqual(val['total_station_visits'],1)
        self.assertAlmostEqual(val['total_cost_tl'],8647.20,places=2)
        self.assertEqual(val['visited_customers_count'],65)
        self.assertEqual(val['tw_violation_count'],0)
        self.assertEqual(val['soc_violation_kwh'],0)
    def test_diesel_baseline(self):
        diesel=benchmarks.solve_diesel_vrp(self.inst,self.check)
        val=self.check.validate_solution(diesel['routes'],is_diesel=True)
        self.assertTrue(val['is_feasible'])
        self.assertEqual(val['num_vehicles'],7)
        self.assertAlmostEqual(val['total_cost_tl'],13472.26,places=2)
    def test_nn(self):
        nn=benchmarks.solve_eta_nearest(self.inst,self.check)
        v=self.check.validate_solution(nn['routes'])
        self.assertTrue(v['is_feasible'])
        self.assertAlmostEqual(v['total_cost_tl'],12087.57,places=2)
    def test_ga_feasible(self):
        routes,val,_=solve_ga_feasible(self.inst,self.check,population_size=8,generations=3)
        self.assertTrue(val['is_feasible'])
        self.assertEqual(val['visited_customers_count'],65)
    def test_verified_results_are_regenerated(self):
        f=Path(__file__).resolve().parents[1]/'output'/'verified_results.json'
        if not f.exists():self.skipTest('Generate default output first')
        d=json.loads(f.read_text(encoding='utf8'))
        self.assertEqual(d['dataset']['customers'],65)
        for method in d['algorithms']:
            val=self.check.validate_solution(method['routes'],is_diesel=(method['technology']=='dizel'))
            self.assertTrue(val['is_feasible'])
            self.assertAlmostEqual(val['total_cost_tl'],method['total_cost_tl'],places=2)
            self.assertAlmostEqual(val['total_co2_emissions_kg'],method['total_co2_kg'],places=2)
if __name__=='__main__':unittest.main()
