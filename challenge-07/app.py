"""Reserve one sleigh run, compensating only successful steps on a terminal failure."""
import argparse
from datetime import timedelta
import json
from pathlib import Path

from dapr.ext.workflow import (
    DaprWorkflowClient, RetryPolicy, TaskFailedError, WorkflowRuntime, WorkflowStatus,
)


def reserve_stock(_ctx, booking):
    return {"bookingId": booking["bookingId"], "toy": booking["toy"], "quantity": booking["quantity"]}


def reserve_wrapping_line(_ctx, booking):
    return {"bookingId": booking["bookingId"], "wrappingLine": booking["wrappingLine"]}


def reserve_sleigh_bay(_ctx, booking):
    return {"bookingId": booking["bookingId"], "sleighBay": booking["sleighBay"]}


def assign_pilot(_ctx, booking):
    if not booking["pilotAvailable"]:
        raise RuntimeError("Pilot unavailable: " + booking["pilot"])
    return {"bookingId": booking["bookingId"], "pilot": booking["pilot"]}


# Each release consumes only the receipt returned by its matching reservation.
def release_stock(_ctx, receipt):
    return {"bookingId": receipt["bookingId"], "released": receipt["toy"], "quantity": receipt["quantity"]}


def release_wrapping_line(_ctx, receipt):
    return {"bookingId": receipt["bookingId"], "released": receipt["wrappingLine"]}


def release_sleigh_bay(_ctx, receipt):
    return {"bookingId": receipt["bookingId"], "released": receipt["sleighBay"]}


STEPS = (
    ("reserve-stock", "release-stock"),
    ("reserve-wrapping-line", "release-wrapping-line"),
    ("reserve-sleigh-bay", "release-sleigh-bay"),
    ("assign-pilot", None),  # last operation, never followed by another booking
)
ACTIVITIES = {
    "reserve-stock": reserve_stock,
    "reserve-wrapping-line": reserve_wrapping_line,
    "reserve-sleigh-bay": reserve_sleigh_bay,
    "assign-pilot": assign_pilot,
    "release-stock": release_stock,
    "release-wrapping-line": release_wrapping_line,
    "release-sleigh-bay": release_sleigh_bay,
}


def book_sleigh(ctx, booking):
    policy = RetryPolicy(
        max_number_of_attempts=3,
        first_retry_interval=timedelta(seconds=1),
        backoff_coefficient=2,
        max_retry_interval=timedelta(seconds=2),
    )
    completed, undo, released = [], [], []
    failed = None
    for reserve, release in STEPS:
        try:
            # A retry lives inside this single logical task. The next reservation
            # cannot start until the current one returns a receipt.
            receipt = yield ctx.call_activity(reserve, input=booking, retry_policy=policy)
        except TaskFailedError:
            failed = reserve
            break
        completed.append(reserve)
        if release is not None:
            undo.append((release, receipt))

    if failed is not None:
        # Leave a failed release visible. Never report a partial rollback as complete.
        for release, receipt in reversed(undo):
            yield ctx.call_activity(release, input=receipt)
            released.append(release)

    return {
        "bookingId": booking["bookingId"],
        "status": "compensated" if failed is not None else "booked",
        "failedStep": failed,
        "completedSteps": completed,
        "compensations": released,
        "compensationsRun": len(released),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", required=True, help="Use a fresh instance ID for each run")
    parser.add_argument("--input", type=Path, default=Path(__file__).with_name("input.json"))
    args = parser.parse_args()
    booking = json.loads(args.input.read_text(encoding="utf-8-sig"))
    runtime = WorkflowRuntime()
    runtime.register_workflow(book_sleigh)
    for name, fn in ACTIVITIES.items():
        runtime.register_activity(fn, name=name)
    runtime.start()
    try:
        client = DaprWorkflowClient()
        iid = client.schedule_new_workflow(book_sleigh, instance_id=args.instance, input=booking)
        state = client.wait_for_workflow_completion(iid, timeout_in_seconds=120)
        if not state or state.runtime_status != WorkflowStatus.COMPLETED or not state.serialized_output:
            raise RuntimeError("Booking did not complete: " + str(state))
        print(json.dumps(json.loads(state.serialized_output), indent=2))
    finally:
        runtime.shutdown()


if __name__ == "__main__":
    main()
