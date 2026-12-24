"""App A (`station`): hosts the `christmas_eve_launch` capstone workflow (Challenge 12).

Composes five distinct Dapr Workflow patterns in one launch:
1. Fan-out / fan-in (`when_all`) across all districts.
2. Child workflows (`call_child_workflow` -> `plan_district`) per district.
3. Task chaining (`calculate_loads` -> `build_manifest` inside each child, and
   district planning -> remote fueling -> go-no-go release in the parent).
4. Cross-app activity call with SDK `RetryPolicy` (`ctx.call_activity("fuel-sleigh",
   ..., retry_policy=FUEL_RETRY_POLICY, app_id="hangar")`).
5. External event raced against a durable timer (`wait_for_external_event("go-no-go")`
   vs `create_timer` via `when_any`).

`fuel-sleigh` is NEVER registered in `station`; it runs exclusively in `hangar`.
The workflow is driven externally via `console.py` (Dapr Workflow Management API).
"""
import argparse
from datetime import timedelta
import os
from pathlib import Path
import signal
import time

from dapr.ext.workflow import (
    RetryPolicy,
    WorkflowRuntime,
    when_all,
    when_any,
)

from launch import (
    DEFAULT_HANGAR_APP_ID,
    build_district_manifest,
    compute_sleigh_loads,
    summarize_launch,
)

FUEL_RETRY_POLICY = RetryPolicy(
    max_number_of_attempts=3,
    first_retry_interval=timedelta(seconds=1),
    backoff_coefficient=2.0,
    max_retry_interval=timedelta(seconds=4),
)

GO_NO_GO_EVENT = "go-no-go"
DEFAULT_HOLD_TIMEOUT_SECONDS = 120


def hangar_app_id():
    return os.getenv("HANGAR_APP_ID", DEFAULT_HANGAR_APP_ID)


# ---------- Station-local pure activities ----------


def calculate_loads(_ctx, district_spec):
    """Calculate sleigh loads for one district (ceil(households / 50))."""
    return {
        "district": district_spec["district"],
        "households": int(district_spec["households"]),
        "sleighLoads": compute_sleigh_loads(district_spec["households"]),
    }


def build_manifest(_ctx, loaded_district):
    """Create the district manifest (MAN-<district>) from calculated loads."""
    return build_district_manifest(
        loaded_district["district"],
        loaded_district["households"],
        loaded_district["sleighLoads"],
    )


# ---------- Child workflow (Task chaining per district) ----------


def plan_district(ctx, district_spec):
    """Child workflow: chain `calculate_loads` -> `build_manifest` for one district."""
    loaded = yield ctx.call_activity(calculate_loads, input=district_spec)
    manifest = yield ctx.call_activity(build_manifest, input=loaded)
    return manifest


# ---------- Parent capstone workflow ----------


def christmas_eve_launch(ctx, payload):
    """Capstone launch workflow combining fan-out/fan-in, child workflows, task chaining,
    cross-app `fuel-sleigh` with RetryPolicy, and `go-no-go` event vs durable timer."""
    target_hangar = hangar_app_id()
    hold_timeout_s = int(payload.get("holdTimeoutSeconds", DEFAULT_HOLD_TIMEOUT_SECONDS))

    # 1 & 2. Fan-out child workflows across all districts, preserving input order on fan-in.
    district_tasks = [
        ctx.call_child_workflow(plan_district, input=district_spec)
        for district_spec in payload["districts"]
    ]
    district_plans = (yield when_all(district_tasks)) if district_tasks else []
    total_loads = sum(int(d["sleighLoads"]) for d in district_plans)

    # 3 & 4. Cross-app activity call to `hangar` with SDK RetryPolicy.
    fuel_result = yield ctx.call_activity(
        "fuel-sleigh",
        input={"launchId": payload["launchId"], "totalSleighLoads": total_loads},
        retry_policy=FUEL_RETRY_POLICY,
        app_id=target_hangar,
    )

    # 5. Hold for flight director `go-no-go` external event raced against durable timer.
    decision_event = ctx.wait_for_external_event(GO_NO_GO_EVENT)
    hold_timer = ctx.create_timer(timedelta(seconds=hold_timeout_s))
    winner = yield when_any([decision_event, hold_timer])
    if winner == decision_event:
        event_data = decision_event.get_result()
        decision = (
            str(event_data.get("decision", "no-go"))
            if isinstance(event_data, dict)
            else "no-go"
        )
    else:
        decision = "hold-expired"

    return summarize_launch(
        payload["launchId"],
        district_plans,
        fuel_result,
        decision,
    )


def build_runtime():
    rt = WorkflowRuntime()
    rt.register_workflow(christmas_eve_launch)
    rt.register_workflow(plan_district)
    rt.register_activity(calculate_loads)
    rt.register_activity(build_manifest)
    return rt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stop-file",
        type=Path,
        default=None,
        help="Optional sentinel file path; worker exits cleanly once it exists",
    )
    args = parser.parse_args()

    stopping = False

    def handle_stop(_signum, _frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, handle_stop)
    signal.signal(signal.SIGTERM, handle_stop)

    rt = build_runtime()
    rt.start()
    print(
        f"station ready (workflows=christmas_eve_launch,plan_district; hangar={hangar_app_id()})",
        flush=True,
    )
    try:
        while not stopping:
            if args.stop_file is not None and args.stop_file.exists():
                break
            time.sleep(0.25)
    finally:
        rt.shutdown()


if __name__ == "__main__":
    main()
