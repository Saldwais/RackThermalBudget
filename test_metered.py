import json
import math
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from metered import audit, liquid_loop
from rackbudget import strict_json

ROOT=Path(__file__).parent

def sample(sid="one", duration=1, it=10, site=12):
    return dict(sample_id=sid,duration_hours=duration,it_kw=it,site_kw=site)

def loop(name="water",flow=60,Ts=20,Tr=24,cp=4.186,rho=1):
    return dict(loop_id=name,flow_l_min=flow,supply_c=Ts,return_c=Tr,
                specific_heat_kj_kg_k=cp,density_kg_l=rho)

def payload(*rows, **options):
    return dict(scope="synthetic synchronized control volume",samples=list(rows),**options)

class TestMetered(unittest.TestCase):
    def test_ratio_of_integrated_energy(self):
        o=audit(payload(sample(duration=1,it=10,site=20),sample("two",duration=3,it=30,site=33)))["summary"]
        self.assertAlmostEqual(o["energy_weighted_pue"],1.19)
        self.assertEqual(o["it_energy_kwh"],100)
        self.assertEqual(o["site_energy_kwh"],119)
    def test_energy_overhead(self):
        r=audit(payload(sample(duration=2)))["summary"]
        self.assertEqual(r["metered_overhead_difference_kwh"],4)
    def test_expected_site_error(self):
        r=audit(payload(sample(),expected_pue=1.3))["summary"]
        self.assertAlmostEqual(r["expected_site_signed_error_pct"],100/12)
    def test_zero_it_pue_null(self):
        r=audit(payload(sample(it=0)))["summary"]
        self.assertIsNone(r["energy_weighted_pue"])
        self.assertEqual(r["warning_counts"]["zero_it_meter"],1)
    def test_zero_site_expected_error_null(self):
        r=audit(payload(sample(site=0),expected_pue=1))["summary"]
        self.assertIsNone(r["expected_site_signed_error_pct"])
    def test_absent_site_is_null(self):
        s=sample();del s["site_kw"]
        r=audit(payload(s))["summary"]
        self.assertIsNone(r["energy_weighted_pue"])
        self.assertIsNone(r["site_energy_kwh"])
        with self.assertRaises(ValueError): audit(payload(s,expected_pue=1))
    def test_mixed_site_missing_rejected(self):
        s=sample("two");del s["site_kw"]
        with self.assertRaises(ValueError): audit(payload(sample(),s))
    def test_missing_liquid_not_zero(self):
        r=audit(payload(sample()))["summary"]
        self.assertIsNone(r["liquid_sensible_heat_kwh"])
        with self.assertRaises(ValueError):audit(payload(sample(),expected_liquid_fraction=.5))
    def test_water_heat_arithmetic(self):
        self.assertAlmostEqual(liquid_loop(loop())["sensible_heat_kw"],16.744)
    def test_explicit_fluid_props(self):
        self.assertAlmostEqual(liquid_loop(loop(cp=2,rho=.5))["sensible_heat_kw"],4)
    def test_zero_flow(self):
        self.assertEqual(liquid_loop(loop(flow=0))["sensible_heat_kw"],0)
    def test_negative_delta_not_hidden(self):
        s=sample();s["loops"]=[loop(Tr=19)]
        r=audit(payload(s))
        self.assertLess(r["summary"]["liquid_sensible_heat_kwh"],0)
        self.assertEqual(r["summary"]["warning_counts"]["reverse_temperature_gradient"],1)
    def test_loop_heat_sum(self):
        s=sample(duration=2,it=100);s["loops"]=[loop(),loop("second",flow=30)]
        r=audit(payload(s))["summary"]
        self.assertAlmostEqual(r["liquid_sensible_heat_kwh"],50.232)
        self.assertAlmostEqual(r["it_minus_liquid_heat_kwh"],149.768)
    def test_loop_ids_order_independent(self):
        a=sample();b=sample("two");a["loops"]=[loop(),loop("second")];b["loops"]=list(reversed(a["loops"]))
        self.assertIsNotNone(audit(payload(a,b))["summary"]["liquid_sensible_heat_kwh"])
    def test_loop_set_mismatch_rejected(self):
        a=sample();b=sample("two");a["loops"]=[loop()];b["loops"]=[loop("other")]
        with self.assertRaises(ValueError):audit(payload(a,b))
    def test_duplicate_loop_id_rejected(self):
        s=sample();s["loops"]=[loop(),loop()]
        with self.assertRaises(ValueError):audit(payload(s))
    def test_reported_heat_comparison(self):
        s=sample();s["loops"]=[loop()];s["reported_liquid_heat_kw"]=20
        o=audit(payload(s))["summary"]
        self.assertAlmostEqual(o["computed_heat_minus_reported_kwh"],-3.256)
        self.assertAlmostEqual(o["computed_heat_vs_reported_signed_error_pct"],-16.28)
    def test_zero_reported_heat_error_null(self):
        s=sample();s["loops"]=[loop()];s["reported_liquid_heat_kw"]=0
        self.assertIsNone(audit(payload(s))["summary"]["computed_heat_vs_reported_signed_error_pct"])
    def test_report_without_loop_rejected(self):
        s=sample();s["reported_liquid_heat_kw"]=2
        with self.assertRaises(ValueError):audit(payload(s))
    def test_inconsistent_report_availability_rejected(self):
        a=sample();b=sample("two");a["loops"]=b["loops"]=[loop()];a["reported_liquid_heat_kw"]=2
        with self.assertRaises(ValueError):audit(payload(a,b))
    def test_expected_heat_error(self):
        s=sample(it=20);s["loops"]=[loop(flow=30,cp=4.0)]
        r=audit(payload(s,expected_liquid_fraction=.5))["summary"]
        self.assertEqual(r["expected_liquid_heat_kwh"],10)
        self.assertEqual(r["expected_liquid_signed_error_pct"],25)
    def test_heat_above_it_warning_not_capped(self):
        s=sample();s["loops"]=[loop()]
        r=audit(payload(s))["summary"]
        self.assertGreater(r["liquid_heat_to_it_energy_ratio"],1)
        self.assertEqual(r["warning_counts"]["liquid_heat_outside_it_range"],1)
    def test_meter_bounds(self):
        s=sample();s["meter_bounds"]={"it_abs_kw":1,"site_abs_kw":2}
        r=audit(payload(s))["summary"]
        self.assertEqual(r["pue_meter_bounds"],[10/11,14/9])
    def test_zero_denominator_bound_null(self):
        s=sample();s["meter_bounds"]={"it_abs_kw":10,"site_abs_kw":0}
        self.assertIsNone(audit(payload(s))["summary"]["pue_meter_bounds"])
    def test_sensor_bounds_corners(self):
        s=loop(flow=60,Ts=20,Tr=21,cp=4,rho=1)
        s["sensor_bounds"]={"flow_abs_l_min":6,"supply_abs_c":.2,"return_abs_c":.3}
        a,b=liquid_loop(s)["sensor_only_heat_bounds_kw"]
        self.assertAlmostEqual(a,1.8)
        self.assertAlmostEqual(b,6.6)
    def test_sensor_bound_negative_sign(self):
        s=loop(flow=1,Tr=19);s["sensor_bounds"]={"flow_abs_l_min":2,"supply_abs_c":0,"return_abs_c":0}
        a,b=liquid_loop(s)["sensor_only_heat_bounds_kw"]
        self.assertLess(a,0);self.assertEqual(b,0)
    def test_partial_bounds_propagates_null(self):
        a=sample();b=sample("two");a["loops"]=[loop()];b["loops"]=[loop()]
        a["loops"][0]["sensor_bounds"]={"flow_abs_l_min":1,"supply_abs_c":.1,"return_abs_c":.1}
        self.assertIsNone(audit(payload(a,b))["summary"]["sensor_only_liquid_heat_bounds_kwh"])
    def test_duplicate_sample_rejected(self):
        with self.assertRaises(ValueError):audit(payload(sample(),sample()))
    def test_duration_rejected(self):
        for d in [0,-1,8761]:
            with self.subTest(duration=d),self.assertRaises(ValueError):audit(payload(sample(duration=d)))
        with self.assertRaises(ValueError):audit(payload(sample(duration=8760),sample("two")))
    def test_invalid_or_huge_loop_fields(self):
        for key,value in [("flow_l_min",-1),("flow_l_min",True),("density_kg_l",0),("specific_heat_kj_kg_k",math.inf),("supply_c",10**500),("return_c",float("nan"))]:
            s=loop();s[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):liquid_loop(s)
    def test_unknown_fields_rejected(self):
        s=sample();s["IT_kw"]=0
        with self.assertRaises(ValueError):audit(payload(s))
    def test_empty_loop_set_rejected(self):
        s=sample();s["loops"]=[]
        with self.assertRaises(ValueError):audit(payload(s))
    def test_site_below_it_warns(self):
        s=sample(site=8)
        self.assertEqual(audit(payload(s))["summary"]["warning_counts"]["site_below_it_meter"],1)
    def test_cli_metered(self):
        with tempfile.TemporaryDirectory() as tmp:
            filename=Path(tmp)/"test.json"
            filename.write_text(json.dumps(payload(sample())),encoding="utf-8")
            p=subprocess.run([sys.executable,str(ROOT/"rackbudget.py"),str(filename),"--metered"],text=True,capture_output=True,check=True)
        self.assertEqual(json.loads(p.stdout)["summary"]["energy_weighted_pue"],1.2)
    def test_cli_mutually_exclusive(self):
        p=subprocess.run([sys.executable,str(ROOT/"rackbudget.py"),str(ROOT/"example.json"),"--metered","--sweep"],capture_output=True,text=True)
        self.assertEqual(p.returncode,2)
    def test_strict_json_duplicate_nested(self):
        with self.assertRaises(ValueError):strict_json('{"outer":{"a":1,"a":2}}')
    def test_strict_json_nonfinite(self):
        for x in ["NaN","Infinity","-Infinity","1e999"]:
            with self.subTest(x=x),self.assertRaises(ValueError):strict_json('{"a":'+x+'}')
    def test_ratio_overflow_rejected(self):
        with self.assertRaises(ValueError):audit(payload(sample(it=1e-320,site=1e6)))
    def test_strict_json_valid(self):
        self.assertEqual(strict_json('{"a":[1,2.5,null]}'),{"a":[1,2.5,None]})

if __name__=="__main__":unittest.main()
