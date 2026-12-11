"""One Dapr generation reads one cycle. The durable timer precedes continue-as-new."""
import argparse
from datetime import timedelta
import json
from pathlib import Path
from dapr.ext.workflow import DaprWorkflowClient, WorkflowRuntime
from monitor import sample, advance
runtime=WorkflowRuntime()

@runtime.activity
def read_telemetry(_ctx, request):
    return sample(request)

@runtime.workflow
def telemetry_monitor(ctx, state):
    reading = yield ctx.call_activity(read_telemetry, input={"reindeer":state["reindeer"],"cycle":state["cycle"]})
    finished, result=advance(state,reading)
    if finished:
        return result
    yield ctx.create_timer(timedelta(seconds=2))
    ctx.continue_as_new(result)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--instance", required=True)
    args=parser.parse_args()
    state=json.loads(Path(__file__).with_name("input.json").read_text(encoding="utf-8-sig"))
    runtime.start()
    try:
        client=DaprWorkflowClient()
        instance=client.schedule_new_workflow(telemetry_monitor,input=state,instance_id=args.instance)
        result=client.wait_for_workflow_completion(instance,timeout_in_seconds=150)
        if not result or not result.serialized_output:
            raise RuntimeError("Monitor returned no telemetry result")
        out=json.loads(result.serialized_output)
        if not isinstance(out,dict) or 'cyclesRun' not in out: raise RuntimeError("No final cycle in output")
        print(json.dumps(out,indent=2))
    finally:
        runtime.shutdown()

if __name__=="__main__": main()
