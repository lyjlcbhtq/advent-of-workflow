"""Route planning rules and durable airspace check state for Challenge 09."""
import json
from urllib.parse import quote

REGION_LEGS = {
    "north": 4,
    "east": 3,
    "south": 5,
    "west": 2,
}


class AirspaceUnavailable(Exception):
    """Transient airspace check failure on the first attempt."""


def plan_region_legs(region):
    if region not in REGION_LEGS:
        raise ValueError(f"Unknown region: {region}")
    return {"region": region, "legs": REGION_LEGS[region]}


def airspace_key(instance_id):
    return "airspace-attempt/" + quote(str(instance_id), safe="")


def probe_airspace(store, instance_id, store_name="statestore"):
    """Persist attempt count in a Dapr state store; fail attempt 1, clear attempt 2+."""
    key = airspace_key(instance_id)
    data = store.get_state(store_name=store_name, key=key).data
    attempt = (int(json.loads(data)) if data else 0) + 1
    store.save_state(store_name=store_name, key=key, value=json.dumps(attempt))
    if attempt == 1:
        raise AirspaceUnavailable(f"Airspace telemetry temporarily unavailable on attempt {attempt}")
    return "clear"


def summarize_v1(route_id, planned):
    return {
        "routeId": route_id,
        "version": "v1",
        "regions": planned,
        "totalLegs": sum(item["legs"] for item in planned),
    }


def summarize_v2(route_id, planned, airspace):
    return {
        "routeId": route_id,
        "version": "v2",
        "regions": planned,
        "airspace": airspace,
        "totalLegs": sum(item["legs"] for item in planned),
    }
