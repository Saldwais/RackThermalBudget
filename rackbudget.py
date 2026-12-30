"""Transparent sensitivity analysis for a static AI-rack energy budget."""
from __future__ import annotations
import argparse
from dataclasses import dataclass, asdict
import json
import math
from pathlib import Path


def number(value, name, minimum=0, maximum=math.inf):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be in [{minimum}, {maximum}]")
    try:
        finite = math.isfinite(value)
    except OverflowError:
        finite = False
    if not finite:
        raise ValueError(f"{name} must be a finite number")
    return float(value)


def strict_json(text):
    """Reject duplicate keys and nonfinite JSON values (including nested data)."""
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"duplicate JSON key: {key}")
            result[key] = value
        return result
    def finite_float(value):
        result = float(value)
        if not math.isfinite(result):
            raise ValueError("nonfinite JSON number")
        return result
    def invalid_constant(value):
        raise ValueError(f"invalid JSON constant: {value}")
    return json.loads(text, object_pairs_hook=pairs, parse_float=finite_float,
                      parse_constant=invalid_constant)


def integer(value, name, minimum=1, maximum=100_000):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"{name} must be an integer in [{minimum}, {maximum}]")
    return value


@dataclass(frozen=True)
class Rack:
    servers: int
    accelerators_per_server: int
    accelerator_idle_w: float
    accelerator_full_w: float
    other_server_w: float
    rack_network_w: float
    utilization: float
    pue: float
    liquid_heat_fraction: float
    water_delta_c: float
    rack_power_limit_kw: float
    hours: float
    usd_per_kwh: float
    kg_co2e_per_kwh: float

    def __post_init__(self):
        integer(self.servers, "servers")
        integer(self.accelerators_per_server, "accelerators_per_server")
        for name in ("accelerator_idle_w", "accelerator_full_w", "other_server_w", "rack_network_w"):
            number(getattr(self, name), name, 0, 1_000_000)
        if self.accelerator_idle_w > self.accelerator_full_w:
            raise ValueError("accelerator_idle_w cannot exceed accelerator_full_w")
        for name in ("utilization", "liquid_heat_fraction"):
            number(getattr(self, name), name, 0, 1)
        number(self.pue, "pue", 1, 10)
        number(self.water_delta_c, "water_delta_c", 0.01, 100)
        number(self.rack_power_limit_kw, "rack_power_limit_kw", 0.001, 100_000)
        number(self.hours, "hours", 0, 8760)
        number(self.usd_per_kwh, "usd_per_kwh", 0, 100)
        number(self.kg_co2e_per_kwh, "kg_co2e_per_kwh", 0, 10)


def estimate(r: Rack) -> dict:
    """Power is linear between supplied idle and full draw (not measured)."""
    count = r.servers * r.accelerators_per_server
    base = r.servers * r.other_server_w + r.rack_network_w
    idle_kw = (count * r.accelerator_idle_w + base) / 1000
    peak_kw = (count * r.accelerator_full_w + base) / 1000
    it_kw = idle_kw + (peak_kw - idle_kw) * r.utilization
    site_kw = it_kw * r.pue
    liquid_kw = it_kw * r.liquid_heat_fraction
    # Heat capacity of pure water near room temperature: ~4.186 kJ/kg/K;
    # ~1 kg per litre. Not a design value for glycol/other temperatures.
    flow_l_min = liquid_kw / (4.186 * r.water_delta_c) * 60
    energy_kwh = site_kw * r.hours
    if idle_kw > r.rack_power_limit_kw:
        max_util = None  # even idle exceeds the limit
    elif peak_kw == idle_kw:
        max_util = 1.0
    else:
        max_util = min(1.0, (r.rack_power_limit_kw - idle_kw)/(peak_kw-idle_kw))
    return {
        "accelerator_count": count,
        "it_idle_kw": idle_kw, "it_peak_kw": peak_kw, "it_kw": it_kw,
        "site_kw": site_kw, "facility_overhead_kw": site_kw - it_kw,
        "rack_headroom_kw": r.rack_power_limit_kw - it_kw,
        "within_rack_limit": it_kw <= r.rack_power_limit_kw,
        "maximum_modeled_utilization": max_util,
        "liquid_heat_kw": liquid_kw, "residual_heat_kw": it_kw-liquid_kw,
        "ideal_water_flow_l_min": flow_l_min,
        "site_energy_kwh": energy_kwh,
        "energy_cost_usd": energy_kwh*r.usd_per_kwh,
        "estimated_emissions_kg_co2e": energy_kwh*r.kg_co2e_per_kwh,
    }


