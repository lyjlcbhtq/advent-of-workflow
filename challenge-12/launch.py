"""Pure domain helpers for Challenge 12: Christmas Eve Launch."""
import math

DEFAULT_HANGAR_APP_ID = "hangar"
HOUSEHOLDS_PER_LOAD = 50
FUEL_KG_PER_LOAD = 90


def compute_sleigh_loads(households):
    """Households divided by 50, rounded up."""
    n = int(households)
    if n < 0:
        raise ValueError(f"Households must be non-negative, got {households}")
    return math.ceil(n / HOUSEHOLDS_PER_LOAD)


def build_district_manifest(district, households, sleigh_loads):
    """Build one district's manifest record."""
    return {
        "district": district,
        "households": int(households),
        "sleighLoads": int(sleigh_loads),
        "manifestId": f"MAN-{district}",
    }


def compute_fuel(total_sleigh_loads, *, app_id=DEFAULT_HANGAR_APP_ID):
    """Pure hangar fuel calculation: 90 kg per sleigh load."""
    loads = int(total_sleigh_loads)
    if loads < 0:
        raise ValueError(f"totalSleighLoads must be non-negative, got {total_sleigh_loads}")
    return {
        "fuelKg": loads * FUEL_KG_PER_LOAD,
        "fueledBy": app_id,
    }


def summarize_launch(launch_id, district_plans, fuel_result, decision):
    """Build the final Christmas Eve Launch result."""
    total_loads = sum(int(d["sleighLoads"]) for d in district_plans)
    if decision == "go":
        status = "launched"
    elif decision == "hold-expired":
        status = "hold-expired"
    else:
        status = "aborted"
    return {
        "launchId": launch_id,
        "status": status,
        "districts": district_plans,
        "totalSleighLoads": total_loads,
        "fuelKg": int(fuel_result["fuelKg"]),
        "fueledBy": fuel_result["fueledBy"],
        "decision": decision,
    }
