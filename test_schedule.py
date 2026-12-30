import json
import subprocess
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from rackbudget import Rack, estimate, scheduled

ROOT = Path(__file__).parent
R = Rack(**json.loads((ROOT / "example.json").read_text()))

class ScheduleTests(unittest.TestCase):
    def test_energy_cost_and_emissions_use_period_assumptions(self):
        r = replace(R, servers=1, accelerators_per_server=1,
                    accelerator_idle_w=1000, accelerator_full_w=3000,
                    other_server_w=0, rack_network_w=0, pue=1,
                    usd_per_kwh=.1, kg_co2e_per_kwh=.5)
        out = scheduled(r, [
            {"name": "idle", "hours": 2, "utilization": 0},
            {"name": "peak", "hours": 3, "utilization": 1,
             "pue": 2, "usd_per_kwh": .2, "kg_co2e_per_kwh": .1}])
        self.assertAlmostEqual(out["hours"], 5)
        self.assertAlmostEqual(out["it_energy_kwh"], 11)
        self.assertAlmostEqual(out["site_energy_kwh"], 20)
        self.assertAlmostEqual(out["energy_cost_usd"], 3.8)
        self.assertAlmostEqual(out["estimated_emissions_kg_co2e"], 2.8)
        self.assertAlmostEqual(out["effective_usd_per_kwh"], .19)

    def test_short_overload_is_not_hidden_by_lower_load(self):
        full = estimate(replace(R, utilization=1))["it_peak_kw"]
        idle = estimate(R)["it_idle_kw"]
        r = replace(R, rack_power_limit_kw=(full + idle) / 2)
        out = scheduled(r, [
            {"name": "rest", "hours": 23, "utilization": 0},
            {"name": "burst", "hours": 1, "utilization": 1}])
        self.assertFalse(out["within_rack_limit"])
        self.assertEqual(out["over_limit_periods"], ["burst"])
        self.assertEqual(out["over_limit_hours"], 1)
        self.assertAlmostEqual(out["maximum_it_kw"], full)

    def test_invalid_schedules_are_rejected(self):
        valid = {"name": "a", "hours": 1, "utilization": .5}
        bad_cases = [
            [], {}, [None], [{"name": "a", "hours": 1}],
            [valid, dict(valid, name=" a ")],
            [dict(valid, hours=0)], [dict(valid, hours=True)],
            [dict(valid, utilization=float("nan"))],
            [dict(valid, utilization=1.1)], [dict(valid, typo=2)],
            [dict(valid, hours=8760), {"name": "b", "hours": 1, "utilization": 0}],
        ]
        for case in bad_cases:
            with self.subTest(case=case), self.assertRaises(ValueError):
                scheduled(R, case)

    def test_cli_and_mode_conflicts(self):
        cmd = [sys.executable, str(ROOT / "rackbudget.py"), str(ROOT / "example.json"),
               "--schedule", str(ROOT / "schedule-example.json")]
        ok = subprocess.run(cmd, capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(json.loads(ok.stdout)["hours"], 24)
        bad = subprocess.run(cmd + ["--sweep"], capture_output=True, text=True)
        self.assertEqual(bad.returncode, 2)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "bad.json"
            p.write_text('[{"name":"a","hours":1,"hours":2,"utilization":0}]')
            bad = subprocess.run(cmd[:-1] + [str(p)], capture_output=True, text=True)
            self.assertEqual(bad.returncode, 2)
            self.assertIn("duplicate", bad.stderr)
