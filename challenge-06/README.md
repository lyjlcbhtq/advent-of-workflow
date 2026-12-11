# Vacuum Tube Failure

Deck Two has six vacuum tubes. A transient flicker should retry just one tube. A closed parts supplier should fail once. This example runs both cases inside one durable Dapr workflow and completes with a report.

## What happened

For bank B-3, the six tubes required **3, 1, 2, 1, 3, 1** attempts in input order. That gives **11 total attempts**. T1, T3 and T5 were worn. The final order returned the recorded failure reason `supplier closed`. The other tubes were not retested.

| Observed run | Evidence |
| --- | --- |
| Dapr OSS 1.19.3, SQLite, instance `bank-oss-20261211-1840b` | [First six scheduled tests](evidence/event-history.png), [failed order and completion](evidence/event-history-completion.png), [instance detail](evidence/workflow-detail.png), [full history](evidence/event-history.txt), [workflow output](evidence/workflow-output.json) |
| Same code on Diagrid Cloud, instance `bank-cloud-20261211-1840a` | [Parallel graph](evidence/diagrid-graph.jpg), [completed instance](evidence/diagrid-completed.jpg), [cloud output](evidence/cloud-output.json) |

After the local worker exited, an independent client read [the six counters](evidence/persisted-counts.json) back from the Dapr state API. Each key contains the workflow instance ID and tube ID. The provider is the local `statestore` or the project's existing managed `kvstore`. The workflow logic is identical in both environments.

## How it works

[app.py](app.py) schedules every `test_tube` activity first. It then waits for all of them with `when_all`. The Dapr retry policy permits three attempts, starts with a one-second delay, doubles the delay, and caps it at two seconds. There is no retry loop in application code.

[bank.py](bank.py) saves the incremented attempt count before reporting a flicker. Each logical tube has one scheduled activity and its runtime-managed retries. This read-and-save model demonstrates the required failure rule. It does not claim exactly-once counting across arbitrary infrastructure crashes between saving and returning.

The final `order_replacement` call has no retry policy. A closed supplier raises the SDK's `NonRetryableError`. Only the expected failure becomes a report entry. An unrelated error remains visible to the caller.

## Run locally

Use Python 3.12 and a local Dapr 1.19 installation with the workflow scheduler, placement and the normal `statestore` component. Run from this directory and choose an unused instance ID each time.

```sh
python -m pip install -r ../challenge-01/requirements.txt
python -m unittest discover -v
dapr run --app-id advent-station -- python app.py --instance my-fresh-tube-bank
```

An optional `TUBE_STATE_STORE` environment setting selects another Dapr state component. The local default is `statestore`. The free Diagrid project used `kvstore` with the same source and input.

The [published challenge](https://github.com/diagrid-labs/advent-of-workflow/issues/13) supplies the input and permits AI agents. An AI coding agent wrote the implementation and tests, ran both environments, and prepared the screenshots and submission for this GitHub account. Organizer review determines acceptance and bonus credit.
