"""Durable adjudication. Only a grey-band score starts the event/timer race."""
from datetime import timedelta
from dapr.ext.workflow import WorkflowRuntime, when_any
from conduct import score_deeds, score_band, verdict_record

runtime = WorkflowRuntime()
VERDICT_WINDOW = timedelta(seconds=20)
WAITING = "awaiting-operator-verdict"


@runtime.activity
def score_conduct(_ctx, deeds):
    return score_deeds(deeds)


@runtime.workflow
def nice_list_terminal(ctx, child):
    score = yield ctx.call_activity(score_conduct, input=child["deeds"])
    band = score_band(score)
    if band != "grey":
        return verdict_record(child, score, band, "score")

    event = ctx.wait_for_external_event("verdict")
    deadline = ctx.create_timer(VERDICT_WINDOW)
    ctx.set_custom_status(WAITING)
    first = yield when_any([event, deadline])
    if first is event:
        return verdict_record(child, score, event.get_result()["verdict"], "operator")
    return verdict_record(child, score, "nice", "timeout")
