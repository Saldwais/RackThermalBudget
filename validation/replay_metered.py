"""Reproduce external meter/heat audit from two public pinned research archives.
Run in repo root with --help; only Python standard library and CLI are used.
No raw third-party data republished.
"""
import argparse
import csv
import io
import hashlib
import json
import math
from pathlib import Path
import statistics
import subprocess
import sys
import tarfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
AAU_URL = "https://zenodo.org/api/records/24831920/files/AAU.tar.xz/content"
AAU_MD5 = "e5b90aaaee89edcc7c7382937e5ad66e"
RISE_URL = "https://zenodo.org/api/records/23237930/files/HEATWISE_OCP_zenodo_package.zip/content"
RISE_MD5 = "a4f36e66f19244f00a449428104c8e97"


def retrieve(path, url, digest):
    result = path.read_bytes() if path.exists() else urllib.request.urlopen(url, timeout=60).read()
    if hashlib.md5(result).hexdigest() != digest:
        raise ValueError(f"source checksum mismatch: {path}")
    return result


def run_cli(payload):
    p=subprocess.run([sys.executable,str(ROOT/"rackbudget.py"),"/dev/stdin","--metered"],input=json.dumps(payload,allow_nan=False),text=True,capture_output=True,check=True)
    return json.loads(p.stdout)


def aau_check(data):
    # Equal-duration samples; timestamp unit not present in the source metadata.
    # Use normalized weights for ratio comparisons ONLY, not physical kWh.
    reports=[]
    with tarfile.open(fileobj=io.BytesIO(data),mode="r:xz") as t:
        members=[x for x in t.getmembers() if x.isfile() and x.name.endswith(".csv")]
        for entry in sorted(members,key=lambda x:x.name):
            rows=list(csv.DictReader(io.StringIO(t.extractfile(entry).read().decode("utf-8-sig"))))
            raw_count=len(rows)
            # Five archive entries end with an entirely blank spacer row; drop
            # only wholly blank records, reject any partial missing meter row.
            rows=[x for x in rows if any(str(v or "").strip() for v in x.values())]
            ts=[float(x["time"]) for x in rows]
            assert len(rows)==720 and all(b-a==2 for a,b in zip(ts,ts[1:]))
            samples=[dict(sample_id=x["time"],duration_hours=1/len(rows),
                          it_kw=float(x["P_IT"]),site_kw=float(x["P_DC"])) for x in rows]
            n=len(samples)//2
            fit=samples[:n]; held=samples[n:]
            scope=entry.name+" ratio-only equal sample weights, original numeric scale"
            baseline=run_cli(dict(scope=scope,samples=fit))["summary"]["energy_weighted_pue"]
            measured=run_cli(dict(scope=scope,samples=held,expected_pue=baseline))["summary"]
            independent=math.fsum(x["site_kw"] for x in held)/math.fsum(x["it_kw"] for x in held)
            assert math.isclose(measured["energy_weighted_pue"],independent,rel_tol=1e-12)
            reports.append(dict(name=entry.name,raw_count=raw_count,blank_rows=raw_count-len(rows),n_train=n,n_held=len(held),fit_ratio=baseline,
                                held_ratio=measured["energy_weighted_pue"],
                                signed_error_pct=measured["expected_site_signed_error_pct"],
                                warnings=measured["warning_counts"]))
    assert len(reports)==16
    return reports


def rise_check(data):
    # The facility water loop is single-phase water by source description.
    # Use approximate pure-water properties (actual composition not established).
    # No total facility power is present: site_kw intentionally omitted.
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        rows=list(csv.DictReader(io.StringIO(z.read("zenodo_package/data/ocp_hybrid_cooling_5min.csv").decode())))
    results={}
    for case in ("6","7","8"):
        selection=[x for x in rows if x["case_id"]==case]
        samples=[]
        for x in selection:
            samples.append(dict(sample_id=x["time_local"],duration_hours=5/60,
                                it_kw=float(x["total_server_power_W"])/1000,
                                reported_liquid_heat_kw=float(x["hru_water_side_cooling_power_W"])/1000,
                                loops=[dict(loop_id="facility_water",flow_l_min=float(x["facility_water_flow_m3_h"])*1000/60,
                                            supply_c=float(x["facility_water_T_cold_C"]),return_c=float(x["facility_water_T_hot_C"]),
                                            specific_heat_kj_kg_k=4.186,density_kg_l=1)]))
        scope="RISE experimental hybrid case "+case+"; server electricity and facility-water boundary, no site meter"
        out=run_cli(dict(scope=scope,samples=samples))["summary"]
        physical=math.fsum(float(x["facility_water_flow_m3_h"])*1000/3600*4.186*
                           (float(x["facility_water_T_hot_C"])-float(x["facility_water_T_cold_C"]))*5/60
                           for x in selection)
        assert math.isclose(out["liquid_sensible_heat_kwh"],physical,rel_tol=1e-12)
        assert out["energy_weighted_pue"] is None
        results[case]={"total_source_rows":len(rows),"samples":samples,"audit":out,"scope":scope}
    fit=results["6"]["audit"]["liquid_heat_to_it_energy_ratio"]
    # Calibration is descriptive: if the observed share itself isn't in [0,1],
    # the declared heat boundary isn't suitable for this planning assumption.
    if not 0<=fit<=1:
        raise ValueError("case 6 heat/IT ratio isn't a valid planning fraction")
    for case in ("7","8"):
        p=results[case]
        p["heldout_prediction"]=run_cli(dict(scope=p["scope"],samples=p["samples"],expected_liquid_fraction=fit))["summary"]
    return {"fit_case":"6","fit_fraction":fit,
            "cases":{k:{i:v for i,v in p.items() if i!="samples"} for k,p in results.items()}}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--aau",type=Path,default=Path("AAU-v2.tar.xz"))
    p.add_argument("--rise",type=Path,default=Path("rise.zip"))
    args=p.parse_args()
    out={"aau":aau_check(retrieve(args.aau,AAU_URL,AAU_MD5)),
         "rise":rise_check(retrieve(args.rise,RISE_URL,RISE_MD5))}
    print(json.dumps(out,indent=2,allow_nan=False))

if __name__=="__main__":
    main()
