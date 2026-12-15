"""Unit checks plus replay-independent checks of the saved Dapr evidence."""
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace as Item
from unittest.mock import Mock
import json
import unittest

from app import Control, RequestError, WorkflowStatus as W, launch_sequence, launch_stage, validate_mission
from exercise import EXPECTED, SAMPLE

DIR = Path(__file__).with_name("evidence")


def load(name):
    return json.loads((DIR / name).read_bytes())


def state(status, phase=None):
    return Item(runtime_status=status, serialized_custom_status=phase, serialized_output=None,
                instance_id="advent8-test", name="launch_sequence")


def drive(decision, data=SAMPLE):
    events = []
    class Context:
        def set_custom_status(self, value):
            pass

        def call_child_workflow(self, fn, *, input):
            if fn is not launch_stage:
                raise AssertionError("Wrong child function")
            return "child", input

        def create_timer(self, delay):
            return "hold", delay

        def wait_for_external_event(self, name):
            return "wait", name

    task = launch_sequence(Context(), data)
    reply = None
    try:
        while True:
            kind, arg = task.send(reply)
            events.append((kind, arg))
            if kind == "child":
                reply = launch_stage(None, arg)
            elif kind == "hold":
                reply = None
            else:
                reply = decision
    except StopIteration as done:
        return events, done.value


class SequenceTests(unittest.TestCase):
    def test_exact_sequence(self):
        events, output = drive({"decision": "go"})
        hold = ("hold", timedelta(seconds=30))
        self.assertEqual(events, [("child", "fuel"), hold, ("child", "align-gyros"),
                                  hold, ("child", "warm-engines"), ("wait", "go-no-go"),
                                  ("child", "ignite")])
        self.assertEqual(output, EXPECTED)

    def test_no_go_omits_final_child(self):
        for value in ({"decision": "no-go"}, {}, None):
            events, output = drive(value)
            self.assertEqual(output["status"], "scrubbed")
            self.assertEqual(output["stagesCompleted"], 3)
            self.assertNotIn(("child", "ignite"), events)

    def test_one_stage(self):
        events, out = drive({"decision": "go"}, dict(SAMPLE, stages=["test"]))
        self.assertEqual(out["stagesCompleted"], 2)
        self.assertEqual(len(events), 3)

    def test_reject_unusable_missions(self):
        for change in (dict(stages=[]), dict(stages=["ignite"]), dict(stages=[""]),
                       dict(holdSeconds=True), dict(holdSeconds=-1), dict(missionId="x/y"),
                       dict(unexpected=1)):
            with self.subTest(change=change), self.assertRaises(RequestError):
                validate_mission(dict(SAMPLE, **change))


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.get_workflow_state.return_value = state(W.RUNNING)
        self.api = Control(self.client, 16808)
        self.path = "/launches/advent8-test"

    def bad(self, code, method, path, body=None):
        with self.assertRaises(RequestError) as problem:
            self.api.dispatch(method, path, {} if body is None else body)
        self.assertEqual(problem.exception.code, code)

    def test_async_start(self):
        self.client.schedule_new_workflow.return_value = "advent8-test"
        code, out = self.api.dispatch("POST", "/launches", SAMPLE)
        self.assertEqual(code, 202)
        self.assertEqual(out["statusUrl"], "http://127.0.0.1:16808" + self.path)
        self.assertEqual([action[0] for action in self.client.method_calls], ["schedule_new_workflow"])

    def test_guards(self):
        self.bad(409, "POST", self.path + "/go-no-go", {"decision": "go"})
        self.bad(400, "POST", self.path + "/go-no-go", {"decision": "GO"})
        self.bad(409, "POST", self.path + "/rerun", {"eventId": 5})
        self.bad(409, "DELETE", self.path)
        self.bad(409, "POST", self.path + "/resume")
        self.client.raise_workflow_event.assert_not_called()
        self.client.purge_workflow.assert_not_called()

    def test_namespace(self):
        self.bad(400, "DELETE", "/launches/elsewhere")
        self.client.get_workflow_state.assert_not_called()
        self.client.get_workflow_state.return_value = None
        self.bad(404, "GET", self.path)

    def test_ignore_display_index_and_nonrestartable_events(self):
        self.client.get_workflow_state.return_value = state(W.COMPLETED)
        self.client.get_workflow_history.return_value = [
            Item(event_id=11, is_rerunnable=False), Item(event_id=27, is_rerunnable=True)]
        self.client.rerun_workflow_from_event.return_value = "advent8-r-fresh"
        for invalid in (0, 1, 11, 800):
            self.bad(404, "POST", self.path + "/rerun", {"eventId": invalid})
        self.bad(400, "POST", self.path + "/rerun", {"eventId": True})
        self.client.rerun_workflow_from_event.assert_not_called()
        result = self.api.dispatch("POST", self.path + "/rerun", {"eventId": 27})
        self.assertEqual(result[0], 202)
        self.assertEqual(result[1]["instanceId"], "advent8-r-fresh")
        self.assertEqual(self.client.rerun_workflow_from_event.call_args.args, ("advent8-test", 27))