def sensitivity(r: Rack) -> list:
    source = asdict(r)
    return [dict(utilization=u, **estimate(Rack(**{**source, "utilization":u})))
            for u in (0, .25, .5, .75, 1)]


def scheduled(r: Rack, periods) -> dict:
    """Aggregate consecutive workload periods; override the base duration."""
    if not isinstance(periods, list) or not periods:
        raise ValueError("schedule must be a nonempty JSON array of periods")
    rows = []
    names = set()
    total_hours = 0.0
    for i, period in enumerate(periods):
        label = f"schedule period {i + 1}"
        if not isinstance(period, dict):
            raise ValueError(f"{label} must be an object")
        required = {"name", "hours", "utilization"}
        optional = {"usd_per_kwh", "kg_co2e_per_kwh", "pue"}
        if not required <= set(period) or set(period) - required - optional:
            raise ValueError(f"{label} requires name, hours, utilization; optional fields are usd_per_kwh, kg_co2e_per_kwh, pue")
        name = period["name"]
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"{label} name must be a nonempty string")
        name = name.strip()
        if name in names:
            raise ValueError(f"duplicate schedule period name: {name}")
        names.add(name)
        hours = number(period["hours"], label + " hours", 0, 8760)
        if hours == 0:
            raise ValueError(f"{label} hours must be greater than zero")
        total_hours += hours
        if total_hours > 8760:
            raise ValueError("schedule duration must not exceed 8760 hours")
        changes = {k: v for k, v in period.items() if k != "name"}
        result = estimate(Rack(**{**asdict(r), **changes}))
        rows.append({"name": name, "hours": hours,
                     "utilization": period["utilization"], **result})

    def total(key):
        return math.fsum(row[key] for row in rows)

    energy = total("site_energy_kwh")
    cost = total("energy_cost_usd")
    return {
        "mode": "scheduled",
        "hours": total_hours,
        "periods": rows,
        "it_energy_kwh": math.fsum(row["it_kw"] * row["hours"] for row in rows),
        "site_energy_kwh": energy,
        "energy_cost_usd": cost,
        "estimated_emissions_kg_co2e": total("estimated_emissions_kg_co2e"),
        "effective_usd_per_kwh": cost / energy if energy else None,
        "maximum_it_kw": max(row["it_kw"] for row in rows),
        "maximum_ideal_water_flow_l_min": max(row["ideal_water_flow_l_min"] for row in rows),
        "over_limit_periods": [row["name"] for row in rows if not row["within_rack_limit"]],
        "over_limit_hours": math.fsum(row["hours"] for row in rows if not row["within_rack_limit"]),
        "within_rack_limit": all(row["within_rack_limit"] for row in rows),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", type=Path, help="JSON file matching Rack fields")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--sweep", action="store_true", help="Show five utilization levels")
    mode.add_argument("--metered", action="store_true", help="Audit paired facility meters and optional liquid loops")
    mode.add_argument("--schedule", type=Path, help="JSON array of workload periods; overrides the scenario hours")
    args = parser.parse_args(argv)
    try:
        payload = strict_json(args.scenario.read_text(encoding="utf-8"))
        if args.metered:
            from metered import audit
            output = audit(payload)
        else:
            r = Rack(**payload)
            if args.schedule is not None:
                output = scheduled(r, strict_json(args.schedule.read_text(encoding="utf-8")))
            else:
                output = sensitivity(r) if args.sweep else estimate(r)
    except (ValueError, TypeError, OSError) as exc:
        parser.exit(2, f"Error: {exc}\n")
    print(json.dumps(output, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
