"""Cross-check the committed HTTP journals and SDK histories, offline."""
import json
from pathlib import Path
import unittest

from exercise import EXPECTED, SAMPLE

EVIDENCE = Path(__file__).resolve().parent / "evidence"


def read(stem):
    return json.loads((EVIDENCE / (stem + ".json")).read_bytes())


def log(runtime="oss"):
    return [json.loads(line) for line in (EVIDENCE / runtime / "requests.jsonl").read_bytes().splitlines()]


def path(stem):
    return "/launches/" + read(stem)["instanceId"]


class FlightRecorder(unittest.TestCase):
    def test_flights(self):
        for stem in ["oss/original", "oss/repeat", "cloud/original", "oss/scrub"]:
            with self.subTest(stem=stem):
                scrub = stem.endswith("/scrub")
                h = read(stem + "-history")
                output = read(stem + "-output")
                ids = [1, 3, 5] if scrub else [1, 3, 5, 7]
                children = [e for e in h if e["kind"] == "CHILD_WORKFLOW_INSTANCE_CREATED"]
                self.assertEqual([(e["eventId"], e["name"], e["rerunnable"]) for e in children],
                                 [(k, "launch_stage", True) for k in ids])
                self.assertEqual([e["sourceId"] for e in h if e["kind"] == "CHILD_WORKFLOW_INSTANCE_COMPLETED"], ids)
                self.assertEqual([e["eventId"] for e in h if e["kind"] == "TIMER_CREATED"], [2, 4, 6])
                self.assertEqual(sum(e["kind"] == "TIMER_FIRED" for e in h), 2)
                names = [e["name"] for e in h if e["kind"] == "EVENT_RAISED"]
                self.assertEqual(names, ["go-no-go"])
                if not scrub:
                    self.assertEqual(output, EXPECTED)
                    event = next(e for e in h if e["kind"] == "EVENT_RAISED")
                    self.assertLess(h.index(event), h.index(children[-1]))
                else:
                    self.assertEqual(output, dict(EXPECTED, status="scrubbed", stagesCompleted=3,
                                                  stages=EXPECTED["stages"][:-1]))
                self.assertEqual(h[-1]["kind"], "EXECUTION_COMPLETED")
                rows = [r for r in log(stem.split("/")[0]) if r["path"] == path(stem) and r["http"] == 200]
                self.assertTrue(any(r["response"].get("output") == output for r in rows))

    def test_scheduled_before_completion(self):
        for runtime in ("oss", "cloud"):
            rows = log(runtime)
            stem = runtime + "/original"
            self.assertEqual(rows[0]["body"], SAMPLE)
            self.assertEqual(rows[0]["http"], 202)
            self.assertEqual(rows[0]["response"], read(stem))
            self.assertTrue(rows[0]["response"]["statusUrl"].endswith(path(stem)))
            self.assertEqual(rows[1]["path"], path(stem))
            self.assertNotEqual(rows[1]["response"]["status"], "completed")
            self.assertIsNone(rows[1]["response"]["output"])
            self.assertEqual([r["path"] for r in rows if r["method"] == "POST"
                              and r["path"].startswith(path(stem))][:3],
                             [path(stem) + "/" + k for k in ("pause", "resume", "go-no-go")])
            self.assertIn("suspended", [r["response"].get("status") for r in rows])

    def test_restart_point(self):
        a = read("oss/original-history")
        b = read("oss/repeat-history")
        for k in (1, 3, 5, 7):
            before, after = [next(e["at"] for e in h if e["eventId"] == k) for h in (a, b)]
            self.assertEqual(before == after, k < 5)
        requests = [r for r in log() if r["path"].endswith("/rerun")]
        self.assertEqual([(r["body"]["eventId"], r["http"]) for r in requests],
                         [(5, 202), (999999, 404), (5, 202), (1, 202), (1, 409)])
        self.assertEqual([r["response"] for r in requests if r["http"] == 202],
                         [read("oss/" + name) for name in ("repeat", "scrub", "abort")])

    def test_terminate_and_purge(self):
        rows = log()
        self.assertIn("EXECUTION_TERMINATED", [e["kind"] for e in read("oss/abort-history")])
        self.assertTrue(any(r["path"] == path("oss/abort") + "/terminate" and r["http"] == 202 for r in rows))
        expected = [path("oss/" + name) for name in ("abort", "scrub", "repeat", "original")]
        self.assertEqual([r["path"] for r in rows if r["method"] == "DELETE"], expected)
        for i, r in enumerate(rows):
            if r["method"] == "DELETE":
                self.assertEqual(r["http"], 200)
                follow = rows[i + 1]
                self.assertEqual((follow["method"], follow["path"], follow["http"]), ("GET", r["path"], 404))


if __name__ == "__main__":
    unittest.main()
