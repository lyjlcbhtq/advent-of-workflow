# Challenge 10 · Power Rationing on Deck Four

Batch-assembly Dapr Workflow in Python combining **workflow concurrency limits** (`spec.workflow.activityConcurrencyLimits` in a Dapr `Configuration` resource), **child workflows**, **fan-out / fan-in** (`when_all`), and **SDK activity retry policies** backed by a Dapr state store.

## Answer key & output

Input ([input.json](input.json)):

```json
{
  "batchId": "BATCH-19",
  "crates": [
    { "crateId": "C1", "toys": ["TRAIN", "DOLL", "KITE", "ROBOT"] },
    { "crateId": "C2", "toys": ["DRUM", "BLOCKS", "PUZZLE", "DOLL"] },
    { "crateId": "C3", "toys": ["ROBOT", "TRAIN", "BLOCKS", "KITE"] }
  ]
}
```

| Crate | Toys | Item count | Weight (grams) |
| --- | --- | ---: | ---: |
| C1 | TRAIN (1200) + DOLL (450) + KITE (300) + ROBOT (2100) | 4 | 4,050 |
| C2 | DRUM (950) + BLOCKS (600) + PUZZLE (350) + DOLL (450) | 4 | 2,350 |
| C3 | ROBOT (2100) + TRAIN (1200) + BLOCKS (600) + KITE (300) | 4 | 4,200 |
| **Total** | **12 toys across 3 crates** | **12** | **10,600** |

- **`totalWeightGrams`: `10600`**

## What happened

- **Local Dapr OSS 1.19.3 (`--config ./config/config.yaml`, SQLite `statestore`)**
  - Loaded [config/config.yaml](config/config.yaml) (`kind: Configuration`, `metadata.name: deck-four-config`) setting `spec.workflow.activityConcurrencyLimits` to `name: assemble`, `maxConcurrent: 3`.
  - Parent workflow `assemble_batch` (`batch-19-oss-1219a`) fanned out three `assemble_crate` child workflows (`:0001`, `:0002`, `:0003`) simultaneously.
  - Each `assemble_crate` child fanned out all four `assemble` activities and waited together via `when_all` (no semaphore or manual batching in code).
  - `assemble` persisted per-`(child_instance_id, toy)` attempt counts in Dapr `statestore` (`assemble-attempt/<child_instance_id>/<toy>`): C1's and C3's `ROBOT` each failed attempt 1, triggered the SDK `RetryPolicy` (1 s retry interval), and passed on attempt 2 (final persisted count `2` for both `ROBOT` entries, `1` for the other 10 toys). C2 (no `ROBOT`) completed in `91 ms`; C1 and C3 completed after retry in `1.1 s`.
  - Evidence: [OSS Event History](evidence/oss/batch-event-history.png) · [OSS Output](evidence/oss/output.json) · [OSS History](evidence/oss/history.json) · [OSS Summary](evidence/oss/summary.json)

- **Free Diagrid Cloud (`default` project, app `advent-station`, managed `kvstore`)**
  - Same workflow source and input (`ASSEMBLY_STATE_STORE=kvstore`), instance `batch-19-cloud-1219a`.
  - Both C1 (`:0001`) and C3 (`:0003`) `ROBOT` activities failed attempt 1 and succeeded on retry; parent `assemble_batch` returned the exact same ordered batch output (`totalItems: 12`, `totalWeightGrams: 10600`).
  - Evidence: [Diagrid Cloud workflow graph](evidence/cloud/diagrid-graph.png) · [Cloud Output](evidence/cloud/output.json) · [Cloud History](evidence/cloud/history.json) · [Cloud Summary](evidence/cloud/summary.json)

## How it works

- [config/config.yaml](config/config.yaml) sets `spec.workflow.activityConcurrencyLimits` with `name: assemble` and `maxConcurrent: 3`, loaded via `--config ./config/config.yaml` (and configured in [dapr.yaml](dapr.yaml) via `configFilePath: ./config/config.yaml`).
- [app.py](app.py) registers `assemble_batch` (parent), `assemble_crate` (child), and `assemble` (activity). Both fan-outs schedule all tasks first and await them together with `when_all`. `assemble` is scheduled with `RetryPolicy(max_number_of_attempts=3, first_retry_interval=timedelta(seconds=1), backoff_coefficient=2.0, max_retry_interval=timedelta(seconds=4))`.
- [factory.py](factory.py) implements the toy weight catalogue and persists attempt counts in the Dapr state store (`DaprClient().get_state` / `save_state`) keyed by the child workflow's `instance_id` and toy name.

## Run tests and locally

```sh
python -m unittest discover -v
```

Run with Dapr OSS (loading the concurrency limit Configuration):

```sh
dapr run --app-id deck-four --config ./config/config.yaml -- python app.py --instance batch-19-fresh --out evidence/oss
```

Or via multi-app run file (`dapr run -f dapr.yaml`), and on Diagrid Cloud:

```sh
ASSEMBLY_STATE_STORE=kvstore diagrid dev run --project default --id advent-station -- python app.py --instance batch-19-cloud-fresh --out evidence/cloud
```

Built with an AI coding agent using the Dapr Python Workflow SDK, as permitted by the [challenge rules](https://github.com/diagrid-labs/advent-of-workflow/issues/17).
