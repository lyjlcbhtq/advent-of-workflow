"""Deck Four toy catalogue, state-backed retry counter, and batch summaries for Challenge 10."""
import json
from urllib.parse import quote

TOY_WEIGHTS = {
    "TRAIN": 1200,
    "DOLL": 450,
    "KITE": 300,
    "ROBOT": 2100,
    "DRUM": 950,
    "BLOCKS": 600,
    "PUZZLE": 350,
}

RETRY_ONCE_TOY = "ROBOT"


class AssemblyLineFault(Exception):
    """Transient failure on the first assembly attempt for ROBOT in a crate."""


def attempt_state_key(crate_instance_id, toy):
    """Dapr state key scoped to the crate's child workflow instance ID and toy."""
    return f"assemble-attempt/{quote(str(crate_instance_id), safe='')}/{quote(str(toy), safe='')}"


def assemble_toy(store, crate_instance_id, toy, store_name="statestore"):
    """Record attempt count in Dapr state store; fail attempt 1 for ROBOT, succeed otherwise."""
    if toy not in TOY_WEIGHTS:
        raise ValueError(f"Unknown toy: {toy}")

    key = attempt_state_key(crate_instance_id, toy)
    raw = store.get_state(store_name=store_name, key=key).data
    attempt = (int(json.loads(raw)) if raw else 0) + 1
    store.save_state(store_name=store_name, key=key, value=json.dumps(attempt))

    if toy == RETRY_ONCE_TOY and attempt == 1:
        raise AssemblyLineFault(
            f"{toy} calibration fault on attempt {attempt} (child {crate_instance_id})"
        )

    return {"toy": toy, "weightGrams": TOY_WEIGHTS[toy]}


def summarize_crate(crate_id, assembled_toys):
    return {
        "crateId": crate_id,
        "itemCount": len(assembled_toys),
        "weightGrams": sum(item["weightGrams"] for item in assembled_toys),
    }


def summarize_batch(batch_id, crate_summaries):
    return {
        "batchId": batch_id,
        "crates": crate_summaries,
        "totalItems": sum(crate["itemCount"] for crate in crate_summaries),
        "totalWeightGrams": sum(crate["weightGrams"] for crate in crate_summaries),
    }
