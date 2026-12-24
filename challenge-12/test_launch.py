"""Unit tests for Challenge 12: Christmas Eve Launch."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import hangar
import station
from launch import build_district_manifest, compute_fuel, compute_sleigh_loads, summarize_launch


class FakeTask:
    def __init__(self, kind, payload, result=None):
        self.kind = kind
        self.payload = payload
        self._result = result

    def get_result(self):
        return self._result


class FakeWorkflowContext:
    def __init__(self, instance_id="xmas-eve-unit"):
        self.instance_id = instance_id
        self.child_calls = []
        self.activity_calls = []
        self.events_waited = []
        self.timers = []

    def call_child_workflow(self, workflow, *, input=None):
        call = {"workflow": workflow, "input": input}
        self.child_calls.append(call)
        return FakeTask("child", call)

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


class Challenge12Tests(unittest.TestCase):
    def test_answer_key_math(self):
        payload = json.loads(Path(__file__).with_name("input.json").read_text(encoding="utf-8"))
        plans = []
        for d in payload["districts"]:
            loads = compute_sleigh_loads(d["households"])
            plans.append(build_district_manifest(d["district"], d["households"], loads))
        self.assertEqual([p["sleighLoads"] for p in plans], [3, 2, 5])
        self.assertEqual(
            [p["manifestId"] for p in plans],
            ["MAN-north-ridge", "MAN-glacier-bay", "MAN-aurora-flats"],
        )
        total_loads = sum(p["sleighLoads"] for p in plans)
        self.assertEqual(total_loads, 10)
        fuel = compute_fuel(total_loads)
        self.assertEqual(fuel, {"fuelKg": 900, "fueledBy": "hangar"})
        summary = summarize_launch("XMAS-EVE-26", plans, fuel, "go")
        self.assertEqual(summary["status"], "launched")
        self.assertEqual(summary["totalSleighLoads"], 10)
        self.assertEqual(summary["fuelKg"], 900)
        self.assertEqual(summary["fueledBy"], "hangar")

    def test_child_workflow_chains_loads_and_manifest(self):
        ctx = FakeWorkflowContext("child-1")
        gen = station.plan_district(ctx, {"district": "glacier-bay", "households": 75})
        t1 = next(gen)
        self.assertEqual(t1.payload["activity"], station.calculate_loads)
        t2 = gen.send({"district": "glacier-bay", "households": 75, "sleighLoads": 2})
        self.assertEqual(t2.payload["activity"], station.build_manifest)
        with self.assertRaises(StopIteration) as done:
            gen.send(
                {
                    "district": "glacier-bay",
                    "households": 75,
                    "sleighLoads": 2,
                    "manifestId": "MAN-glacier-bay",
                }
            )
        self.assertEqual(done.exception.value["manifestId"], "MAN-glacier-bay")

    def test_parent_workflow_composes_all_patterns_and_cross_app_fuel(self):
        payload = json.loads(Path(__file__).with_name("input.json").read_text(encoding="utf-8"))
        plans = [
            {"district": "north-ridge", "households": 120, "sleighLoads": 3, "manifestId": "MAN-north-ridge"},
            {"district": "glacier-bay", "households": 75, "sleighLoads": 2, "manifestId": "MAN-glacier-bay"},
            {"district": "aurora-flats", "households": 210, "sleighLoads": 5, "manifestId": "MAN-aurora-flats"},
        ]
        with (
            patch.object(station, "when_all", side_effect=lambda tasks: ("when_all", tasks)),
            patch.object(station, "when_any", side_effect=lambda tasks: ("when_any", tasks)),
        ):
            # Path 1: flight director sends go
            ctx = FakeWorkflowContext("xmas-go")
            gen = station.christmas_eve_launch(ctx, payload)
            fanout = next(gen)
            self.assertEqual(fanout[0], "when_all")
            self.assertEqual(len(ctx.child_calls), 3)
            self.assertTrue(all(c["workflow"] is station.plan_district for c in ctx.child_calls))

            fuel_task = gen.send(plans)
            self.assertEqual(fuel_task.payload["activity"], "fuel-sleigh")
            self.assertEqual(fuel_task.payload["app_id"], "hangar")
            self.assertIsNotNone(fuel_task.payload["retry_policy"])
            self.assertEqual(fuel_task.payload["input"]["totalSleighLoads"], 10)

            race = gen.send({"fuelKg": 900, "fueledBy": "hangar"})
            self.assertEqual(race[0], "when_any")
            ev = ctx.events_waited[0]
            ev._result = {"decision": "go"}
            with self.assertRaises(StopIteration) as done:
                gen.send(ev)
            self.assertEqual(done.exception.value["status"], "launched")
            self.assertEqual(done.exception.value["totalSleighLoads"], 10)
            self.assertEqual(done.exception.value["fuelKg"], 900)
            self.assertEqual(done.exception.value["fueledBy"], "hangar")

            # Path 2: durable hold timer expires
            ctx2 = FakeWorkflowContext("xmas-timeout")
            gen2 = station.christmas_eve_launch(ctx2, payload)
            next(gen2)
            gen2.send(plans)
            gen2.send({"fuelKg": 900, "fueledBy": "hangar"})
            with self.assertRaises(StopIteration) as done2:
                gen2.send(ctx2.timers[0])
            self.assertEqual(done2.exception.value["status"], "hold-expired")

    def test_app_separation_station_vs_hangar(self):
        station_src = Path(station.__file__).read_text(encoding="utf-8")
        hangar_src = Path(hangar.__file__).read_text(encoding="utf-8")
        self.assertNotIn("register_activity(fuel_sleigh", station_src)
        self.assertNotIn('name="fuel-sleigh"', station_src)
        self.assertIn('ctx.call_activity(\n        "fuel-sleigh"', station_src)
        self.assertNotIn("register_workflow", hangar_src)
        self.assertIn('register_activity(fuel_sleigh, name="fuel-sleigh")', hangar_src)


if __name__ == "__main__":
    unittest.main()
