"""Run one station plan and print the result returned by Dapr."""
import argparse
import json
from pathlib import Path

from dapr.ext.workflow import DaprWorkflowClient, WorkflowRuntime

from relay import allocate, assemble_plan, read_roster, seal

runtime = WorkflowRuntime()


@runtime.activity
def load_roster(_context, source):
    return read_roster(source)


@runtime.activity
def allocate_capacity(_context, roster):
    return allocate(roster)


@runtime.activity
def seal_manifest(_context, allocation):
    return seal(allocation)


@runtime.workflow
def district_plan(ctx, district):
    roster = yield ctx.call_activity(load_roster, input=district)
    allocation = yield ctx.call_activity(allocate_capacity, input=roster)
    return (yield ctx.call_activity(seal_manifest, input=allocation))


@runtime.workflow
def station_plan(ctx, request):
    manifests = []
    for district in request["districts"]:
        manifest = yield ctx.call_child_workflow(district_plan, input=district)
        manifests.append(manifest)
    return assemble_plan(request["planId"], manifests)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", required=True)
    parser.add_argument("--input", type=Path, default=Path(__file__).with_name("input.json"))
    args = parser.parse_args()
    source = json.loads(args.input.read_text(encoding="utf-8-sig"))
    runtime.start()
    try:
        client = DaprWorkflowClient()
        instance = client.schedule_new_workflow(station_plan, input=source, instance_id=args.instance)
        state = client.wait_for_workflow_completion(instance, timeout_in_seconds=180)
        if not state or not state.serialized_output:
            raise RuntimeError(f"Station plan did not produce a result: {state}")
        result = json.loads(state.serialized_output)
        if not isinstance(result, dict) or "totalSleighLoads" not in result:
            raise RuntimeError(f"Unexpected station plan output: {result}")
        print(json.dumps(result, indent=2))
    finally:
        runtime.shutdown()


if __name__ == "__main__":
    main()
