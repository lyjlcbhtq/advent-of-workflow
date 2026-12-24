"""Flight Director management console for Challenge 12: Christmas Eve Launch.

Drives `christmas_eve_launch` exclusively through the Dapr Workflow Management API
(`DaprWorkflowClient`):
- start       (`schedule_new_workflow`)
- status      (`get_workflow_state`)
- pause       (`pause_workflow`)
- resume      (`resume_workflow`)
- raise-event (`raise_workflow_event` -> `go-no-go`)
- wait        (`wait_for_workflow_completion`)
- purge       (`purge_workflow`)
- drive       (runs the full management sequence: start -> status -> wait-for-hold ->
               pause -> status(SUSPENDED) -> resume -> status(RUNNING) ->
               raise-event(go-no-go) -> wait(COMPLETED), recording every management call)
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time

from dapr.ext.workflow import DaprWorkflowClient, WorkflowStatus

WORKFLOW_NAME = "christmas_eve_launch"
GO_NO_GO_EVENT = "go-no-go"


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def state_snapshot(state):
    if state is None:
        return None
    return {
        "instanceId": state.instance_id,
        "name": state.name,
        "runtimeStatus": state.runtime_status.name if state.runtime_status else None,
        "createdAt": state.created_at.isoformat() if state.created_at else None,
        "lastUpdatedAt": state.last_updated_at.isoformat() if state.last_updated_at else None,
        "output": json.loads(state.serialized_output) if state.serialized_output else None,
    }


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


def wait_for_hold_stage(client, instance_id, timeout_s=45.0):
    """Wait until `fuel-sleigh` has completed and the workflow is holding for `go-no-go`."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            hist = client.get_workflow_history(instance_id)
            fueled = any(
                h.event_type.name == "TASK_SCHEDULED" and h.name == "fuel-sleigh"
                for h in hist
            )
            fuel_done = sum(1 for h in hist if h.event_type.name == "TASK_COMPLETED") >= 1
            holding = any(h.event_type.name == "TIMER_CREATED" for h in hist)
            if fueled and fuel_done and holding:
                return True
        except Exception:
            pass
        time.sleep(0.3)
    return False


def wait_for_status(client, instance_id, target_status, timeout_s=20.0):
    deadline = time.time() + timeout_s
    last = None
    while time.time() < deadline:
        last = client.get_workflow_state(instance_id)
        if last and last.runtime_status == target_status:
            return last
        time.sleep(0.25)
    return last


