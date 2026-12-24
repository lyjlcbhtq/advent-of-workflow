"""App B (`hangar`): hosts ONLY the `fuel-sleigh` activity (Challenge 12).

This process registers no workflows. App A (`station`) schedules `fuel-sleigh`
here via a Dapr Workflow cross-app activity call.
"""
import argparse
import os
from pathlib import Path
import signal
import time

from dapr.ext.workflow import WorkflowRuntime

from launch import DEFAULT_HANGAR_APP_ID, compute_fuel


def hangar_app_id():
    return os.getenv("APP_ID", DEFAULT_HANGAR_APP_ID)


def fuel_sleigh(_ctx, work):
    """Pure function: calculate fuel (90 kg per sleigh load) inside the `hangar` app."""
    return compute_fuel(work["totalSleighLoads"], app_id=hangar_app_id())


def build_runtime():
    rt = WorkflowRuntime()
    rt.register_activity(fuel_sleigh, name="fuel-sleigh")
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
    print(f"hangar ready (app_id={hangar_app_id()}, activity=fuel-sleigh)", flush=True)
    try:
        while not stopping:
            if args.stop_file is not None and args.stop_file.exists():
                break
            time.sleep(0.25)
    finally:
        rt.shutdown()


if __name__ == "__main__":
    main()
