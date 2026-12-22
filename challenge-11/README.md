# Challenge 11 · The Second Workshop

Two-app Dapr Workflow solution in Python combining **cross-app activity calls** (`ctx.call_activity(..., app_id="southern-workshop")`), **fan-out / fan-in** (`when_all`), **SDK activity retry policies** (`RetryPolicy`) backed by a Dapr state store, and an **external event raced against a durable timer** (`when_any`).

## App separation

- **App A (`station`, [station.py](station.py))**: registers **only** the `process_shipment` workflow (zero activities registered).
- **App B (`southern-workshop`, [southern_workshop.py](southern_workshop.py))**: registers **only** the `paint` and `quality_check` activities (zero workflows registered), backed by a Dapr state store (`statestore` locally / `kvstore` on Diagrid Cloud).

## Answer key & output

Input ([input.json](input.json)):

```json
{
  "shipmentId": "SH-21",
  "toys": ["TRAIN", "DOLL", "KITE"],
  "colour": "red"
}
```

| Toy | Colour | Painted by | Attempts | Notes |
| --- | --- | --- | ---: | --- |
| `TRAIN` | `red` | `southern-workshop` | 1 | Passed on first attempt |
| `DOLL` | `red` | `southern-workshop` | 1 | Passed on first attempt |
| `KITE` | `red` | `southern-workshop` | 2 | Failed attempt 1 (`PaintBoothFault`), passed on retry via SDK `RetryPolicy` |
| **Total** | | | **4** | **`paintAttempts = 4`** |

- **`paintAttempts`: `4`**
- **`carrier`: `polar-express`** (`shipment-confirmed` external event raised before the durable timer fired)
- **`qualityCheck`: `{ "passed": true, "checkedBy": "southern-workshop" }`**

## What happened

- **Local Dapr OSS 1.19.3 (two separate `daprd` sidecars sharing SQLite `statestore`)**
  - `station` (`sh-21-oss-1222a`) fanned out three cross-app `paint` calls to `southern-workshop` with `PAINT_RETRY_POLICY` (`max_number_of_attempts=3`, `first_retry_interval=1s`, `backoff_coefficient=2.0`, `max_retry_interval=4s`).
  - `southern-workshop` persisted per-`(workflowInstanceId, toy)` attempt counts in Dapr `statestore` (`paint-attempt/sh-21-oss-1222a/<toy>`). `TRAIN` and `DOLL` succeeded on attempt 1; `KITE` failed attempt 1, triggered the SDK retry timer (`999 ms`), and passed on attempt 2.
  - After all three `paint` calls completed, `process_shipment` raced `wait_for_external_event("shipment-confirmed")` against a 30 s durable timer; `shipment-confirmed` (`{"carrier": "polar-express"}`) arrived first.
  - `station` then scheduled cross-app `quality_check` on `southern-workshop`, which confirmed every toy was painted `red` and returned `{"passed": true, "checkedBy": "southern-workshop"}`.
  - Evidence: [OSS Event History](evidence/oss/event-history.png) · [OSS Apps List](evidence/oss/apps-list.png) · [OSS Output](evidence/oss/output.json) · [OSS History](evidence/oss/history.json) · [OSS Summary](evidence/oss/summary.json)

- **Free Diagrid Cloud (`default` project, apps `station` and `southern-workshop`, managed `kvstore`)**
  - Same two-app source and input (`WORKSHOP_STATE_STORE=kvstore`), instance `sh-21-cloud-1222a`.
  - Returned identical output (`paintAttempts: 4`, `carrier: "polar-express"`, `paintedBy` and `checkedBy: "southern-workshop"`).
  - Evidence: [Diagrid Cloud workflow graph](evidence/cloud/diagrid-graph.png) · [Cloud Output](evidence/cloud/output.json) · [Cloud History](evidence/cloud/history.json) · [Cloud Summary](evidence/cloud/summary.json)

## Run tests and locally

```sh
python -m unittest discover -v
```

Run both apps with Dapr multi-app run:

```sh
dapr run -f dapr.yaml
```

Built with an AI coding agent using the Dapr Python Workflow SDK, as permitted by the [challenge rules](https://github.com/diagrid-labs/advent-of-workflow/issues/18).
