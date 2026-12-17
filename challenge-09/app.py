"""Firmware Upgrade, Engines Running.

Side-by-side Dapr Workflow versioning:
- plan_route_v1 remains registered and unchanged so in-flight instances finish on v1 steps.
- plan_route_v2 is registered under its own name, plans each region via a child workflow,
  and calls check_airspace with an SDK RetryPolicy backed by a Dapr state store.
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import time

from dapr.clients import DaprClient
from dapr.ext.workflow import DaprWorkflowClient, RetryPolicy, WorkflowRuntime, WorkflowStatus

from planner import airspace_key, plan_region_legs, probe_airspace, summarize_v1, summarize_v2

DISPATCH_EVENT = "dispatch"
AWAITING_DISPATCH = "awaiting-dispatch"
AIRSPACE_RETRY_POLICY = RetryPolicy(
    max_number_of_attempts=3,
    first_retry_interval=timedelta(seconds=1),
    backoff_coefficient=2.0,
    max_retry_interval=timedelta(seconds=4),
)


def state_store_name():
    return os.getenv("AIRSPACE_STATE_STORE", "statestore")


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


# ---------- Activities ----------


def plan_region(_ctx, region):
    return plan_region_legs(region)


def check_airspace(_ctx, work):
    with DaprClient() as store:
        return probe_airspace(store, work["instanceId"], state_store_name())


# ---------- Workflows (v1 untouched, v2 alongside under its own name) ----------


def plan_route_v1(ctx, request):
    """Version 1: wait for dispatch, then plan each region in order as activities."""
    ctx.set_custom_status(AWAITING_DISPATCH)
    yield ctx.wait_for_external_event(DISPATCH_EVENT)
    planned = []
    for region in request["regions"]:
        ctx.set_custom_status("planning-" + region)
        leg = yield ctx.call_activity(plan_region, input=region)
        planned.append(leg)
    ctx.set_custom_status("completed-v1")
    return summarize_v1(request["routeId"], planned)


def plan_region_child(ctx, region):
    """Child workflow used by v2 to plan a single region."""
    return (yield ctx.call_activity(plan_region, input=region))


def plan_route_v2(ctx, request):
    """Version 2: wait for dispatch, plan each region in a child workflow, then check airspace."""
    ctx.set_custom_status(AWAITING_DISPATCH)
    yield ctx.wait_for_external_event(DISPATCH_EVENT)
    planned = []
    for region in request["regions"]:
        ctx.set_custom_status("child-planning-" + region)
        leg = yield ctx.call_child_workflow(plan_region_child, input=region)
        planned.append(leg)
    ctx.set_custom_status("checking-airspace")
    airspace = yield ctx.call_activity(
        check_airspace,
        input={"instanceId": ctx.instance_id, "routeId": request["routeId"]},
        retry_policy=AIRSPACE_RETRY_POLICY,
    )
    ctx.set_custom_status("completed-v2")
    return summarize_v2(request["routeId"], planned, airspace)


# ---------- Runtime builders ----------


def build_v1_runtime():
    """Pre-upgrade runtime: only v1 workflow and its activity are registered."""
    rt = WorkflowRuntime()
    rt.register_workflow(plan_route_v1)
    rt.register_activity(plan_region)
    return rt


def build_v2_runtime():
    """Upgraded runtime: v1 stays registered untouched alongside v2 and its child/activities."""
    rt = WorkflowRuntime()
    rt.register_workflow(plan_route_v1)
    rt.register_workflow(plan_route_v2)
    rt.register_workflow(plan_region_child)
    rt.register_activity(plan_region)
    rt.register_activity(check_airspace)
    return rt


# ---------- Phase runner ----------


def custom_status_text(state):
    raw = getattr(state, "serialized_custom_status", None)
    if raw and raw.startswith('"'):
        return json.loads(raw)
    return raw


def wait_until_waiting(client, instance_id, timeout=90):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = client.get_workflow_state(instance_id)
        if state is not None:
            if state.runtime_status in {WorkflowStatus.COMPLETED, WorkflowStatus.FAILED, WorkflowStatus.TERMINATED}:
                raise RuntimeError(f"Instance {instance_id} ended early: {state.runtime_status}")
            if state.runtime_status == WorkflowStatus.RUNNING and custom_status_text(state) == AWAITING_DISPATCH:
                return state
        time.sleep(0.3)
    raise TimeoutError(f"Instance {instance_id} did not reach {AWAITING_DISPATCH}")


def export_history(client, instance_id):
    return [
        {
            "eventId": h.event_id,
            "kind": h.event_type.name,
            "name": h.name,
            "sourceId": h.task_scheduled_id,
            "at": h.timestamp.isoformat(),
        }
        for h in client.get_workflow_history(instance_id)
    ]


def write_json(out_dir, filename, obj):
    if out_dir is None:
        return
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / filename).write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")


def run_start_v1(v1_instance, payload, out_dir):
    rt = build_v1_runtime()
    rt.start()
    client = DaprWorkflowClient()
    try:
        started_at = utc_now()
        # Start by the exact version workflow name so history records plan_route_v1.
        iid = client.schedule_new_workflow(plan_route_v1, instance_id=v1_instance, input=payload)
        state = wait_until_waiting(client, iid)
        waiting_at = utc_now()
        receipt = {
            "phase": "start-v1",
            "workflow": plan_route_v1.__name__,
            "instanceId": iid,
            "status": state.runtime_status.name.lower(),
            "customStatus": custom_status_text(state),
            "startedAtUtc": started_at,
            "waitingAtUtc": waiting_at,
        }
        write_json(out_dir, "v1-in-flight.json", receipt)
        print(json.dumps(receipt, indent=2), flush=True)
    finally:
        client.close()
        rt.shutdown()


def run_ship_v2(v1_instance, v2_instance, payload, out_dir):
    rt = build_v2_runtime()
    rt.start()
    client = DaprWorkflowClient()
    try:
        upgraded_at = utc_now()
        # Confirm the pre-upgrade v1 instance is still in flight waiting for dispatch.
        v1_before = wait_until_waiting(client, v1_instance, timeout=45)

        v2_started_at = utc_now()
        # Start new instances by the exact v2 workflow name.
        v2_iid = client.schedule_new_workflow(plan_route_v2, instance_id=v2_instance, input=payload)
        wait_until_waiting(client, v2_iid, timeout=90)
        v2_waiting_at = utc_now()

        # Send empty-payload dispatch event to both the in-flight v1 instance and the new v2 instance.
        v1_dispatch_at = utc_now()
        client.raise_workflow_event(v1_instance, DISPATCH_EVENT)
        v2_dispatch_at = utc_now()
        client.raise_workflow_event(v2_iid, DISPATCH_EVENT)

        v1_final = client.wait_for_workflow_completion(v1_instance, timeout_in_seconds=120)
        v2_final = client.wait_for_workflow_completion(v2_iid, timeout_in_seconds=120)
        if not v1_final or v1_final.runtime_status != WorkflowStatus.COMPLETED or not v1_final.serialized_output:
            raise RuntimeError(f"v1 did not complete cleanly: {v1_final}")
        if not v2_final or v2_final.runtime_status != WorkflowStatus.COMPLETED or not v2_final.serialized_output:
            raise RuntimeError(f"v2 did not complete cleanly: {v2_final}")

        v1_out = json.loads(v1_final.serialized_output)
        v2_out = json.loads(v2_final.serialized_output)
        v1_hist = export_history(client, v1_instance)
        v2_hist = export_history(client, v2_iid)

        with DaprClient() as store:
            raw_attempts = store.get_state(store_name=state_store_name(), key=airspace_key(v2_iid)).data
        persisted_attempts = int(json.loads(raw_attempts)) if raw_attempts else 0

        summary = {
            "phase": "ship-v2",
            "stateStore": state_store_name(),
            "upgradedAtUtc": upgraded_at,
            "v1": {
                "instanceId": v1_instance,
                "workflowName": v1_before.name,
                "dispatchedAtUtc": v1_dispatch_at,
                "output": v1_out,
            },
            "v2": {
                "instanceId": v2_iid,
                "workflowName": plan_route_v2.__name__,
                "startedAtUtc": v2_started_at,
                "waitingAtUtc": v2_waiting_at,
                "dispatchedAtUtc": v2_dispatch_at,
                "airspacePersistedAttempts": persisted_attempts,
                "output": v2_out,
            },
        }
        write_json(out_dir, "v1-output.json", v1_out)
        write_json(out_dir, "v2-output.json", v2_out)
        write_json(out_dir, "v1-history.json", v1_hist)
        write_json(out_dir, "v2-history.json", v2_hist)
        write_json(out_dir, "upgrade-summary.json", summary)
        print(json.dumps(summary, indent=2), flush=True)
    finally:
        client.close()
        rt.shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True, choices=["start-v1", "ship-v2"])
    parser.add_argument("--v1-instance", required=True, help="Fresh unique instance ID for the v1 workflow")
    parser.add_argument("--v2-instance", help="Fresh unique instance ID for the v2 workflow (required for ship-v2)")
    parser.add_argument("--input", type=Path, default=Path(__file__).with_name("input.json"))
    parser.add_argument("--out", type=Path, default=None, help="Optional directory to write outputs and histories")
    args = parser.parse_args()

    payload = json.loads(args.input.read_text(encoding="utf-8-sig"))
    if args.phase == "start-v1":
        run_start_v1(args.v1_instance, payload, args.out)
    else:
        if not args.v2_instance:
            parser.error("--v2-instance is required for --phase ship-v2")
        run_ship_v2(args.v1_instance, args.v2_instance, payload, args.out)


if __name__ == "__main__":
    main()
