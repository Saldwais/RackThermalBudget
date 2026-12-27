# RackThermalBudget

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

24 distinct unittest methods: idle/peak/load interpolation; facility/PUE arithmetic; power limit/headroom including exact equality; idle overload and max utilization; heat balance; pure-water flow; energy/cost/emissions; zero liquid and duration; utilization sweep and monotonicity; invalid, nonfinite and oversized inputs; valid and invalid CLI invocations. Synthetic scenarios only.
