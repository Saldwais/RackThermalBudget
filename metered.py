"""Metered energy and sensible single-phase heat accounting, not sizing/certification."""
from __future__ import annotations
import math

from rackbudget import number

MAX_POWER = 1_000_000
MAX_FLOW = 10_000_000
MAX_DURATION_H = 8760


def fields(value, required, optional, name):
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a JSON object")
    extra = value.keys() - required - optional
    missing = required - value.keys()
    if extra or missing:
        raise ValueError(f"{name}: missing={sorted(missing)}, unknown={sorted(extra)}")


def label(value, name):
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise ValueError(f"{name} must be a nonempty string (max 200 chars)")
    return value


def bounded(value, name, hi, low=0):
    return number(value, name, low, hi)


def interval(value, halfwidth, nonnegative=False):
    return [max(0, value - halfwidth) if nonnegative else value - halfwidth,
            value + halfwidth]


def ratio(numerator, denominator):
    if denominator <= 0:
        return None
    value = numerator / denominator
    if not math.isfinite(value):
        raise ValueError("ratio outside finite numeric range")
    return value


def percent_error(predicted, observed):
    q = ratio(predicted - observed, abs(observed))
    if q is None:
        return None
    error = 100 * q
    if not math.isfinite(error):
        raise ValueError("percent error outside finite numeric range")
    return error


def liquid_loop(row):
    """Signed sensible heat flow; properties must be explicitly supplied."""
    fields(row, {"loop_id", "flow_l_min", "supply_c", "return_c", "specific_heat_kj_kg_k",
                 "density_kg_l"}, {"sensor_bounds"}, "loop")
    name = label(row["loop_id"], "loop_id")
    flow = bounded(row["flow_l_min"], "flow_l_min", MAX_FLOW)
    supply = bounded(row["supply_c"], "supply_c", 200, -100)
    ret = bounded(row["return_c"], "return_c", 200, -100)
    cp = bounded(row["specific_heat_kj_kg_k"], "specific_heat_kj_kg_k", 20, .01)
    rho = bounded(row["density_kg_l"], "density_kg_l", 20, .01)
    dtemp = ret - supply
    factor = cp * rho / 60
    heat = factor * flow * dtemp
    bounds = None
    if "sensor_bounds" in row:
        s = row["sensor_bounds"]
        fields(s, {"flow_abs_l_min", "supply_abs_c", "return_abs_c"}, set(), "sensor_bounds")
        f = bounded(s["flow_abs_l_min"], "flow_abs_l_min", MAX_FLOW)
        ts = bounded(s["supply_abs_c"], "supply_abs_c", 100)
        tr = bounded(s["return_abs_c"], "return_abs_c", 100)
        flow_bounds = interval(flow, f, nonnegative=True)
        dt_bounds = interval(dtemp, ts + tr)
        corners = [factor * x * y for x in flow_bounds for y in dt_bounds]
        bounds = [min(corners), max(corners)]
    return {"loop_id": name, "delta_c": dtemp, "sensible_heat_kw": heat,
            "sensor_only_heat_bounds_kw": bounds, "reverse_temperature_gradient": dtemp < 0}


def sum_bounds(bounds, durations):
    if any(b is None for b in bounds):
        return None
    return [math.fsum(b[i] * d for b, d in zip(bounds, durations)) for i in (0, 1)]


