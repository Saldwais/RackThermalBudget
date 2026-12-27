# Lenovo ThinkSystem B200 / MLPerf Inference v5.1: measured energy audit

Fresh third-party case study, performed against RackThermalBudget Basic commit `bfc609cbe652cba2d7010320fcc707f10cf1fec7`. The local CLI SHA-256 was checked against the public pinned file: `65aed38a8c692b8ec0fb41aa0feee9a6464693fea2a4d1c730cef91847b1a0e6`. This is not a customer deployment or a test of Lenovo hardware performed by the author.

## Evidence and result

Public MLCommons archive commit `5ea4f62ef62536e6bf4d78a9b440fb9035ddfb4a`: [Lenovo SR680a V3 B200SXMx8 Llama2-70B 99% Offline run_1](https://github.com/mlcommons/inference_results_v5.1/tree/5ea4f62ef62536e6bf4d78a9b440fb9035ddfb4a/closed/Lenovo/results/SR680a_V3_B200SXMx8_TRT/llama2-70b-99/Offline/performance/run_1). Log summary reports VALID and 102,909 tokens/s. Power log SHA-256 `eb9211c613d68752a45e57910ae39a0528ca368479a9546199ed972761f92d9d`. The detailed log's power_begin/end are 07-28-2025 08:14:05.414 and 08:58:41.598. Adjacent sample timestamp spacing was at most 1.001 s. Integrated holding each reading until the next timestamp, clipped to benchmark power interval; no invented facility or cooling measurements.

| Result | Value |
|---|---:|
| Raw rows / selected sample intervals | 2991 / 2678 |
| Benchmark power window | 2676.184 seconds |
| IT-boundary AC energy computed by CLI | 7.7335276206 kWh |
| Time-weighted mean | 10.4031335043 kW |
| Recorded min / peak in window | 3.368 / 11.837 kW |
| Independent arithmetic sum of logged channel readings | 7.7335276206 kWh |
| Difference of totals | < 4e-15 kWh |
| Average AC watts divided by reported generated-token rate | 0.10109 J/token |
| Site energy / PUE / liquid heat | null (not recorded) |

Channel agreement is a logging arithmetic consistency check, not independent metering or prediction accuracy. The watts/token-rate ratio uses reported throughput and aggregate IT power, not per-request energy instrumentation. Facility draw and liquid cooling cannot be inferred from this log. Do not treat measured peak as a rack electrical sizing recommendation.

## Reproduce

Execute from the RackThermalBudget repository at the pinned Basic commit. Python 3.10+; retrieves the external benchmark data, without modifying upstream files. The CLI receives the derived sample payload via stdin.

```python
import urllib.request, datetime as dt, csv, json, hashlib, subprocess
base = ("https://raw.githubusercontent.com/mlcommons/inference_results_v5.1/"
        "5ea4f62ef62536e6bf4d78a9b440fb9035ddfb4a/closed/Lenovo/results/"
        "SR680a_V3_B200SXMx8_TRT/llama2-70b-99/Offline/performance/run_1/")
raw = urllib.request.urlopen(base + "spl.txt").read()
assert hashlib.sha256(raw).hexdigest() == "eb9211c613d68752a45e57910ae39a0528ca368479a9546199ed972761f92d9d"
fmt = "%m-%d-%Y %H:%M:%S.%f"
start = dt.datetime.strptime("07-28-2025 08:14:05.414", fmt)
end = dt.datetime.strptime("07-28-2025 08:58:41.598", fmt)
rows = [(dt.datetime.strptime(r[1], fmt), float(r[3]),
         sum(float(r[i+2]) for i,v in enumerate(r) if v in ["Ch1","Ch2","Ch3"]))
        for r in csv.reader(raw.decode().splitlines()) if r]
samples, channel_kwh = [], 0
for (t,p,c),(t2,_,_) in zip(rows, rows[1:]):
    seconds = (min(t2,end) - max(t,start)).total_seconds()
    if seconds > 0:
        samples.append({"sample_id": t.isoformat(), "duration_hours": seconds/3600, "it_kw": p/1000})
        channel_kwh += seconds*c/3600000
payload = {"scope":"Lenovo MLPerf v5.1 B200 server AC benchmark power (IT boundary only)", "samples": samples}
out = subprocess.run(["python","-B","rackbudget.py","/dev/stdin","--metered"],
                     input=json.dumps(payload), capture_output=True, text=True, check=True)
result = json.loads(out.stdout)["summary"]
print(result, channel_kwh)
print("mean/peak/min kW",result["it_energy_kwh"]/result["total_hours"],
      max(x["it_kw"] for x in samples),min(x["it_kw"] for x in samples))
```

No paid API or GPU was used to reproduce this third-party measurement audit.