def cmd_drive(client, args):
    payload = json.loads(args.input.read_text(encoding="utf-8-sig"))
    trace = []

    def record(action, detail=None):
        entry = {"atUtc": utc_now(), "action": action, "detail": detail}
        trace.append(entry)
        print(f"[console] {action}: {json.dumps(detail)}", flush=True)

    # 1. Start workflow via management API
    iid = client.schedule_new_workflow(
        workflow=WORKFLOW_NAME,
        instance_id=args.instance,
        input=payload,
    )
    record("schedule_new_workflow", {"instanceId": iid, "workflow": WORKFLOW_NAME})

    # 2. Wait for workflow to reach RUNNING and inspect status
    running = wait_for_status(client, iid, WorkflowStatus.RUNNING, timeout_s=20.0)
    record("get_workflow_state", state_snapshot(running))

    # 3. Wait until districts + cross-app fuel-sleigh complete and hold begins
    reached_hold = wait_for_hold_stage(client, iid, timeout_s=args.hold_wait)
    record("hold_check", {"reachedHoldAfterFuelSleigh": reached_hold})

    # 4. Pause during the hold and confirm SUSPENDED status
    client.pause_workflow(iid)
    suspended = wait_for_status(client, iid, WorkflowStatus.SUSPENDED, timeout_s=20.0)
    record("pause_workflow", state_snapshot(suspended))

    # 5. Resume and confirm RUNNING status
    client.resume_workflow(iid)
    resumed = wait_for_status(client, iid, WorkflowStatus.RUNNING, timeout_s=20.0)
    record("resume_workflow", state_snapshot(resumed))

    # 6. Raise go-no-go external event with flight director decision
    event_payload = {"decision": args.decision}
    client.raise_workflow_event(
        instance_id=iid,
        event_name=GO_NO_GO_EVENT,
        data=event_payload,
    )
    record("raise_workflow_event", {"eventName": GO_NO_GO_EVENT, "data": event_payload})

    # 7. Wait for completion and fetch final state + history
    final = client.wait_for_workflow_completion(iid, timeout_in_seconds=120)
    if not final or final.runtime_status != WorkflowStatus.COMPLETED or not final.serialized_output:
        raise RuntimeError(f"Launch workflow did not complete cleanly: {final}")
    record("wait_for_workflow_completion", state_snapshot(final))

    output = json.loads(final.serialized_output)
    history = export_history(client, iid)
    summary = {
        "instanceId": iid,
        "workflow": WORKFLOW_NAME,
        "managementCalls": [t["action"] for t in trace],
        "output": output,
    }
    write_json(args.out, "output.json", output)
    write_json(args.out, "history.json", history)
    write_json(args.out, "management-trace.json", trace)
    write_json(args.out, "summary.json", summary)

    if args.purge:
        client.purge_workflow(iid)
        record("purge_workflow", {"instanceId": iid})
        write_json(args.out, "management-trace.json", trace)

    print(json.dumps(output, indent=2), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_start = sub.add_parser("start", help="Start a new launch workflow instance")
    p_start.add_argument("--instance", required=True)
    p_start.add_argument("--input", type=Path, default=Path(__file__).with_name("input.json"))

    p_status = sub.add_parser("status", help="Inspect current workflow state")
    p_status.add_argument("--instance", required=True)

    p_pause = sub.add_parser("pause", help="Pause a running workflow instance")
    p_pause.add_argument("--instance", required=True)

    p_resume = sub.add_parser("resume", help="Resume a paused workflow instance")
    p_resume.add_argument("--instance", required=True)

    p_raise = sub.add_parser("raise-event", help="Raise go-no-go external event")
    p_raise.add_argument("--instance", required=True)
    p_raise.add_argument("--event", default=GO_NO_GO_EVENT)
    p_raise.add_argument("--decision", default="go")

    p_wait = sub.add_parser("wait", help="Wait for workflow completion and print output")
    p_wait.add_argument("--instance", required=True)

    p_purge = sub.add_parser("purge", help="Purge a completed workflow instance")
    p_purge.add_argument("--instance", required=True)

    p_drive = sub.add_parser("drive", help="Drive full start->status->pause->resume->go->wait lifecycle")
    p_drive.add_argument("--instance", required=True)
    p_drive.add_argument("--input", type=Path, default=Path(__file__).with_name("input.json"))
    p_drive.add_argument("--decision", default="go")
    p_drive.add_argument("--hold-wait", type=float, default=45.0)
    p_drive.add_argument("--out", type=Path, default=None)
    p_drive.add_argument("--purge", action="store_true", help="Purge instance after exporting output")

    args = parser.parse_args()
    client = DaprWorkflowClient()
    try:
        if args.command == "start":
            payload = json.loads(args.input.read_text(encoding="utf-8-sig"))
            iid = client.schedule_new_workflow(workflow=WORKFLOW_NAME, instance_id=args.instance, input=payload)
            print(json.dumps({"started": iid}, indent=2))
        elif args.command == "status":
            print(json.dumps(state_snapshot(client.get_workflow_state(args.instance)), indent=2))
        elif args.command == "pause":
            client.pause_workflow(args.instance)
            print(json.dumps({"paused": args.instance}, indent=2))
        elif args.command == "resume":
            client.resume_workflow(args.instance)
            print(json.dumps({"resumed": args.instance}, indent=2))
        elif args.command == "raise-event":
            client.raise_workflow_event(
                instance_id=args.instance,
                event_name=args.event,
                data={"decision": args.decision},
            )
            print(json.dumps({"raised": args.event, "decision": args.decision}, indent=2))
        elif args.command == "wait":
            final = client.wait_for_workflow_completion(args.instance, timeout_in_seconds=120)
            print(json.dumps(state_snapshot(final), indent=2))
        elif args.command == "purge":
            client.purge_workflow(args.instance)
            print(json.dumps({"purged": args.instance}, indent=2))
        elif args.command == "drive":
            cmd_drive(client, args)
    finally:
        client.close()


if __name__ == "__main__":
    main()
