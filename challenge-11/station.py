"""App A (`station`): hosts ONLY the `process_shipment` workflow (Challenge 11).

All `paint` and `quality_check` activities live exclusively in App B
(`southern-workshop`) and are scheduled via Dapr Workflow cross-app activity calls
(`ctx.call_activity(..., app_id="southern-workshop")`).
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import time

from dapr.ext.workflow import (
    DaprWorkflowClient,
    RetryPolicy,
    WorkflowRuntime,
    WorkflowStatus,
    when_all,
    when_any,
)

from workshop import DEFAULT_WORKSHOP_APP_ID, summarize_shipment

PAINT_RETRY_POLICY = RetryPolicy(
    max_number_of_attempts=3,
    first_retry_interval=timedelta(seconds=1),
    backoff_coefficient=2.0,
    max_retry_interval=timedelta(seconds=4),
)

DEFAULT_CONFIRM_TIMEOUT_SECONDS = 30
CONFIRM_EVENT_NAME = "shipment-confirmed"


def workshop_app_id():
    return os.getenv("WORKSHOP_APP_ID", DEFAULT_WORKSHOP_APP_ID)


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


# ---------- Workflow (App A only; zero activities registered here) ----------


def process_shipment(ctx, shipment):
    """Fan out remote `paint` calls to `southern-workshop`, wait for confirmation vs timer,
    then run remote `quality_check` in `southern-workshop`."""
    target_app = workshop_app_id()
    colour = shipment["colour"]
    timeout_s = int(shipment.get("confirmTimeoutSeconds", DEFAULT_CONFIRM_TIMEOUT_SECONDS))

    paint_tasks = [
        ctx.call_activity(
            "paint",
            input={
                "toy": toy,
                "colour": colour,
                "workflowInstanceId": ctx.instance_id,
            },
            retry_policy=PAINT_RETRY_POLICY,
            app_id=target_app,
        )
        for toy in shipment["toys"]
    ]
    painted = (yield when_all(paint_tasks)) if paint_tasks else []

    confirm_event = ctx.wait_for_external_event(CONFIRM_EVENT_NAME)
    timer = ctx.create_timer(timedelta(seconds=timeout_s))
    winner = yield when_any([confirm_event, timer])
    if winner == confirm_event:
        event_data = confirm_event.get_result()
        carrier = (
            event_data.get("carrier", "unconfirmed")
            if isinstance(event_data, dict)
            else "unconfirmed"
        )
    else:
        carrier = "unconfirmed"

    quality = yield ctx.call_activity(
        "quality_check",
        input={"toys": painted, "colour": colour},
        app_id=target_app,
    )

    return summarize_shipment(
        shipment["shipmentId"],
        colour,
        painted,
        carrier,
        quality,
    )


# ---------- Runtime & runner ----------


def build_runtime():
    rt = WorkflowRuntime()
    rt.register_workflow(process_shipment)
    return rt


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


def wait_for_paint_completion(client, instance_id, expected_toys, max_wait_s=20.0):
    """Wait until all fanned-out `paint` tasks have completed before raising the confirmation event."""
    deadline = time.time() + max_wait_s
    while time.time() < deadline:
        try:
            hist = client.get_workflow_history(instance_id)
            completed = sum(1 for h in hist if h.event_type.name == "TASK_COMPLETED")
            timers = sum(1 for h in hist if h.event_type.name == "TIMER_CREATED")
            if completed >= expected_toys and timers >= 1:
                return
        except Exception:
            pass
        time.sleep(0.3)


def run_shipment(instance_id, payload, carrier, out_dir, confirm_wait_s):
    rt = build_runtime()
    rt.start()
    client = DaprWorkflowClient()
    try:
        started_at = utc_now()
        iid = client.schedule_new_workflow(
            process_shipment, instance_id=instance_id, input=payload
        )
        if carrier is not None:
            wait_for_paint_completion(client, iid, len(payload["toys"]), max_wait_s=confirm_wait_s)
            client.raise_workflow_event(
                instance_id=iid,
                event_name=CONFIRM_EVENT_NAME,
                data={"carrier": carrier},
            )
        final = client.wait_for_workflow_completion(iid, timeout_in_seconds=120)
        if not final or final.runtime_status != WorkflowStatus.COMPLETED or not final.serialized_output:
            raise RuntimeError(f"Shipment workflow did not complete cleanly: {final}")
        completed_at = utc_now()
        output = json.loads(final.serialized_output)
        history = export_history(client, iid)
        summary = {
            "instanceId": iid,
            "workflow": process_shipment.__name__,
            "workshopAppId": workshop_app_id(),
            "carrierEvent": carrier,
            "startedAtUtc": started_at,
            "completedAtUtc": completed_at,
            "output": output,
        }
        write_json(out_dir, "output.json", output)
        write_json(out_dir, "history.json", history)
        write_json(out_dir, "summary.json", summary)
        print(json.dumps(output, indent=2), flush=True)
    finally:
        client.close()
        rt.shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", required=True, help="Fresh unique workflow instance ID")
    parser.add_argument("--input", type=Path, default=Path(__file__).with_name("input.json"))
    parser.add_argument("--carrier", default="polar-express", help="Carrier payload for shipment-confirmed event (empty to let timer win)")
    parser.add_argument("--confirm-wait", type=float, default=20.0, help="Max seconds to wait for paint tasks before raising shipment-confirmed")
    parser.add_argument("--out", type=Path, default=None, help="Optional directory for output and history JSON")
    args = parser.parse_args()

    payload = json.loads(args.input.read_text(encoding="utf-8-sig"))
    carrier = args.carrier if args.carrier else None
    run_shipment(args.instance, payload, carrier, args.out, args.confirm_wait)


if __name__ == "__main__":
    main()
