# Challenge 09 · Firmware Upgrade, Engines Running

Side-by-side Dapr Workflow versioning in Python while an in-flight v1 instance is waiting for a `dispatch` external event.

## What happened

Input for both v1 and v2:

```json
{
  "routeId": "R-9",
  "regions": ["north", "east"]
}
```

Region leg counts (`north: 4`, `east: 3`) sum to **`totalLegs = 7`** for both versions.

- **Local Dapr OSS 1.19.3 (SQLite `statestore`)**
  1. Phase 1 (`--phase start-v1`) ran a v1-only worker registering only `plan_route_v1` and `plan_region`. It started `route-v1-oss-1217a` at `2026-12-17T13:30:11.796Z`, waited until custom status `awaiting-dispatch` (`13:30:32.255Z`), and exited.
  2. Phase 2 (`--phase ship-v2`) restarted the app at `13:30:34.940Z` with `plan_route_v1` untouched alongside `plan_route_v2`, `plan_region_child`, `plan_region`, and `check_airspace`.
  3. Confirmed `route-v1-oss-1217a` was still waiting for `dispatch`, started `route-v2-oss-1217a` by exact workflow name `plan_route_v2` at `13:30:34.942Z`, and raised empty-payload `dispatch` to `route-v1-oss-1217a` (`13:30:34.949Z`) and `route-v2-oss-1217a` (`13:30:34.951Z`).
  4. `route-v1-oss-1217a` finished on v1 steps (`plan_region` activities only, `version: "v1"`, `totalLegs: 7`). `route-v2-oss-1217a` ran `plan_region_child` for `north` and `east`, then `check_airspace` with SDK `RetryPolicy` backed by `statestore` (attempt 1 failed and persisted, 1 s retry timer fired, attempt 2 returned `"clear"`, persisted count = `2`, `version: "v2"`, `totalLegs: 7`).
  - Evidence: [v1 Event History](evidence/oss/v1-event-history.png) · [v2 Event History](evidence/oss/v2-event-history.png) · [v1 output](evidence/oss/v1-output.json) · [v2 output](evidence/oss/v2-output.json) · [Upgrade summary](evidence/oss/upgrade-summary.json)

- **Free Diagrid Cloud (`default` project, managed `kvstore`)**
  1. Same two-phase process restart with the same source and input (`AIRSPACE_STATE_STORE=kvstore`).
  2. `route-v1-cloud-1217a` started at `2026-12-17T14:19:42.509Z`, reached `awaiting-dispatch` at `14:19:49.928Z`, and stayed in flight across the v1-only shutdown and v2 app restart (`14:20:17.815Z`).
  3. `route-v2-cloud-1217a` started at `14:20:22.053Z`; `dispatch` was sent to `route-v1-cloud-1217a` at `14:20:24.571Z` and to `route-v2-cloud-1217a` at `14:20:25.314Z`.
  4. Both completed identically (`totalLegs: 7`, v1 with `version: "v1"`, v2 with `version: "v2"`, `airspace: "clear"`, `kvstore` persisted attempts = `2`).
  - Evidence: [Diagrid Cloud v2 workflow graph](evidence/cloud/diagrid-graph.png) · [Cloud v1 output](evidence/cloud/v1-output.json) · [Cloud v2 output](evidence/cloud/v2-output.json) · [Cloud upgrade summary](evidence/cloud/upgrade-summary.json)

## How it works

- [app.py](app.py) keeps `plan_route_v1` registered and unchanged alongside `plan_route_v2` and starts instances by their exact versioned workflow names so Dapr records `plan_route_v1` and `plan_route_v2` directly in event history.
- `plan_route_v2` calls `plan_region_child` per region and invokes `check_airspace` with `RetryPolicy(max_number_of_attempts=3, first_retry_interval=timedelta(seconds=1), backoff_coefficient=2.0, max_retry_interval=timedelta(seconds=4))`.
- [planner.py](planner.py) stores `check_airspace` attempt counts in the Dapr state store via `DaprClient().get_state` / `save_state` keyed by workflow instance ID (`airspace-attempt/<instance_id>`), never in process memory.

## Run tests and locally

```sh
python -m unittest discover -v
```

Use a local Dapr runtime with `statestore` (or set `AIRSPACE_STATE_STORE=kvstore` on Diagrid Cloud) and fresh instance IDs:

```sh
python app.py --phase start-v1 --v1-instance route-v1-fresh --out evidence/oss
python app.py --phase ship-v2 --v1-instance route-v1-fresh --v2-instance route-v2-fresh --out evidence/oss
```

Built with an AI coding agent using the Dapr Python Workflow SDK, as permitted by the [challenge rules](https://github.com/diagrid-labs/advent-of-workflow/issues/16).
