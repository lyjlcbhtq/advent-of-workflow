"""External demonstration client. The workflow and its durable waits are in workflow.py."""
import argparse
import json
import time
from pathlib import Path
from dapr.ext.workflow import DaprWorkflowClient
from workflow import runtime, nice_list_terminal, WAITING


def send_operator_verdict(client, instance):
    # This test client waits for the operator prompt before typing the verdict.
    # The workflow itself uses a persisted event subscription and a durable timer.
    deadline = time.monotonic() + 65
    while time.monotonic() < deadline:
        state = client.get_workflow_state(instance)
        if state is not None and str(state.serialized_custom_status).strip('"') == WAITING:
            client.raise_workflow_event(instance, "verdict", data={"verdict": "naughty"})
            return
        if state is not None and getattr(state.runtime_status, "name", "") in {"FAILED", "COMPLETED", "TERMINATED"}:
            raise RuntimeError(f"Instance ended before the operator could respond: {state.runtime_status}")
        time.sleep(0.2)
    raise TimeoutError("The operator did not see the prompt")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--instance", required=True, help="A fresh Dapr instance ID")
    parser.add_argument("--mode", required=True, choices=["operator", "timeout"])
    args = parser.parse_args()
    child = json.loads(Path(__file__).with_name("input.json").read_text(encoding="utf-8-sig"))
    runtime.start()
    try:
        client = DaprWorkflowClient()
        instance = client.schedule_new_workflow(nice_list_terminal, input=child, instance_id=args.instance)
        if args.mode == "operator":
            send_operator_verdict(client, instance)
        state = client.wait_for_workflow_completion(instance, timeout_in_seconds=100)
        if not state or state.serialized_output is None:
            raise RuntimeError(f"Workflow returned no decision: {state}")
        result = json.loads(state.serialized_output)
        if not isinstance(result, dict) or result.get("decidedBy") != args.mode:
            raise RuntimeError(f"The workflow did not take the requested path: {result}")
        print(json.dumps(result, indent=2))
    finally:
        runtime.shutdown()


if __name__ == "__main__":
    main()
