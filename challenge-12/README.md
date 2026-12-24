# Challenge 12 · Christmas Eve Launch

Capstone two-app Dapr Workflow solution in Python composing **five distinct Dapr Workflow patterns** across two separate apps (`station` and `hangar`), driven end to end through the **Dapr Workflow Management API** ([console.py](console.py)).

## App separation & patterns

- **App A (`station`, [station.py](station.py))**: registers `christmas_eve_launch` (parent workflow), `plan_district` (child workflow), and station-local activities (`calculate_loads`, `build_manifest`). **Never registers `fuel-sleigh`.**
- **App B (`hangar`, [hangar.py](hangar.py))**: separate process registering **only** the `fuel-sleigh` activity (zero workflows).
- **Flight Director Management Console ([console.py](console.py))**: separate CLI using `DaprWorkflowClient` (Dapr Workflow Management API) supporting `start`, `status`, `pause`, `resume`, `raise-event`, `wait`, `purge`, and `drive`.

### Composed Dapr Workflow patterns (5)

1. **Fan-out / fan-in (`when_all`)**: `christmas_eve_launch` fans out one `plan_district` child workflow per district simultaneously and waits for all together in input order.
2. **Child workflows (`call_child_workflow`)**: each district runs as an independent `plan_district` child workflow instance.
3. **Task chaining**: each `plan_district` chains `calculate_loads` → `build_manifest`, and the parent chains district planning → remote `fuel-sleigh` → `go-no-go` hold → launch summary.
4. **Cross-app activity call with SDK `RetryPolicy`**: `christmas_eve_launch` schedules `fuel-sleigh` on `hangar` via `ctx.call_activity("fuel-sleigh", ..., retry_policy=FUEL_RETRY_POLICY, app_id="hangar")`.
5. **External event raced against a durable timer (`when_any`)**: holds for `wait_for_external_event("go-no-go")` raced against `create_timer(timedelta(seconds=120))`.

## Answer key & output

Input ([input.json](input.json)):

```json
{
  "launchId": "XMAS-EVE-26",
  "districts": [
    { "district": "north-ridge", "households": 120 },
    { "district": "glacier-bay", "households": 75 },
    { "district": "aurora-flats", "households": 210 }
  ]
}
```

| District | Households | `sleighLoads` (`ceil(h/50)`) | `manifestId` |
| --- | ---: | ---: | --- |
| `north-ridge` | 120 | 3 | `MAN-north-ridge` |
| `glacier-bay` | 75 | 2 | `MAN-glacier-bay` |
| `aurora-flats` | 210 | 5 | `MAN-aurora-flats` |
| **Total** | **405** | **10** | **`totalSleighLoads = 10`** |

- **`totalSleighLoads`: `10`**
- **`fuelKg`: `900`** (`10 × 90 kg`, calculated by `fuel-sleigh` in `hangar`, `fueledBy: "hangar"`)
- **`status`: `"launched"`** (after `go-no-go` external event `{"decision": "go"}`)

## Management API lifecycle driven by `console.py`

1. `schedule_new_workflow` (`start`) — launched `christmas_eve_launch`
2. `get_workflow_state` (`status`) — verified `RUNNING`
3. `pause_workflow` (`pause`) + `get_workflow_state` — paused during the `go-no-go` hold and verified `SUSPENDED`
4. `resume_workflow` (`resume`) + `get_workflow_state` — resumed hold and verified `RUNNING`
5. `raise_workflow_event` (`raise-event`) — sent `go-no-go` with `{"decision": "go"}`
6. `wait_for_workflow_completion` + `get_workflow_history` — verified `COMPLETED` (`launched`) and captured screenshots before any purge (`console.py purge` is also supported)

## What happened

- **Local Dapr OSS 1.19.3 (two separate `daprd` sidecars: `station` + `hangar`, SQLite `statestore`)**
  - Instance: `xmas-eve-oss-1224a`.
  - All 3 `plan_district` child workflows completed in parallel (`north-ridge: 3`, `glacier-bay: 2`, `aurora-flats: 5`), cross-app `fuel-sleigh` ran in `hangar` (`fuelKg: 900`, `fueledBy: "hangar"`), management console paused (`SUSPENDED`) and resumed (`RUNNING`) during the hold, raised `go-no-go` (`{"decision": "go"}`), and completed `launched`.
  - Evidence: [OSS Event History](evidence/oss/event-history.png) · [OSS Apps List](evidence/oss/apps-list.png) · [OSS Output](evidence/oss/output.json) · [OSS History](evidence/oss/history.json) · [OSS Management Trace](evidence/oss/management-trace.json)

- **Free Diagrid Cloud (`default` project, apps `station` and `hangar`)**
  - Instance: `xmas-eve-cloud-1224a`.
  - Same two-app source and management console sequence (`start` → `status` → `pause` → `resume` → `raise-event` → `wait`), returning identical output (`totalSleighLoads: 10`, `fuelKg: 900`, `fueledBy: "hangar"`, `status: "launched"`).
  - Evidence: [Diagrid Cloud workflow graph](evidence/cloud/diagrid-graph.png) · [Cloud Output](evidence/cloud/output.json) · [Cloud History](evidence/cloud/history.json) · [Cloud Management Trace](evidence/cloud/management-trace.json)

## Run tests and locally

```sh
python -m unittest discover -v
```

Run both apps with Dapr multi-app run, then drive from the console:

```sh
dapr run -f dapr.yaml
python console.py drive --instance xmas-eve-fresh --decision go --out evidence/oss
```

Built with an AI coding agent using the Dapr Python Workflow SDK, as permitted by the [challenge rules](https://github.com/diagrid-labs/advent-of-workflow/issues/19).
