"""Unit tests for Challenge 11: The Second Workshop."""
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import southern_workshop
import station
from workshop import PaintBoothFault, attempt_state_key, check_quality, paint_toy, summarize_shipment


class FakeStateStore:
    def __init__(self):
        self.data = {}

    def get_state(self, store_name, key):
        raw = self.data.get((store_name, key), b"")
        return SimpleNamespace(data=raw)

    def save_state(self, store_name, key, value):
        self.data[(store_name, key)] = value.encode("utf-8")


class FakeTask:
    def __init__(self, kind, payload, result=None):
        self.kind = kind
        self.payload = payload
        self._result = result

    def get_result(self):
        return self._result


class FakeWorkflowContext:
    def __init__(self, instance_id="sh-21-unit"):
        self.instance_id = instance_id
        self.activity_calls = []
        self.events_waited = []
        self.timers = []

    def call_activity(self, activity, *, input=None, retry_policy=None, app_id=None):
        call = {
            "activity": activity,
            "input": input,
            "retry_policy": retry_policy,
            "app_id": app_id,
        }
        self.activity_calls.append(call)
        return FakeTask("activity", call)

    def wait_for_external_event(self, name):
        t = FakeTask("event", name)
        self.events_waited.append(t)
        return t

    def create_timer(self, duration):
        t = FakeTask("timer", duration)
        self.timers.append(t)
        return t


class Challenge11Tests(unittest.TestCase):
    def test_paint_toy_persists_attempts_and_retries_kite_once(self):
        store = FakeStateStore()
        train = paint_toy(store, "inst-1", "TRAIN", "red")
        doll = paint_toy(store, "inst-1", "DOLL", "red")
        self.assertEqual(train, {"toy": "TRAIN", "colour": "red", "paintedBy": "southern-workshop", "attempts": 1})
        self.assertEqual(doll, {"toy": "DOLL", "colour": "red", "paintedBy": "southern-workshop", "attempts": 1})

        with self.assertRaises(PaintBoothFault):
            paint_toy(store, "inst-1", "KITE", "red")

        # Persisted attempt count survives worker restart and passes on attempt 2.
        kite = paint_toy(store, "inst-1", "KITE", "red")
        self.assertEqual(kite, {"toy": "KITE", "colour": "red", "paintedBy": "southern-workshop", "attempts": 2})

        key = attempt_state_key("inst-1", "KITE")
        self.assertEqual(json.loads(store.get_state("statestore", key).data), 2)

        qc = check_quality([train, doll, kite], "red")
        self.assertEqual(qc, {"passed": True, "checkedBy": "southern-workshop"})

        summary = summarize_shipment("SH-21", "red", [train, doll, kite], "polar-express", qc)
        self.assertEqual(summary["paintAttempts"], 4)
        self.assertEqual(summary["carrier"], "polar-express")

    def test_station_workflow_uses_cross_app_calls_and_handles_event_and_timer(self):
        payload = json.loads((Path(__file__).with_name("input.json")).read_text(encoding="utf-8"))

        with (
            patch.object(station, "when_all", side_effect=lambda tasks: ("when_all", tasks)),
            patch.object(station, "when_any", side_effect=lambda tasks: ("when_any", tasks)),
        ):
            # Path 1: shipment-confirmed event arrives before timer.
            ctx = FakeWorkflowContext("sh-21-event")
            gen = station.process_shipment(ctx, payload)
            fanout = next(gen)
            self.assertEqual(fanout[0], "when_all")
            self.assertEqual(len(ctx.activity_calls), 3)
            for call in ctx.activity_calls:
                self.assertEqual(call["activity"], "paint")
                self.assertEqual(call["app_id"], "southern-workshop")
                self.assertIsNotNone(call["retry_policy"])

            painted = [
                {"toy": "TRAIN", "colour": "red", "paintedBy": "southern-workshop", "attempts": 1},
                {"toy": "DOLL", "colour": "red", "paintedBy": "southern-workshop", "attempts": 1},
                {"toy": "KITE", "colour": "red", "paintedBy": "southern-workshop", "attempts": 2},
            ]
            race = gen.send(painted)
            self.assertEqual(race[0], "when_any")
            confirm_task = ctx.events_waited[0]
            confirm_task._result = {"carrier": "polar-express"}
            qc_task = gen.send(confirm_task)
            self.assertEqual(qc_task.payload["activity"], "quality_check")
            self.assertEqual(qc_task.payload["app_id"], "southern-workshop")
            with self.assertRaises(StopIteration) as done:
                gen.send({"passed": True, "checkedBy": "southern-workshop"})
            self.assertEqual(done.exception.value["paintAttempts"], 4)
            self.assertEqual(done.exception.value["carrier"], "polar-express")
            self.assertTrue(done.exception.value["qualityCheck"]["passed"])

            # Path 2: durable timer wins -> unconfirmed carrier.
            ctx2 = FakeWorkflowContext("sh-21-timer")
            gen2 = station.process_shipment(ctx2, payload)
            next(gen2)
            gen2.send(painted)
            timer_task = ctx2.timers[0]
            gen2.send(timer_task)
            with self.assertRaises(StopIteration) as done2:
                gen2.send({"passed": True, "checkedBy": "southern-workshop"})
            self.assertEqual(done2.exception.value["carrier"], "unconfirmed")

    def test_app_separation_workflows_vs_activities(self):
        # Station registers only the workflow; southern-workshop registers only the activities.
        station_src = Path(station.__file__).read_text(encoding="utf-8")
        workshop_src = Path(southern_workshop.__file__).read_text(encoding="utf-8")
        self.assertNotIn("register_activity", station_src)
        self.assertIn("register_workflow(process_shipment)", station_src)
        self.assertNotIn("register_workflow", workshop_src)
        self.assertIn("register_activity(paint)", workshop_src)
        self.assertIn("register_activity(quality_check)", workshop_src)


if __name__ == "__main__":
    unittest.main()
