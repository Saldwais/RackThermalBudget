# RackThermalBudget

[![RackThermalBudget project showcase and documented evidence](docs/marketing/project-evidence.jpg)](https://github.com/Saldwais/RackThermalBudget/blob/main/validation/case-studies/lenovo-b200-mlperf-v51.md)

**[Explore the documented evidence](https://github.com/Saldwais/RackThermalBudget/blob/main/validation/case-studies/lenovo-b200-mlperf-v51.md)** · [View original project artwork](docs/marketing/project-cover.jpg)

[![CI](https://github.com/Saldwais/RackThermalBudget/actions/workflows/ci.yml/badge.svg)](https://github.com/Saldwais/RackThermalBudget/actions/workflows/ci.yml)

An open-source, dependency-free **planning calculator** for the AI infrastructure energy/cooling gap. Estimate rack IT draw and headroom, facility-equivalent draw with PUE, ideal liquid heat-removal flow, energy cost and carbon intensity, then sweep utilization to reveal a constraint.

## Try it

Python 3.10 or later.

```sh
python rackbudget.py example.json
python rackbudget.py example.json --sweep
python -m unittest discover -v
```

The included synthetic scenario contains 32 accelerators: at 75% utilization, the model yields 16.34 kW IT, 3.66 kW rack headroom, 19.608 kW PUE-adjusted draw, 13.072 kW liquid heat load, ~18.74 L/min ideal pure-water flow, and $1,694.13 estimated electricity cost over 720 hours. At 100% utilization, 20.5 kW exceeds the illustrative 20 kW rack limit. These are calculator results, not measured data.

## Inputs and units

Edit `example.json`. All power inputs ending in `_w` are watts; limits in kW. Server count and accelerators per server are positive integers. `other_server_w` is constant per server and excludes accelerators, `rack_network_w` is constant across the rack. Draw is linearly interpolated from supplied accelerator idle to full watts. Utilization and fraction of IT heat handled by liquid range from 0 to 1. PUE is the ratio of total facility to IT energy, at least 1. Water temperature rise is °C. Hours are 0–8,760; electricity rate is USD/kWh, emissions factor kg CO2e/kWh. The CLI rejects nonfinite and out-of-range inputs.

## Method

- IT kW = (accelerator count × interpolated draw + server overhead + rack network watts)/1,000.
- PUE-adjusted kW = IT kW × PUE; assumes a constant PUE and apportions facility overhead to the rack.
- Site energy = PUE-adjusted kW × hours. Electricity cost and carbon estimates apply supplied rates.
- Ideal flow L/min ≈ liquid heat kW × 60 / (4.186 × water temperature rise °C), using approximate pure-water heat capacity 4.186 kJ/kg/K and density 1 kg/L.
- Headroom = rack limit − IT draw. Maximum modeled utilization is null when idle exceeds the rack limit.

## Limitations

This is sensitivity analysis, not a live datacenter control system, thermal simulation, electrical design, cooling-system certification, or sizing recommendation. Actual draw is nonlinear and time-varying; PUE changes with weather and load; plumbing design requires pressure drop, coolant properties, pumps, safety margins, heat transfer, and qualified engineering. Excludes demand charges, facility allocation nuances, embodied carbon, and other cost components. Use measured inputs and appropriate safety procedures. No hardware accesses, paid services, or network requests.

MIT • Saleh Aldwais, Ph.D.

## QA coverage

24 planning unittest methods: idle/peak/load interpolation; facility/PUE arithmetic; power limit/headroom including exact equality; idle overload and max utilization; heat balance; pure-water flow; energy/cost/emissions; zero liquid and duration; utilization sweep and monotonicity; invalid, nonfinite and oversized inputs; valid and invalid CLI invocations. Includes synthetic scenarios; the prior MLPerf AC power validation and the new paired-meter research replay also evaluate real observations.

## Metered audit (optional)

```sh
python rackbudget.py metered-example.json --metered
python -m unittest discover -v
python validation/replay_metered.py
```

This separate mode audits recorded, synchronized, nonoverlapping intervals. Its example is synthetic. At the top level provide a descriptive `scope` and `samples`; optional `expected_pue` and `expected_liquid_fraction` are externally specified predictions, not measured inputs. Each interval requires a unique `sample_id`, positive `duration_hours` (hours), and `it_kw` (kW). Optional `site_kw` (kW) must represent the same facility boundary, period and IT load. Omit site power entirely if unavailable: PUE remains null rather than estimated. Optional `meter_bounds` records absolute bounds `it_abs_kw` and (if a site meter exists) `site_abs_kw`.

Optional `loops` are synchronized observations, each with a unique `loop_id`, `flow_l_min`, `supply_c`, `return_c`, `specific_heat_kj_kg_k` and `density_kg_l`. These must be appropriate for the **single-phase** coolant, not phase-changing refrigerant. Optional `sensor_bounds` gives absolute `flow_abs_l_min`, `supply_abs_c`, `return_abs_c`. Optional `reported_liquid_heat_kw` is a separately reported comparable heat value (not necessarily independent). Do not mix differing meter boundaries, loop sets or overlapping intervals. Input rows must have consistent meter/loop availability. Bounds are conservative arithmetic with fixed fluid properties; not a full uncertainty budget or confidence interval.

Reports include duration-weighted energy ratios, signed sensible heat, heat/IT residuals, reported heat differences and warnings for inconsistent scope (negative heat, heat outside IT range, site below IT). A warning is not proof of a faulty sensor; thermal storage, parasitic heat and meter boundaries can differ. Strict JSON rejects duplicate keys and nonfinite values. This mode is an audit, not a certification or cooling control system.

**63 local tests**: 24 planning and 39 additional metered audit/CLI tests. The external [measured cooling and paired-meter validation](validation/real-metered-cooling.md) covers public research data, reports genuine mismatches, and distinguishes observed evidence from modeled properties. It needs network access only if external archives are not already available.

## Workload schedules and time-of-use electricity

```sh
python rackbudget.py example.json --schedule schedule-example.json
```

The schedule is a JSON array of consecutive periods. Each period needs a unique `name`, positive `hours`, and `utilization` between 0 and 1. Optional `usd_per_kwh`, `kg_co2e_per_kwh`, and `pue` override the base scenario for that period. The sum of period hours replaces the base scenario's `hours` and cannot exceed 8,760. The report totals energy, cost, and emissions and identifies each period above the rack power limit, even when average power would be acceptable. The bundled day is synthetic.

## Latest verification

On December 30, 2026, `python3 -m unittest discover -v`: **67/67 tests passed**. See [verification results](validation/2026-12-30-development.md). The included schedule is synthetic. No physical rack or cooling measurements were made.
