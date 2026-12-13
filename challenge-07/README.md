# Sleigh Bay Rollback

The stock, line and bay return receipts. Rudolph is unavailable, so the fourth reservation never returns one. The expected count for [the published input](https://github.com/diagrid-labs/advent-of-workflow/issues/14) is **3**. The workflow releases BAY-4, then WL-2, then 40 trains. Both actual runs finished with runtime status `COMPLETED` and business status `compensated`.

## Trace the two runs

| Runtime and instance | Evidence |
| --- | --- |
| Dapr OSS 1.19.3 with local SQLite, `sleigh-oss-20261213-1910a` | [Instance](evidence/workflow-detail.jpg) · [Reservations](evidence/event-history-start.jpg) · [Retries and releases](evidence/event-history-rollback.jpg) · [Event history](evidence/event-history.txt) · [Output](evidence/workflow-output.json) |
| Diagrid Cloud free project, `sleigh-cloud-20261213-1910a` | [Instance](evidence/diagrid-completed.jpg) · [Graph](evidence/diagrid-graph.jpg) · [Detail](evidence/diagrid-retry-detail.jpg) · [Failed activities](evidence/diagrid-attempts.jpg) · [Timeline](evidence/cloud-timeline.txt) · [Output](evidence/cloud-output.json) |

| Event IDs | Observation in both runs |
| --- | --- |
| 1, 2, 3 | Stock, line and bay completed in sequence. |
| 4, 6, 8 | Three pilot attempts failed. Timers 5 and 7 separated them. |
| 9, 10, 11 | Bay, line and stock releases each completed before the next step. |

The Diagrid graph labels the pilot node “3 retries”. Its [History view](evidence/cloud-timeline.txt) shows three scheduled attempts in total, including the first, with two retry timers. Both timelines end with `ExecutionCompleted`. The cloud timeline was copied with error stacks collapsed. The screenshots are direct crops of the two dashboards.

## Where rollback begins

[The workflow](app.py) yields one SDK activity at a time. Each reservation uses the same three-attempt retry policy, with delays of one and two seconds. Only the final task failure reaches the exception handler. A transient error that recovers on retry returns one receipt.

Each successful reversible step contributes a matching release name and its receipt to a stack. The workflow pops that stack in reverse order on failure. A failed pilot adds no receipt. A successful pilot completes the booking and leaves the stack untouched. The example uses plain activities without external services. If a release fails, its error propagates so that partial recovery cannot look complete.

## Reproduce

Use Python 3.12 and a local Dapr runtime with placement, scheduler and an actor state store. From this directory run the following commands with a new instance ID.

```sh
python -m pip install -r ../challenge-01/requirements.txt
python -m unittest discover -v
dapr run --app-id advent-station -- python app.py --instance my-sleigh-run
```

The scheduling tests exercise all four failure positions, successful booking, individual receipts and failure of a release. The evidence test checks the saved ordering and output independently of the generator. To try the successful path, change `pilotAvailable` to `true` in a copy of the JSON and pass its path via `--input` on a fresh run.

The Diagrid run used the same Python source and input with the existing `advent-station` app in the free project. No managed key-value or pub/sub resource is needed.

The organizers supplied the scenario and input. The challenge explicitly allows AI agents. OpenAI Codex implemented and tested this entry, ran both environments and prepared the evidence and submission for this account.
