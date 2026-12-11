# The District Relay

One station parent starts a separate Dapr child workflow for each district. Each child schedules three durable activities. The parent collects completed manifests in input order and sums the values the children return.

## Run

With Dapr 1.19+, Python, placement and an actor state store available, run these commands from this directory. Choose a fresh instance ID for each independent run.

```sh
python -m pip install -r ../challenge-01/requirements.txt
python -m unittest -v
dapr run --app-id district-relay -- python app.py --instance relay-plan24-001
```

The published roster contains 120, 75 and 210 households. At 50 households per sleigh, the three districts need 3, 2 and 5 loads. Together they serve 405 households in 10 loads. The tests cover exact multiples, an empty plan, invalid counts and aggregation of child results.

To inspect the run, open the station parent in the Dapr Dev Dashboard and expand Event History. It records three child workflow starts and completions. Each child's own history contains `load_roster`, `allocate_capacity` and `seal_manifest`.

The sample and acceptance criteria come from [challenge 05](https://github.com/diagrid-labs/advent-of-workflow/issues/12). An AI coding agent authored the implementation and tests for this entry under the organizer's AI participation rule.

## Verified runs on 11 December 2026

Local Dapr 1.19.3 instance(s): district-1211-1649. The dashboard event history and SDK output were captured from those runs.

- [Event history](evidence/event-history.png)
- [Actual workflow output](evidence/workflow-output.json)
- [Diagrid Cloud graph for district-cloud-1211-1654](evidence/diagrid-graph.png)

The same source ran in the free cloud project. Organizer review determines pass and bonus credit.
