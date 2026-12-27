import unittest
from pathlib import Path
import json
from dataclasses import replace
import sys
import subprocess
import math
from rackbudget import Rack, estimate, sensitivity

ROOT=Path(__file__).parent
R=Rack(**json.loads((ROOT/'example.json').read_text()))

class TestRack(unittest.TestCase):
    def test_idle(self): self.assertAlmostEqual(estimate(R)['it_idle_kw'],3.86)
    def test_peak(self): self.assertAlmostEqual(estimate(R)['it_peak_kw'],20.5)
    def test_midpoint(self): self.assertAlmostEqual(estimate(R)['it_kw'],16.34)
    def test_facility(self): self.assertAlmostEqual(estimate(R)['site_kw'],19.608)
    def test_headroom(self): self.assertAlmostEqual(estimate(R)['rack_headroom_kw'],3.66)
    def test_max_util(self): self.assertAlmostEqual(estimate(R)['maximum_modeled_utilization'],(20-3.86)/(20.5-3.86))
    def test_heat_balance(self):
        e=estimate(R); self.assertAlmostEqual(e['liquid_heat_kw']+e['residual_heat_kw'],e['it_kw'])
    def test_flow(self): self.assertAlmostEqual(estimate(R)['ideal_water_flow_l_min'],16.34*.8/41.86*60)
    def test_energy(self): self.assertAlmostEqual(estimate(R)['site_energy_kwh'],19.608*720)
    def test_cost(self): self.assertAlmostEqual(estimate(R)['energy_cost_usd'],19.608*720*.12)
    def test_emissions(self): self.assertAlmostEqual(estimate(R)['estimated_emissions_kg_co2e'],19.608*720*.35)
    def test_idle_exceeds(self):
        e=estimate(replace(R,rack_power_limit_kw=1)); self.assertIsNone(e['maximum_modeled_utilization']); self.assertFalse(e['within_rack_limit'])
    def test_peak_exceeds(self): self.assertFalse(estimate(replace(R,utilization=1))['within_rack_limit'])
    def test_constant_draw(self): self.assertEqual(estimate(replace(R,accelerator_idle_w=600,rack_power_limit_kw=30))['maximum_modeled_utilization'],1)
    def test_no_liquid(self): self.assertEqual(estimate(replace(R,liquid_heat_fraction=0))['ideal_water_flow_l_min'],0)
    def test_no_hours(self): self.assertEqual(estimate(replace(R,hours=0))['energy_cost_usd'],0)
    def test_pue_one(self): self.assertEqual(estimate(replace(R,pue=1))['facility_overhead_kw'],0)
    def test_sweep(self):
        results=sensitivity(R); self.assertEqual(len(results),5); self.assertEqual([x['utilization'] for x in results],[0,.25,.5,.75,1]); self.assertEqual(results[-1]['it_kw'],results[-1]['it_peak_kw'])
    def test_invalid(self):
        for change in [dict(servers=0),dict(servers=True),dict(accelerator_full_w=40),dict(utilization=1.1),dict(pue=.9),dict(water_delta_c=0),dict(hours=8761),dict(kg_co2e_per_kwh=-1),dict(accelerator_idle_w=math.nan)]:
            with self.subTest(change=change),self.assertRaises(ValueError): replace(R,**change)
    def test_huge_integer(self):
        with self.assertRaises(ValueError): replace(R,other_server_w=10**400)
    def test_monotonic_utilization(self):
        outputs=[estimate(replace(R,utilization=x/100)) for x in range(101)]
        self.assertTrue(all(b['it_kw']>=a['it_kw'] for a,b in zip(outputs,outputs[1:])))
    def test_exact_limit(self):
        e=estimate(replace(R,rack_power_limit_kw=16.34)); self.assertTrue(e['within_rack_limit']); self.assertAlmostEqual(e['rack_headroom_kw'],0)
    def test_cli(self):
        p=subprocess.run([sys.executable,str(ROOT/'rackbudget.py'),str(ROOT/'example.json'),'--sweep'],capture_output=True,text=True,check=True)
        self.assertEqual(len(json.loads(p.stdout)),5)
    def test_cli_bad(self):
        p=subprocess.run([sys.executable,str(ROOT/'rackbudget.py'),'missing.json'],capture_output=True,text=True); self.assertEqual(p.returncode,2); self.assertIn('Error:',p.stderr)
if __name__=='__main__': unittest.main()
