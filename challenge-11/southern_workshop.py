"""App B (`southern-workshop`): hosts ONLY the `paint` and `quality_check` activities (Challenge 11).

This process registers no workflows. App A (`station`) schedules `paint` and
`quality_check` here via Dapr Workflow cross-app activity calls.
"""
import argparse
import os
from pathlib import Path
import signal
import time

from dapr.clients import DaprClient
from dapr.ext.workflow import WorkflowRuntime

from workshop import DEFAULT_WORKSHOP_APP_ID, check_quality, paint_toy


def state_store_name():
    return os.getenv("WORKSHOP_STATE_STORE", "statestore")


def workshop_app_id():
    return os.getenv("APP_ID", DEFAULT_WORKSHOP_APP_ID)


def paint(_ctx, work):
    """Paint one toy and persist its attempt count per (workflow instance, toy) in Dapr state."""
    with DaprClient() as store:
        return paint_toy(
            store,
            workflow_instance_id=work["workflowInstanceId"],
            toy=work["toy"],
            colour=work["colour"],
            store_name=state_store_name(),
            app_id=workshop_app_id(),
        )


def quality_check(_ctx, work):
    """Verify every painted toy has the requested colour."""
    return check_quality(
        work["toys"],
        work["colour"],
        app_id=workshop_app_id(),
    )


def build_runtime():
    rt = WorkflowRuntime()
    rt.register_activity(paint)
    rt.register_activity(quality_check)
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
        f"southern-workshop ready (app_id={workshop_app_id()}, store={state_store_name()})",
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
