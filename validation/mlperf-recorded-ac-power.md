# Real AC-power recording validation (MLPerf Inference v5.0)

Executed 2026-12-27 UTC, using the unchanged RackThermalBudget CLI at [0411b7e](https://github.com/Saldwais/RackThermalBudget/commit/0411b7e34905a72467efcc206d909497f92a9ee9), exact local source matched the pinned GitHub file. Data: [MLCommons Inference v5.0, Fujitsu H100 NVL x8 system](https://github.com/mlcommons/inference_results_v5.0/tree/0bc17ab3f4b33f730d7869e04cc29cb70835e513/closed/Fujitsu/results/H100-NVL-94GBx8_TRT); each submission summary had VALID result. [Benchmark methodology](https://mlcommons.org/benchmarks/inference-datacenter/) measures system-level AC power at the wall.

Use only total Watts in measurements within the reported MLPerf power_begin and power_end timestamps. Split each workload in half by elapsed time, use first-half mean as static input, compare CLI-estimated energy for second-half duration against independently averaged second-half recorded AC watts times the same duration. Approximately 1 Hz sampling, 4,186 observations altogether. This is a holdout in time within each run, **not** cross-system power prediction. No thresholds or results selected after comparing.

| Workload | First-half N | Second-half N | First mean W | Held-out mean W | Predicted held-out kWh | Held-out measured-window estimate kWh | Signed relative error |
|---|---:|---:|---:|---:|---:|---:|---:|
| GPT-J 99 Offline | 406 | 406 | 5009.699 | 4935.216 | 0.564894 | 0.556495 | +1.509% |
| GPT-J 99 Server | 311 | 311 | 4995.394 | 5025.002 | 0.432005 | 0.434566 | -0.589% |
| Llama2 70B 99 Offline | 1376 | 1376 | 5009.735 | 4894.358 | 1.914779 | 1.870681 | +2.357% |

Three independent workloads showed absolute errors between 0.589% and 2.357% for same-run steady aggregate forecasting. The second half duration in hours was 0.11276, 0.08648069444444444 and 0.38221166666666667 respectively. Held-out power derived from sampled AC data, not directly a kWh meter reading.

## Critical boundary and interpretation

The total observed server AC power was mapped to `other_server_w` as an aggregate always-present draw for one server. Accelerator fields zero only to avoid double-counting, eight accelerators recorded as system metadata. PUE = 1 means accounting only to the measured wall-power boundary, not measured building PUE. Liquid fraction 0 disables cooling estimation, not evidence of air cooling. Water delta, rate, emissions and rack limit fields are inert placeholders for this calculation; do not interpret headroom, utilization, cooling, cost or emissions outputs. No measured component idle/full power, electrical limit, water flow, liquid fraction, actual facility cooling or PUE data were available. No facility thermal engineering validation, production hardware control, paid GPU or AI API. Do not present 2.357% as generalized accuracy.

## Reproduce

Checkout the calculator at the above commit. Run from repo root (Python 3.12, POSIX /dev/stdin). Public raw files are fetched and not redistributed.

```python
import urllib.request, json, datetime, csv, statistics, subprocess, sys
from pathlib import Path
rev = "0bc17ab3f4b33f730d7869e04cc29cb70835e513"
base = f"https://raw.githubusercontent.com/mlcommons/inference_results_v5.0/{rev}/closed/Fujitsu/results/H100-NVL-94GBx8_TRT/"
def get(path): return urllib.request.urlopen(base+path, timeout=60).read().decode()
def parse(t): return datetime.datetime.strptime(t, "%m-%d-%Y %H:%M:%S.%f")
for case in ("gptj-99/Offline", "gptj-99/Server", "llama2-70b-99/Offline"):
    prefix = case+"/performance/run_1/"
    events = [json.loads(x.split(":::MLLOG ",1)[1]) for x in get(prefix+"mlperf_log_detail.txt").splitlines() if x.startswith(":::MLLOG ")]
    start = parse(next(x["value"] for x in events if x["key"]=="power_begin"))
    end = parse(next(x["value"] for x in events if x["key"]=="power_end"))
    half = start+(end-start)/2
    samples = [(parse(r[1]),float(r[3])) for r in csv.reader(get(prefix+"spl.txt").splitlines()) if len(r)>=4 and r[0]=="Time" and r[2]=="Watts" and start<parse(r[1])<end]
    first = [w for t,w in samples if t<half]
    held = [w for t,w in samples if t>=half]
    mean = statistics.mean(first)
    duration = (end-half).total_seconds()/3600
    cfg = dict(servers=1,accelerators_per_server=8,accelerator_idle_w=0,accelerator_full_w=0,other_server_w=mean,rack_network_w=0,utilization=1,pue=1,liquid_heat_fraction=0,water_delta_c=10,rack_power_limit_kw=100,hours=duration,usd_per_kwh=0,kg_co2e_per_kwh=0)
    result = subprocess.run([sys.executable,"rackbudget.py","/dev/stdin"],input=json.dumps(cfg),text=True,capture_output=True,check=True)
    predicted = json.loads(result.stdout)["site_energy_kwh"]
    expected = statistics.mean(held)*duration/1000
    print(case,len(first),len(held),predicted,expected,100*(predicted/expected-1))
```

Source raw `spl.txt` SHA-256, in table order:
- `46c757e35e9be0f688c15d475896d1102087853690a86fe7b5eda4643522249c`
- `d9c6cba41c78190009103ce53dc0273bb8919b2efb13fc355f01493a398544b8`
- `d80639dca2935525eb951ffc2b155094e0e80795cc635e4c447fabbdf2a835c9`.
