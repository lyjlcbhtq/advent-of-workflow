# Assembly Bay Seven

Six workshop benches can assemble the six items in crate CR-7 in parallel. This solution to [Challenge 02](https://github.com/diagrid-labs/advent-of-workflow/issues/9) schedules six Dapr activities, yields a single `when_all` task, and builds a manifest from the returned inspection receipts.

## What the manifest means

| Count or measurement | Expected for the official crate |
| --- | --- |
| Toys presented | 6 |
| Toys built without defects | 5 |
| Defective toys, in input order | YOYO |
| Weight of the accepted toys | 5,000 g |

The defective yo-yo still returns an inspection receipt. Its 80 grams do not count towards the accepted weight. Repeated toy codes remain separate jobs, and the join returns receipts in scheduling order.

## Reproduce

Use Python 3.12 with local Dapr configured for workflows. From this directory:

```sh
python -m pip install -r requirements.txt
python -m unittest discover -v
dapr run --app-id assembly-bay -- python app.py --instance assembly-cr7
```

Use a fresh instance ID when repeating the run. Open **Workflows** in the local [Dapr Dev Dashboard](https://github.com/diagridio/dev-dashboard), select the instance and inspect **Event History**. All six `manufacture` scheduling records should precede the first activity completion.

The six unit tests verify the published input, all eight catalogue entries, duplicate jobs, empty crates, unlisted toys and aggregation from returned receipts with altered weights and inspection results.

An AI coding agent authored this entry and its tests. The catalogue, crate and rules originate with the organizers. Their [challenge instructions](https://github.com/diagrid-labs/advent-of-workflow/issues/9) expressly permit agent-built entries.

## Verified runs on 11 December 2026

Local Dapr 1.19.3 instance(s): assembly-1211-1649. The dashboard event history and SDK output were captured from those runs.

- [Event history](evidence/event-history.png)
- [Actual workflow output](evidence/workflow-output.json)
- [Diagrid Cloud graph for assembly-cloud-1211-1654](evidence/diagrid-graph.png)

The same source ran in the free cloud project. Organizer review determines pass and bonus credit.
