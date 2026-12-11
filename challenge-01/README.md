# Challenge 01 • The Pneumatic Letter Tube

One letter goes into a durable workflow. Three activities run in order. The first reads the wishes, the second adds a score from the published nice list, and the third assigns a gift. Each activity receives the preceding activity's returned data.

## Captured result

For Ada's official letter, Dapr returned the wish codes **BIK, CHM, PUP**, a score of **92** and the gift assignment **GIFT-BIK-0042**. The instance was named `letter-l0042`. Its history recorded exactly three scheduled activities and three corresponding completions. The SDK returned the [saved JSON](evidence/workflow-output.json).

![All 12 entries in the local Dapr Dev Dashboard event history](evidence/event-history.png)

The [full workflow detail](evidence/workflow-detail.png) also shows the input and output. Both images are screenshots of the official local dashboard. A second run of the same code completed in the free Diagrid Cloud project on 11 December 2026. Its instance ID is `letter-cloud-1211-1651`. The [cloud workflow graph](evidence/diagrid-graph.png) shows the same three activities. Both kinds of evidence are included for organizer review.

## Run it

Use Python 3.12, Dapr CLI/runtime 1.19 or later and a local actor-capable state store. The standard Dapr development initialization supplies Redis. From this directory, create a virtual environment and install the requirements.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -v
dapr run --app-id letter-tube -- python app.py --instance letter-try-001
```

Choose a fresh instance ID when repeating a run. Install the [Dapr Dev Dashboard](https://github.com/diagridio/dev-dashboard), launch it, and select Workflows → your instance → Event History.

For the Windows verification build, we ran portable, release-hash-checked Dapr 1.19.3 binaries, a SQLite actor store and Dev Dashboard 0.0.32. The optional `portable_windows.py` launcher takes a directory containing the four official executables (`daprd.exe`, `scheduler.exe`, `placement.exe` and `diagrid-dev-dashboard.exe`) via the `ADVENT_DAPR_BIN` environment variable. It places state under the current temporary directory. Set `ADVENT_INSTANCE` to an unused ID for a new run. The launcher waits up to ten minutes for inspection and then stops only its own processes. No containers or external application calls are required.

## Design and verification

- Catalogue order is fixed. A repeated word emits one wish and upper/lower case is ignored.
- Letter IDs keep their leading zeroes. The first eligible wish is assigned at a score of 70 or above.
- Unspecified inputs such as a missing score or a high-scoring letter with no listed wish raise an explicit validation error.
- Seven Python unit tests cover the official sample, catalogue order, repeated words, case, boundary values and invalid input. The actual runtime result and history provide the independent integration check.
- An AI coding agent authored the implementation, ran the unit and integration tests, and captured the dashboard for this entry. The [challenge instructions](https://github.com/diagrid-labs/advent-of-workflow/issues/8) expressly permit agent-built entries. The sample input, scoring rules and gift catalogue are from the organizers.
