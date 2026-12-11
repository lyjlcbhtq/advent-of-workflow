"""One durable observation per activity invocation. No application retry loop."""
import json
from urllib.parse import quote


class Flicker(Exception):
    """Transient tube-test failure."""


def tube_key(instance, tube_id):
    return "tube-attempt/" + quote(instance, safe="") + "/" + quote(tube_id, safe="")


def measure(store, instance, tube, store_name="statestore"):
    key = tube_key(instance, tube["tubeId"])
    data = store.get_state(store_name=store_name, key=key).data
    attempt = (int(json.loads(data)) if data else 0) + 1
    store.save_state(store_name=store_name, key=key, value=json.dumps(attempt))
    if attempt <= tube["failFirst"]:
        raise Flicker(f"{tube['tubeId']} flickered on attempt {attempt}")
    return {"tubeId": tube["tubeId"], "attempts": attempt}


def report(bank_id, results):
    worn = [item["tubeId"] for item in results if item["attempts"] > 1]
    return {"bankId": bank_id, "tubes": results, "totalAttempts": sum(item["attempts"] for item in results),
            "worn": worn, "wornCount": len(worn)}
