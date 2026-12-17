"""Unit tests for Challenge 09 route planning, state-backed airspace retries, and side-by-side versions."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase

from planner import (
    AirspaceUnavailable,
    REGION_LEGS,
    airspace_key,
    plan_region_legs,
    probe_airspace,
    summarize_v1,
    summarize_v2,
)
import app


class StoreFixture:
    def __init__(self, backing, expected_store="statestore"):
        self.backing = backing
        self.expected_store = expected_store

    def get_state(self, store_name, key):
        assert store_name == self.expected_store
        return SimpleNamespace(data=self.backing.get(key, b""))

    def save_state(self, store_name, key, value):
        assert store_name == self.expected_store
        self.backing[key] = value.encode("utf-8")


class FakeWorkflowContext:
    def __init__(self, instance_id):
        self.instance_id = instance_id
        self.statuses = []
        self.calls = []

    def set_custom_status(self, status):
        self.statuses.append(status)

    def wait_for_external_event(self, name):
        self.calls.append(("event", name))
        return ("event", name)

    def call_activity(self, fn, input=None, retry_policy=None):
        self.calls.append(("activity", fn.__name__, input, retry_policy))
        return ("activity", fn.__name__, input, retry_policy)

    def call_child_workflow(self, fn, input=None):
        self.calls.append(("child", fn.__name__, input))
        return ("child", fn.__name__, input)


def drive_workflow(gen, send_values):
    it = iter(send_values)
    step = next(gen)
    while True:
        try:
            step = gen.send(next(it))
        except StopIteration as done:
            return done.value


class RoutePlannerTests(TestCase):
    def test_sample_input_arithmetic(self):
        sample = json.loads(Path(__file__).with_name("input.json").read_text(encoding="utf-8"))
        planned = [plan_region_legs(r) for r in sample["regions"]]
        self.assertEqual(planned, [{"region": "north", "legs": 4}, {"region": "east", "legs": 3}])
        v1 = summarize_v1(sample["routeId"], planned)
        v2 = summarize_v2(sample["routeId"], planned, "clear")
        self.assertEqual(v1["version"], "v1")
        self.assertEqual(v1["totalLegs"], 7)
        self.assertEqual(v2["version"], "v2")
        self.assertEqual(v2["airspace"], "clear")
        self.assertEqual(v2["totalLegs"], 7)

    def test_all_four_regions_and_unknown_rejected(self):
        for region, legs in REGION_LEGS.items():
            self.assertEqual(plan_region_legs(region), {"region": region, "legs": legs})
        with self.assertRaises(ValueError):
            plan_region_legs("center")

    def test_airspace_persists_attempt_and_clears_on_second_try(self):
        backing = {}
        with self.assertRaises(AirspaceUnavailable):
            probe_airspace(StoreFixture(backing), "route-v2-a")
        # Attempt 1 must be persisted even after raising so restart/retry sees attempt 2.
        self.assertEqual(json.loads(backing[airspace_key("route-v2-a")]), 1)
        self.assertEqual(probe_airspace(StoreFixture(backing), "route-v2-a"), "clear")
        self.assertEqual(json.loads(backing[airspace_key("route-v2-a")]), 2)

    def test_airspace_keys_are_isolated_per_instance(self):
        backing = {}
        with self.assertRaises(AirspaceUnavailable):
            probe_airspace(StoreFixture(backing), "inst-1")
        with self.assertRaises(AirspaceUnavailable):
            probe_airspace(StoreFixture(backing), "inst-2")
        self.assertEqual(probe_airspace(StoreFixture(backing), "inst-1"), "clear")
        self.assertEqual(probe_airspace(StoreFixture(backing), "inst-2"), "clear")

    def test_v1_uses_activities_only_without_children_or_airspace(self):
        sample = json.loads(Path(__file__).with_name("input.json").read_text(encoding="utf-8"))
        ctx = FakeWorkflowContext("v1-test")
        result = drive_workflow(
            app.plan_route_v1(ctx, sample),
            [None, {"region": "north", "legs": 4}, {"region": "east", "legs": 3}],
        )
        self.assertEqual(result["version"], "v1")
        self.assertEqual(result["totalLegs"], 7)
        self.assertEqual(ctx.calls[0], ("event", "dispatch"))
        self.assertEqual([c[0] for c in ctx.calls[1:]], ["activity", "activity"])
        self.assertEqual([c[1] for c in ctx.calls[1:]], ["plan_region", "plan_region"])

    def test_v2_uses_child_workflows_and_retry_policy_for_airspace(self):
        sample = json.loads(Path(__file__).with_name("input.json").read_text(encoding="utf-8"))
        ctx = FakeWorkflowContext("v2-test")
        result = drive_workflow(
            app.plan_route_v2(ctx, sample),
            [None, {"region": "north", "legs": 4}, {"region": "east", "legs": 3}, "clear"],
        )
        self.assertEqual(result["version"], "v2")
        self.assertEqual(result["airspace"], "clear")
        self.assertEqual(result["totalLegs"], 7)
        self.assertEqual(ctx.calls[0], ("event", "dispatch"))
        self.assertEqual(ctx.calls[1], ("child", "plan_region_child", "north"))
        self.assertEqual(ctx.calls[2], ("child", "plan_region_child", "east"))
        kind, name, payload, policy = ctx.calls[3]
        self.assertEqual((kind, name), ("activity", "check_airspace"))
        self.assertEqual(payload, {"instanceId": "v2-test", "routeId": "R-9"})
        self.assertIs(policy, app.AIRSPACE_RETRY_POLICY)
        self.assertGreaterEqual(policy.max_number_of_attempts, 2)

    def test_child_workflow_calls_plan_region_activity(self):
        ctx = FakeWorkflowContext("child-test")
        res = drive_workflow(app.plan_region_child(ctx, "south"), [{"region": "south", "legs": 5}])
        self.assertEqual(res, {"region": "south", "legs": 5})
        self.assertEqual(ctx.calls, [("activity", "plan_region", "south", None)])
