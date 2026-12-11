"""Run the durable three-stage Dapr workflow and print its actual return value."""
import argparse
import json
from pathlib import Path
from dapr.ext.workflow import WorkflowRuntime, DaprWorkflowClient
from letter import extract, score, assign

runtime = WorkflowRuntime()

@runtime.activity
def extract_wishes(_ctx, letter):
    return extract(letter)

@runtime.activity
def check_nice_list(_ctx, wishes):
    return score(wishes)

@runtime.activity
def assign_gift(_ctx, scored):
    return assign(scored)

@runtime.workflow
def letter_tube(ctx, letter):
    wishes = yield ctx.call_activity(extract_wishes, input=letter)
    checked = yield ctx.call_activity(check_nice_list, input=wishes)
    return (yield ctx.call_activity(assign_gift, input=checked))

def main():
    options = argparse.ArgumentParser()
    options.add_argument("--instance", required=True, help="Use a new ID for each fresh run")
    args = options.parse_args()
    source = json.loads(Path(__file__).with_name("input.json").read_text(encoding="utf-8-sig"))
    runtime.start()
    try:
        client = DaprWorkflowClient()
        instance = client.schedule_new_workflow(workflow=letter_tube, input=source, instance_id=args.instance)
        result = client.wait_for_workflow_completion(instance, timeout_in_seconds=100)
        if not result or result.serialized_output is None:
            raise RuntimeError(f"Workflow returned no output: {result}")
        payload = json.loads(result.serialized_output)
        if not isinstance(payload, dict) or "giftCode" not in payload:
            raise RuntimeError(f"Workflow did not return a gift assignment: {result}")
        print(json.dumps(payload, indent=2))
    finally:
        runtime.shutdown()

if __name__ == "__main__":
    main()