def audit(payload):
    """Audit synchronized, nonoverlapping, duration-weighted metered observations."""
    fields(payload, {"scope", "samples"}, {"expected_pue", "expected_liquid_fraction"}, "metered")
    scope = label(payload["scope"], "scope")
    expected_pue = bounded(payload["expected_pue"], "expected_pue", 10, 1) if "expected_pue" in payload else None
    expected_liquid = bounded(payload["expected_liquid_fraction"], "expected_liquid_fraction", 1) if "expected_liquid_fraction" in payload else None
    samples = payload["samples"]
    if not isinstance(samples, list) or not 1 <= len(samples) <= 100_000:
        raise ValueError("samples must be an array of 1 to 100000 observations")
    results, ids, durations, loop_ids = [], set(), [], None
    site_available = reported_heat_available = None
    for sample in samples:
        fields(sample, {"sample_id", "duration_hours", "it_kw"},
               {"site_kw", "loops", "meter_bounds", "reported_liquid_heat_kw"}, "sample")
        sid = label(sample["sample_id"], "sample_id")
        if sid in ids:
            raise ValueError(f"duplicate sample_id: {sid}")
        ids.add(sid)
        duration = bounded(sample["duration_hours"], "duration_hours", MAX_DURATION_H, 1e-12)
        durations.append(duration)
        it = bounded(sample["it_kw"], "it_kw", MAX_POWER)
        site = bounded(sample["site_kw"], "site_kw", MAX_POWER) if "site_kw" in sample else None
        has_site = site is not None
        if site_available is None:
            site_available = has_site
        elif site_available != has_site:
            raise ValueError("site meter availability must be consistent; split unmatched periods")
        reported_heat = (bounded(sample["reported_liquid_heat_kw"], "reported_liquid_heat_kw", MAX_POWER, -MAX_POWER)
                         if "reported_liquid_heat_kw" in sample else None)
        has_report = reported_heat is not None
        if reported_heat_available is None:
            reported_heat_available = has_report
        elif reported_heat_available != has_report:
            raise ValueError("reported liquid heat availability must be consistent")
        it_bounds = site_bounds = None
        if "meter_bounds" in sample:
            b = sample["meter_bounds"]
            fields(b, {"it_abs_kw", "site_abs_kw"} if has_site else {"it_abs_kw"}, set(), "meter_bounds")
            it_bounds = interval(it, bounded(b["it_abs_kw"], "it_abs_kw", MAX_POWER), True)
            if has_site:
                site_bounds = interval(site, bounded(b["site_abs_kw"], "site_abs_kw", MAX_POWER), True)
        loops = None
        if "loops" in sample:
            supplied = sample["loops"]
            if not isinstance(supplied, list) or not 1 <= len(supplied) <= 1000:
                raise ValueError("loops must contain 1 to 1000 synchronized loop observations")
            loops = [liquid_loop(x) for x in supplied]
            ids_in_sample = {x["loop_id"] for x in loops}
            if len(ids_in_sample) != len(loops):
                raise ValueError("duplicate loop_id in sample")
        else:
            ids_in_sample = set()
        if loop_ids is None:
            loop_ids = ids_in_sample
        elif loop_ids != ids_in_sample:
            raise ValueError("loop sets must be identical across samples; split unmatched periods")
        heat = math.fsum(x["sensible_heat_kw"] for x in loops) if loops is not None else None
        heat_bounds = sum_bounds([x["sensor_only_heat_bounds_kw"] for x in loops], [1]*len(loops)) if loops is not None else None
        if has_report and loops is None:
            raise ValueError("reported_liquid_heat_kw requires paired liquid loops")
        warnings = []
        if has_site and site < it:
            warnings.append("site_below_it_meter")
        if it == 0:
            warnings.append("zero_it_meter")
        if loops is not None:
            if any(x["reverse_temperature_gradient"] for x in loops):
                warnings.append("reverse_temperature_gradient")
            if heat < 0 or heat > it:
                warnings.append("liquid_heat_outside_it_range")
        results.append({"sample_id": sid, "duration_hours": duration, "it_kw": it,
                        "site_kw": site, "pue": ratio(site,it) if has_site else None,
                        "metered_overhead_difference_kw": site-it if has_site else None,
                        "reported_liquid_heat_kw": reported_heat,
                        "liquid_heat_minus_reported_kw": heat-reported_heat if has_report else None,
                        "liquid_sensible_heat_kw": heat,
                        "liquid_heat_to_it_ratio": ratio(heat,it) if heat is not None else None,
                        "it_minus_liquid_heat_kw": it-heat if heat is not None else None,
                        "loops": loops, "sensor_only_heat_bounds_kw": heat_bounds,
                        "it_meter_bounds_kw": it_bounds, "site_meter_bounds_kw": site_bounds,
                        "warnings": warnings})
    if expected_pue is not None and not site_available:
        raise ValueError("expected_pue requires paired site power")
    if expected_liquid is not None and not loop_ids:
        raise ValueError("expected_liquid_fraction requires paired liquid loop measurements")
    hours = math.fsum(durations)
    if hours > MAX_DURATION_H:
        raise ValueError("total duration must not exceed 8760 hours; split longer observations")
    it_energy = math.fsum(x["it_kw"] * d for x,d in zip(results,durations))
    site_energy = math.fsum(x["site_kw"] * d for x,d in zip(results,durations)) if site_available else None
    reported_heat_energy = math.fsum(x["reported_liquid_heat_kw"] * d for x,d in zip(results,durations)) if reported_heat_available else None
    heat_energy = math.fsum(x["liquid_sensible_heat_kw"] * d for x,d in zip(results,durations)) if loop_ids else None
    it_bounds = sum_bounds([x["it_meter_bounds_kw"] for x in results], durations)
    site_bounds = sum_bounds([x["site_meter_bounds_kw"] for x in results], durations)
    heat_bounds = sum_bounds([x["sensor_only_heat_bounds_kw"] for x in results], durations) if loop_ids else None
    pue_bounds = ([ratio(site_bounds[0],it_bounds[1]),ratio(site_bounds[1],it_bounds[0])]
                  if it_bounds is not None and site_bounds is not None and it_bounds[0]>0 else None)
    expected_site = expected_pue * it_energy if expected_pue is not None else None
    expected_heat = expected_liquid * it_energy if expected_liquid is not None else None
    summary = {"sample_count": len(results), "total_hours": hours,
               "it_energy_kwh": it_energy, "site_energy_kwh": site_energy,
               "metered_overhead_difference_kwh": site_energy-it_energy if site_available else None,
               "energy_weighted_pue": ratio(site_energy,it_energy) if site_available else None,
               "pue_meter_bounds": pue_bounds, "liquid_sensible_heat_kwh": heat_energy,
               "sensor_only_liquid_heat_bounds_kwh": heat_bounds,
               "reported_liquid_heat_kwh": reported_heat_energy,
               "computed_heat_minus_reported_kwh": heat_energy-reported_heat_energy if reported_heat_available else None,
               "computed_heat_vs_reported_signed_error_pct": percent_error(heat_energy,reported_heat_energy) if reported_heat_available else None,
               "liquid_heat_to_it_energy_ratio": ratio(heat_energy,it_energy) if heat_energy is not None else None,
               "it_minus_liquid_heat_kwh": it_energy-heat_energy if heat_energy is not None else None,
               "expected_site_energy_kwh": expected_site,
               "expected_site_signed_error_pct": percent_error(expected_site,site_energy) if expected_site is not None else None,
               "expected_liquid_heat_kwh": expected_heat,
               "expected_liquid_signed_error_pct": percent_error(expected_heat,heat_energy) if expected_heat is not None else None,
               "warning_counts": {k: sum(k in x["warnings"] for x in results)
                                  for k in ("site_below_it_meter","zero_it_meter","reverse_temperature_gradient","liquid_heat_outside_it_range")}}
    return {"scope": scope, "summary": summary, "samples": results,
            "limitations": ["User must align meter boundaries, timestamps, loop direction and nonoverlapping durations.",
                            "Heat is sensible single-phase flow x density x specific heat x return-minus-supply, not a cooling meter or heat-transfer model.",
                            "Missing site or liquid data is null, never zero; IT-minus-liquid is a boundary difference, not an identified loss or cooling fraction.",
                            "Reported liquid heat may itself be derived; agreement is a consistency check, not independent calorimetry.",
                            "Bounds are worst-case sensor-only intervals conditional on fixed fluid properties, not statistical confidence or installation certification.",
                            "Expected-energy comparisons test supplied assumptions on observations; no automatic calibration or acceptance threshold."]}
