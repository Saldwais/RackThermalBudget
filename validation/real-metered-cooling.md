# Paired meter and sensible cooling audit: real research data

Executed 2026-12-27 UTC on the local RackThermalBudget CLI. 63/63 local unit tests passed (24 prior planning + 39 metered audit tests). This is **not** a field certification or a prediction of actual commercial datacenter cooling performance. The replay reproduces arithmetic; its physical comparison uncovered substantial mismatch rather than concealing it.

## Measured electrical ratios

Source: [Aalborg University dataset, corrected v2](https://zenodo.org/records/24831920), archive AAU.tar.xz, MD5 e5b90aaaee89edcc7c7382937e5ad66e. 16 configuration files, 720 complete observations each (11,520); five wholly blank trailing spacer records excluded, no partial observations excluded. Each configuration was split chronologically in half (360 fit and 360 held out). Same-scope source meter totals were paired. Source documentation does not establish absolute power/time units sufficiently for claiming kW/kWh; equal-duration normalized weights used **only for ratios**, not physical energy. The model's fixed ratio from the first half was compared with the measured ratio in the second half. Independent direct ratio math matched the audit. Mean absolute relative error **3.0899%**, maximum **13.2158%**, with signed prediction errors reported rather than rounded to a perfect score. These are experimental meter ratios, not certified annual datacenter PUE.

| Configuration | Load | First-half ratio | Holdout ratio | Signed relative error % |
|---|---:|---:|---:|---:|
| Baseline | 25% | 3.4356 | 3.5643 | -3.6107 |
| Baseline | 50% | 3.2497 | 3.2518 | -0.0638 |
| Baseline | 75% | 3.2123 | 3.1053 | 3.4447 |
| Baseline | 100% | 2.9527 | 2.9979 | -1.5078 |
| Plate | 25% | 2.4627 | 2.4969 | -1.3706 |
| Plate | 50% | 2.1990 | 2.2798 | -3.5436 |
| Plate | 75% | 2.1208 | 2.1678 | -2.1669 |
| Plate | 100% | 2.0415 | 2.0866 | -2.1615 |
| PlateWall | 25% | 2.1593 | 2.1335 | 1.2054 |
| PlateWall | 50% | 2.1938 | 2.2167 | -1.0348 |
| PlateWall | 75% | 2.4233 | 2.4967 | -2.9413 |
| PlateWall | 100% | 2.0369 | 1.7991 | 13.2158 |
| Wall | 25% | 1.8634 | 1.9345 | -3.6739 |
| Wall | 50% | 2.7944 | 2.8764 | -2.8502 |
| Wall | 75% | 2.3292 | 2.3135 | 0.6798 |
| Wall | 100% | 2.1121 | 1.9931 | 5.9680 |

## Facility-water sensible heat

Source: [RISE HEATWISE OCP data](https://zenodo.org/records/23237930), archive HEATWISE_OCP_zenodo_package.zip, MD5 a4f36e66f19244f00a449428104c8e97; [publication](https://doi.org/10.1016/j.csite.2026.107650). Nine OCP Winterfell servers, hybrid experimental cooling, secondary facility-water circuit (not the phase-changing refrigerant). 728 of 739 observations have case IDs 6, 7 or 8; 11 without those labels excluded. Use original recorded facility water flow (m³/h converted to L/min), measured cold and hot temperature (°C), total server electric power (W divided by 1000), and separately reported HRU water-side power (W divided by 1000). The reported HRU quantity is **not proven independently measured**. For approximate integration, use rectangular five-minute intervals; sampling/averaging uncertainty is not resolved. Assume pure water density 1 kg/L and cp 4.186 kJ/kg/K, not verified fluid chemistry. The independently calculated sensible heat formula agrees with the CLI within 1e-12 relative tolerance.

| Case | Rows | IT kWh approx | Calculated heat kWh approx | Reported HRU heat kWh approx | Relative difference | Heat outside IT warnings |
|---|---:|---:|---:|---:|---:|---:|
| 6 | 255 | 42.4573 | 31.8926 | 8.8945 | +258.56% | 2 |
| 7 | 256 | 42.5290 | 39.2568 | 10.9792 | +257.56% | 68 |
| 8 | 217 | 37.5591 | 42.9618 | 11.8242 | +263.34% | 203 |

The result is a diagnostic, not a validated physical prediction. Differing meter scope, unknown measurement method, units/sampling, documented parasitic heat in uninsulated pipes, and thermal storage can affect these comparisons. Do not conclude either meter is incorrect from this alone. A liquid-fraction prediction calibrated from case 6 (0.75116757) underpredicted the heat inferred from cases 7 and 8 by **18.62%** and **34.33%**. Case 8's observed liquid heat/IT ratio exceeded one, another warning that the assumed rack-only boundary is not established. Total facility electric power is unavailable, so PUE is null. Sensor bounds not published here are not invented. Measured independent heat, aligned electrical boundaries, coolant properties and sensor uncertainty would be needed for stronger thermal accuracy claims.

## Reproduce

```sh
python -m unittest discover -v
python validation/replay_metered.py --aau AAU-v2.tar.xz --rise rise.zip > measured_results.json
```

The replay accepts local archives or downloads the pinned public versions, verifies their original archive checksums, parses data in memory, and invokes the actual CLI. No raw source dataset is redistributed by this repository. Python standard library, POSIX (the replay uses /dev/stdin); synthetic test fixtures run separately without network. Results intentionally preserve the negative physical finding.
