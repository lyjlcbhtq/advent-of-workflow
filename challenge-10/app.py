"""Power Rationing on Deck Four (Challenge 10).

Batch-assembly Dapr Workflow combining:
- Parent workflow (`assemble_batch`) fanning out one child workflow (`assemble_crate`) per crate.
- Child workflow (`assemble_crate`) fanning out one `assemble` activity per toy and waiting
  for all toys together via `when_all` (no semaphore or manual batching in code).
- SDK `RetryPolicy` declared on `assemble`, with per-(child-instance, toy) attempt counts
  persisted in a Dapr state store so each crate's ROBOT fails once and passes on retry.
- Runtime concurrency limit of 3 concurrent `assemble` activities enforced via Dapr
  Configuration (`config/config.yaml`: `spec.workflow.activityConcurrencyLimits`).
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path

from dapr.clients import DaprClient
from dapr.ext.workflow import (
    DaprWorkflowClient,
    RetryPolicy,
    WorkflowRuntime,
    WorkflowStatus,
    when_all,
)

from factory import assemble_toy, summarize_batch, summarize_crate

ASSEMBLE_RETRY_POLICY = RetryPolicy(
    max_number_of_attempts=3,
    first_retry_interval=timedelta(seconds=1),
    backoff_coefficient=2.0,
    max_retry_interval=timedelta(seconds=4),
)


def state_store_name():
    return os.getenv("ASSEMBLY_STATE_STORE", "statestore")


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


# ---------- Activity ----------


def assemble(_ctx, work):
    """Assemble one toy; persists attempt count per (child instance, toy) in Dapr state store."""
    with DaprClient() as store:
        return assemble_toy(
            store,
            crate_instance_id=work["crateInstanceId"],
            toy=work["toy"],
            store_name=state_store_name(),
        )


# ---------- Workflows ----------


def assemble_crate(ctx, crate):
    """Child workflow: fan out all `assemble` activities for one crate and wait together."""
    pending = [
        ctx.call_activity(
            assemble,
            input={"toy": toy, "crateInstanceId": ctx.instance_id},
            retry_policy=ASSEMBLE_RETRY_POLICY,
        )
        for toy in crate["toys"]
    ]
    assembled = (yield when_all(pending)) if pending else []
    return summarize_crate(crate["crateId"], assembled)


def assemble_batch(ctx, batch):
    """Parent workflow: run each crate as a child workflow and sum results in input order."""
    pending = [
        ctx.call_child_workflow(assemble_crate, input=crate)
        for crate in batch["crates"]
    ]
    crates = (yield when_all(pending)) if pending else []
    return summarize_batch(batch["batchId"], crates)


# ---------- Runtime & runner ----------


def build_runtime():
    rt = WorkflowRuntime()
    rt.register_workflow(assemble_batch)
    rt.register_workflow(assemble_crate)
    rt.register_activity(assemble)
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


def run_batch(instance_id, payload, out_dir):
    rt = build_runtime()
    rt.start()
    client = DaprWorkflowClient()
    try:
        started_at = utc_now()
        iid = client.schedule_new_workflow(
            assemble_batch, instance_id=instance_id, input=payload
        )
        final = client.wait_for_workflow_completion(iid, timeout_in_seconds=180)
        if not final or final.runtime_status != WorkflowStatus.COMPLETED or not final.serialized_output:
            raise RuntimeError(f"Batch workflow did not complete cleanly: {final}")
        completed_at = utc_now()
        output = json.loads(final.serialized_output)
        history = export_history(client, iid)
        summary = {
            "instanceId": iid,
            "workflow": assemble_batch.__name__,
            "stateStore": state_store_name(),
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
    parser.add_argument("--instance", required=True, help="Fresh unique parent workflow instance ID")
    parser.add_argument("--input", type=Path, default=Path(__file__).with_name("input.json"))
    parser.add_argument("--out", type=Path, default=None, help="Optional directory for output and history JSON")
    args = parser.parse_args()

    payload = json.loads(args.input.read_text(encoding="utf-8-sig"))
    run_batch(args.instance, payload, args.out)


if __name__ == "__main__":
    main()