class EvidenceTests(unittest.TestCase):
    def check_go(self, stem):
        self.assertEqual(load(stem + "-output.json"), EXPECTED)
        records = load(stem + "-history.json")
        names = [e["kind"] for e in records]
        self.assertEqual(names.count("TIMER_FIRED"), 2)
        self.assertEqual([e["eventId"] for e in records if e["kind"] == "CHILD_WORKFLOW_INSTANCE_CREATED"
                          and e["name"] == "launch_stage"], [1, 3, 5, 7])
        self.assertEqual([e["sourceId"] for e in records if e["kind"] == "CHILD_WORKFLOW_INSTANCE_COMPLETED"],
                         [1, 3, 5, 7])
        self.assertEqual([e["name"] for e in records if e["kind"] == "EVENT_RAISED"], ["go-no-go"])
        self.assertEqual(names[-1], "EXECUTION_COMPLETED")
        return records

    def test_real_stages(self):
        for name in ("oss/original", "oss/repeat", "cloud/original"):
            with self.subTest(name=name):
                rows = self.check_go(name)
                ids = [r["kind"] for r in rows]
                self.assertLess(ids.index("EXECUTION_SUSPENDED"), ids.index("EXECUTION_RESUMED"))
                self.assertLess(ids.index("EXECUTION_RESUMED"), ids.index("TIMER_FIRED"))
                self.assertLess(ids.index("EVENT_RAISED"), next(i for i, r in enumerate(rows) if r["eventId"] == 7))
                self.assertNotIn("TASK_SCHEDULED", ids)

    def test_decision_and_termination_controls(self):
        scrub = load("oss/scrub-output.json")
        self.assertEqual((scrub["status"], scrub["stagesCompleted"]), ("scrubbed", 3))
        self.assertNotIn("ignite", [s["stage"] for s in scrub["stages"]])
        aborted = load("oss/abort-history.json")
        self.assertIn("EXECUTION_TERMINATED", [r["kind"] for r in aborted])

    def test_rerun_prefix(self):
        original = load("oss/original-history.json")
        repeated = load("oss/repeat-history.json")
        def markers(rows):
            return {e["eventId"]: e["at"] for e in rows if e["rerunnable"]}
        a, b = markers(original), markers(repeated)
        self.assertEqual([a[i] for i in range(1, 5)], [b[i] for i in range(1, 5)])
        self.assertNotEqual(a[7], b[7])
        self.assertNotEqual(load("oss/original.json"), load("oss/repeat.json"))

    def test_http_receipts(self):
        rows = [json.loads(line) for line in (DIR / "oss/requests.jsonl").read_bytes().splitlines()]
        self.assertEqual([rows[0]["method"], rows[0]["http"]], ["POST", 202])
        self.assertEqual(rows[0]["body"], SAMPLE)
        self.assertLess(rows[0]["elapsedMs"], 30000)
        self.assertEqual(rows[1]["method"], "GET")
        self.assertEqual([r["path"].split("/")[-1] for r in rows if r["method"] == "POST" and r["http"] == 202],
                         ["launches", "pause", "resume", "go-no-go", "rerun", "go-no-go",
                          "rerun", "go-no-go", "rerun", "terminate"])
        self.assertEqual([r["http"] for r in rows if r["path"].endswith("/rerun")], [202, 404, 202, 202, 409])
        self.assertEqual(next(r["body"] for r in rows if r["path"].endswith("/rerun")), {"eventId": 5})
        removed = []
        for i, r in enumerate(rows):
            if r["method"] != "DELETE":
                continue
            self.assertEqual(r["http"], 200)
            self.assertEqual((rows[i+1]["method"], rows[i+1]["path"], rows[i+1]["http"]),
                             ("GET", r["path"], 404))
            removed.append(r["response"]["purged"])
        self.assertEqual(removed, [load("oss/" + n + ".json")["instanceId"]
                                   for n in ("abort", "scrub", "repeat", "original")])

    def test_screenshots(self):
        for name in ("original", "repeat"):
            raw = (DIR / "oss" / (name + "-dashboard.jpg")).read_bytes()
            self.assertTrue(raw.startswith(b"\xff\xd8") and raw.endswith(b"\xff\xd9"))
            text = (DIR / "oss" / (name + "-events.txt")).read_text(encoding="utf-8")
            self.assertEqual(text.count("launch_stage"), 4)
            self.assertIn("ExecutionCompleted", text)
            self.assertIn(load("oss/" + name + ".json")["instanceId"] + ":0007", text)
        for n in ("graph", "instance", "graph-1", "graph-2", "graph-3", "graph-4"):
            self.assertGreater((DIR / "cloud" / (n + ".jpg")).stat().st_size, 10000)


if __name__ == "__main__":
    unittest.main()
