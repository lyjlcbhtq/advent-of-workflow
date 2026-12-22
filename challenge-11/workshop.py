"""Southern Workshop paint rules, state-backed retry counter, and shipment summaries (Challenge 11)."""
import json
from urllib.parse import quote

DEFAULT_WORKSHOP_APP_ID = "southern-workshop"
RETRY_ONCE_TOY = "KITE"


class PaintBoothFault(Exception):
    """Transient paint-booth fault on the first attempt for KITE in a shipment."""


def attempt_state_key(workflow_instance_id, toy):
    """Dapr state key scoped to the workflow instance ID and toy."""
    return (
        f"paint-attempt/"
        f"{quote(str(workflow_instance_id), safe='')}/"
        f"{quote(str(toy), safe='')}"
    )


def paint_toy(
    store,
    workflow_instance_id,
    toy,
    colour,
    *,
    store_name="statestore",
    app_id=DEFAULT_WORKSHOP_APP_ID,
):
    """Persist attempt count in Dapr state store; fail attempt 1 for KITE, pass otherwise."""
    key = attempt_state_key(workflow_instance_id, toy)
    raw = store.get_state(store_name=store_name, key=key).data
    attempt = (int(json.loads(raw)) if raw else 0) + 1
    store.save_state(store_name=store_name, key=key, value=json.dumps(attempt))

    if toy == RETRY_ONCE_TOY and attempt == 1:
        raise PaintBoothFault(
            f"{toy} spray nozzle fault on attempt {attempt} (instance {workflow_instance_id})"
        )

    return {
        "toy": toy,
        "colour": colour,
        "paintedBy": app_id,
        "attempts": attempt,
    }


def check_quality(painted_toys, expected_colour, *, app_id=DEFAULT_WORKSHOP_APP_ID):
    """Verify that every painted toy carries the requested colour."""
    passed = bool(painted_toys) and all(
        item.get("colour") == expected_colour for item in painted_toys
    )
    return {
        "passed": passed,
        "checkedBy": app_id,
    }


def summarize_shipment(shipment_id, colour, painted_toys, carrier, quality_result):
    """Assemble the final shipment result including total paintAttempts across retries."""
    return {
        "shipmentId": shipment_id,
        "colour": colour,
        "toys": painted_toys,
        "paintAttempts": sum(int(item["attempts"]) for item in painted_toys),
        "carrier": carrier,
        "qualityCheck": quality_result,
    }
