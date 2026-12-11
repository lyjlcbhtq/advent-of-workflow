"""Run one tube bank, with Dapr managing activity scheduling and retries."""
import argparse
from datetime import timedelta
import json
import os
from pathlib import Path
from dapr.clients import DaprClient
from dapr.ext.workflow import DaprWorkflowClient, RetryPolicy, TaskFailedError, WorkflowRuntime, when_all
from dapr.ext.workflow._durabletask.task import NonRetryableError
from bank import measure, report

runtime = WorkflowRuntime()


@runtime.activity
def test_tube(_ctx, work):
    with DaprClient() as store:
        return measure(store, work["instance"], work["tube"], os.getenv("TUBE_STATE_STORE", "statestore"))


@runtime.activity
def order_replacement(_ctx, request):
    if request["supplier"] == "closed":
        raise NonRetryableError("supplier closed")
    return {"status": "ordered", "tubes": request["worn"]}


@runtime.workflow
def test_bank(ctx, request):
    policy = RetryPolicy(max_number_of_attempts=3, first_retry_interval=timedelta(seconds=1),
                         backoff_coefficient=2, max_retry_interval=timedelta(seconds=2))
    tasks = [ctx.call_activity(test_tube, input={"instance": ctx.instance_id, "tube": tube}, retry_policy=policy)
             for tube in request["tubes"]]
    results = yield when_all(tasks)
    result = report(request["bankId"], results)
    try:
        result["replacement"] = yield ctx.call_activity(order_replacement, input={"supplier": request["supplier"], "worn": result["worn"]})
    except TaskFailedError as exc:
        if exc.details.message != "supplier closed":
            raise
        result["replacement"] = {"status": "failed", "reason": exc.details.message}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instance", required=True, help="Fresh unique identifier for this run")
    parser.add_argument("--input", type=Path, default=Path(__file__).with_name("input.json"))
    args = parser.parse_args()
    runtime.start()
    try:
        client = DaprWorkflowClient()
        iid = client.schedule_new_workflow(test_bank, instance_id=args.instance, input=json.loads(args.input.read_text(encoding="utf-8-sig")))
        state = client.wait_for_workflow_completion(iid, timeout_in_seconds=130)
        if not state or not state.serialized_output:
            raise RuntimeError("Workflow returned no bank report: " + str(state))
        print(json.dumps(json.loads(state.serialized_output), indent=2))
    finally:
        runtime.shutdown()


if __name__ == "__main__":
    main()
