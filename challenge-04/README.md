# Challenge 04 • Reindeer Telemetry Array

Comet is ready to fly on the fourth reading. Before then, cycle two records a heart rate of 91 and cycle three records harness tension of 455. The published input and thresholds are from the [organizer's fourth challenge](https://github.com/diagrid-labs/advent-of-workflow/issues/11).

Each workflow generation asks one activity for its reading. It adds new alerts to the incoming state and checks flight readiness before the cycle budget. If another cycle is needed, it schedules a two-second durable timer and asks Dapr to continue as new under the same instance ID. No process-local delay or in-memory counter is used.

## Reproduce

Use an initialized Dapr 1.19+ environment with workflow actor storage and Python 3.12. From this directory run the commands below. Use a fresh instance ID each time.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -v
dapr run --app-id advent-station -- python app.py --instance comet-demo-001
```

## Evidence

The local instance `comet-1211-1653` returned `flight-ready`, four cycles and two alerts. The [SDK output](evidence/workflow-output.json) contains both alerts with their cycle and value, even though the [final generation's history](evidence/event-history.png) includes only its final telemetry activity. The [full local run](evidence/workflow-detail.png) shows its input and output. Six unit tests cover full progression, exact threshold boundaries, readiness priority, multiple alerts, budget exhaustion and unknown cycles.

An AI coding agent implemented the workflow, ran the tests and captured the evidence. The event rules allow this development method.

## Verified runs on 11 December 2026

Local Dapr 1.19.3 instance(s): comet-1211-1653. The dashboard event history and SDK output were captured from those runs.

- [Event history](evidence/event-history.png)
- [Actual workflow output](evidence/workflow-output.json)
- [Diagrid Cloud graph for comet-cloud-1211-1654](evidence/diagrid-graph.png)

The same source ran in the free cloud project. Organizer review determines pass and bonus credit.
