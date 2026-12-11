# The Nice List Terminal

Bo's deeds add up to 50. That puts Bo in the grey band, where the workshop operator has 20 seconds to decide. [Challenge 03](https://github.com/diagrid-labs/advent-of-workflow/issues/10) asks for two instances of the same workflow with the same input.

| Run | What reaches the workflow first | Verdict | Gift budget |
| --- | --- | --- | ---: |
| A | The operator's external `verdict` event | naughty | 0 |
| B | The durable deadline, with no external response | nice | 100 |

## Reproduce both paths

Use a local Dapr environment that supports workflows and Python 3.12. Run the following from this directory. Use new instance IDs on later runs.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -v
dapr run --app-id nice-list -- python app.py --instance nice-list-operator --mode operator
dapr run --app-id nice-list -- python app.py --instance nice-list-timeout --mode timeout
```

The external demonstration client sends the published operator payload only when the workflow reports that the terminal is waiting. In timeout mode the client sends no event. It prints the SDK's completed output.

## Inspect the decision

Open **Workflows** in the [Dapr Dev Dashboard](https://github.com/diagridio/dev-dashboard) and inspect **Event History** separately for both instance IDs. The operator instance records the `verdict` event. The unanswered instance records the timer firing.

`workflow.py` schedules the `score_conduct` activity. A score below 40 or above 60 returns immediately. For an inclusive grey-band score it creates an external event subscription and a durable timer, then yields Dapr's `when_any` task. The first task to complete sets the verdict. The operator demonstration client lives separately in `app.py`.

Six unit tests cover lookup boundaries, input-derived scores, both decisions and budgets, and invalid verdicts. The organizers supplied the input and scoring rules. An AI coding agent implemented this entry and its tests under the [published AI allowance](https://github.com/diagrid-labs/advent-of-workflow/issues/10).

## Verified runs on 11 December 2026

Local Dapr 1.19.3 instance(s): verdict-operator-1211-1652 and verdict-timeout-1211-1652. The dashboard event history and SDK output were captured from those runs.

- [Event history operator](evidence/event-history-operator.png)
- [Event history timeout](evidence/event-history-timeout.png)
- [Actual workflow output](evidence/workflow-output.json)
- [Diagrid Cloud graph for verdict-cloud-1211-1654](evidence/diagrid-graph.png)

The same source ran in the free cloud project. Organizer review determines pass and bonus credit.
