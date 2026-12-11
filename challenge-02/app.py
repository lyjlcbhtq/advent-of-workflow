"""Fan out one durable manufacturing activity per toy, then join once."""
import argparse
import json
from pathlib import Path
from dapr.ext.workflow import DaprWorkflowClient, WorkflowRuntime, when_all
from assembly import build_toy, manifest

runtime = WorkflowRuntime()


@runtime.activity
def manufacture(_ctx, code):
    return build_toy(code)


@runtime.workflow
def assembly_bay(ctx, crate):
    pending = [ctx.call_activity(manufacture, input=code) for code in crate["toys"]]
    receipts = (yield when_all(pending)) if pending else []
    return manifest(crate["crateId"], receipts)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--instance", required=True, help="Use a fresh instance ID")
    options = parser.parse_args()
    payload = json.loads(Path(__file__).with_name("input.json").read_text(encoding="utf-8-sig"))
    runtime.start()
    try:
        client = DaprWorkflowClient()
        instance = client.schedule_new_workflow(workflow=assembly_bay, input=payload, instance_id=options.instance)
        result = client.wait_for_workflow_completion(instance, timeout_in_seconds=100)
        if result is None or result.serialized_output is None:
            raise RuntimeError(f"Workflow returned no manifest: {result}")
        output = json.loads(result.serialized_output)
        if not isinstance(output, dict) or "totalWeightGrams" not in output:
            raise RuntimeError(f"Workflow did not return a manifest: {result}")
        print(json.dumps(output, indent=2))
    finally:
        runtime.shutdown()


if __name__ == "__main__":
    main()
