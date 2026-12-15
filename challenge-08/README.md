# Mission Control · day 8

A launch can last a minute, but the operator gets a handle in **47 ms**. That was the first HTTP response on the recorded Dapr OSS run. Open the [request journal](evidence/oss/requests.jsonl) to follow the flight from that response through the last 404.

For [the challenge input](https://github.com/diagrid-labs/advent-of-workflow/issues/15), the prediction is **3 + 1 = 4** completed children on `go` and **3** on `no-go`. The parent increments neither a timer counter nor a stage index to produce this number. It returns the length of its list of child receipts.

```mermaid
flowchart LR
  F["fuel"] --> H1(["30 s"]) --> A["align-gyros"] --> H2(["30 s"]) --> W["warm-engines"]
  W --> D{"go-no-go"}
  D -->|go| I["ignite"] --> L(["launched · 4"])
  D -->|no-go| S(["scrubbed · 3"])
```

Each rectangle runs the same `launch_stage` child workflow with a different input. [The parent](app.py) uses two durable holds. In the dashboard, timer 6 records the wait for an external event with **no timeout**. Only timers 2 and 4 fire.

## Inspect the recorded runs

| Run | Flight record | Result |
| --- | --- | --- |
| Local original | [Instance](evidence/oss/original-instance.jpg) · [28 events](evidence/oss/original-dashboard.jpg) · [SDK history](evidence/oss/original-history.json) | [launched · 4](evidence/oss/original-output.json) |
| Rerun from event 5 | [Instance](evidence/oss/repeat-instance.jpg) · [28 events](evidence/oss/repeat-dashboard.jpg) · [SDK history](evidence/oss/repeat-history.json) | [launched · 4](evidence/oss/repeat-output.json) |
| Alternate decision | [History](evidence/oss/scrub-history.json) | [scrubbed · 3](evidence/oss/scrub-output.json) |
| Termination drill | [History](evidence/oss/abort-history.json) | [terminated during the first hold](evidence/oss/requests.jsonl) |
| Diagrid | [Instance](evidence/cloud/instance.jpg) · [graph](evidence/cloud/graph.jpg) · [journal](evidence/cloud/requests.jsonl) · [history](evidence/cloud/original-history.json) | [launched · 4](evidence/cloud/original-output.json) |

The operator suspended the original during the first hold, observed `suspended`, resumed it and waited for `awaiting-go-no-go`. The first two child creation timestamps carry over to the rerun. Compare the two histories at event **5** (`warm-engines`) and **7** (`ignite`) to see the new timestamps. A fresh decision came through the API on the rerun. This explains why both histories show the original suspend and resume.

The full local dashboard captures below precede the purges. For more horizontal space, inspect the [original start](evidence/oss/original-first.jpg), [original finish](evidence/oss/original-last.jpg), [rerun start](evidence/oss/repeat-first.jpg) and [rerun finish](evidence/oss/repeat-last.jpg).

| Original | Rerun |
| --- | --- |
| ![Original Event History](evidence/oss/original-dashboard.jpg) | ![Rerun Event History](evidence/oss/repeat-dashboard.jpg) |

The Diagrid graph is wide. These overlapping views follow the [same graph](evidence/cloud/graph.jpg) from start to finish. A repeated node at a panel boundary is the same execution.

| First hold | Suspend and resume | Second hold | Decision and ignition |
| --- | --- | --- | --- |
| ![Start](evidence/cloud/graph-1.jpg) | ![Pause](evidence/cloud/graph-2.jpg) | ![Hold](evidence/cloud/graph-3.jpg) | ![Go](evidence/cloud/graph-4.jpg) |

## Run a fresh flight

Use an initialized Dapr installation with workflow support and the local Dev Dashboard. The recorded setup used Dapr runtime 1.19.3, SQLite for local state, the dashboard at `http://localhost:9090` and Python SDK 1.19.0. In a Python virtual environment, from this directory:

```sh
python -m pip install -r ../challenge-01/requirements.txt
python -m unittest discover -v
dapr run --app-id advent-station -- python app.py
```

Use another terminal in this directory. [The operator](exercise.py) uses HTTP only. Choose a fresh directory. Keep Python assertions enabled.

```sh
python exercise.py begin --out my-run
python exercise.py repeat --out my-run
python exercise.py drills --out my-run
```

Open Workflows in the Dev Dashboard. Match the IDs in `my-run/original.json` and `my-run/repeat.json`. Save the two Event History captures as `my-run/original-dashboard.jpg` and `my-run/repeat-dashboard.jpg`. Check the images before running the following optional, **destructive** step. The driver checks for both filenames, checks every recorded parent is terminal, purges those exact instances recursively and verifies each GET returns 404.

```sh
python exercise.py purge --out my-run
```

For the optional cloud path, select a Diagrid project and workflow-enabled app you control. We used the same code, a separate output folder and a separate port with an existing app:

```sh
diagrid dev run --project default --id advent-station --skip-managed-kv --skip-managed-pubsub -- python app.py --port 16809
# In the second terminal
python exercise.py begin --port 16809 --out cloud-run
```

## API map

The local HTTP service binds to `127.0.0.1:16808` by default. Use a local HTTP client, JSON for bodies and the returned status URL as `U`. The demo assumes one operator. Keep it on loopback.

| Request | Behavior |
| --- | --- |
| `POST /launches` with [input.json](input.json) | Schedule, return HTTP 202, `instanceId`, `statusUrl` and a Location header |
| `GET U` and `GET U/history` | Runtime state, progress and output, or a projection of SDK history with rerunnable flags |
| `POST U/pause` and `POST U/resume` | Suspend a running instance and resume a suspended instance |
| `POST U/go-no-go` | Accept `{"decision":"go"}` or `{"decision":"no-go"}` at the decision phase |
| `POST U/rerun` | For a finished instance, use the SDK's `rerun_workflow_from_event` with e.g. `{"eventId":5}`. Returns a new handle |
| `POST U/terminate` | Terminate an unfinished instance recursively |
| `DELETE U` | Purge a finished instance recursively |

Rerun takes a Dapr **event ID**. The SDK marks scheduled activities, created timers and created child workflows as possible restart points. The endpoint checks that flag on this instance. The live drills show a missing ID returning 404 and an unfinished branch returning 409. A dedicated fork allows the termination exercise without sacrificing either completed launch.

[API and workflow tests](test_mission.py) exercise behavior in isolation. [Four offline evidence tests](test_evidence.py) also cross-check the saved HTTP records, actual child completions, timestamps across the restart point, alternate decision, termination and purge. Run the latter with just the Python standard library using `python -m unittest test_evidence`.
