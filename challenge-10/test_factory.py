"""Unit tests for Challenge 10: arithmetic, fan-out/fan-in, state retries, and Dapr config."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import app
from factory import (
    AssemblyLineFault,
    TOY_WEIGHTS,
    assemble_toy,
    attempt_state_key,
    summarize_batch,
    summarize_crate,
)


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
        self.calls = []

    def call_activity(self, fn, input=None, retry_policy=None):
        token = ("activity", fn.__name__, input, retry_policy)
        self.calls.append(token)
        return token

    def call_child_workflow(self, fn, input=None):
        token = ("child", fn.__name__, input)
        self.calls.append(token)
        return token


class DeckFourTests(TestCase):
    def test_sample_input_arithmetic_and_order(self):
        sample = json.loads(Path(__file__).with_name("input.json").read_text(encoding="utf-8"))
        crate_results = [
            summarize_crate(
                c["crateId"],
                [{"toy": t, "weightGrams": TOY_WEIGHTS[t]} for t in c["toys"]],
            )
            for c in sample["crates"]
        ]
        batch = summarize_batch(sample["batchId"], crate_results)
        self.assertEqual(batch["batchId"], "BATCH-19")
        self.assertEqual(
            batch["crates"],
            [
                {"crateId": "C1", "itemCount": 4, "weightGrams": 4050},
                {"crateId": "C2", "itemCount": 4, "weightGrams": 2350},
                {"crateId": "C3", "itemCount": 4, "weightGrams": 4200},
            ],
        )
        self.assertEqual(batch["totalItems"], 12)
        self.assertEqual(batch["totalWeightGrams"], 10600)

    def test_robot_fails_once_per_child_instance_in_state_store(self):
        backing = {}
        store = StoreFixture(backing)
        # Crate 1 ROBOT fails attempt 1 and succeeds on attempt 2.
        with self.assertRaises(AssemblyLineFault):
            assemble_toy(store, "child-c1", "ROBOT")
        self.assertEqual(json.loads(backing[attempt_state_key("child-c1", "ROBOT")]), 1)
        self.assertEqual(
            assemble_toy(store, "child-c1", "ROBOT"),
            {"toy": "ROBOT", "weightGrams": 2100},
        )
        self.assertEqual(json.loads(backing[attempt_state_key("child-c1", "ROBOT")]), 2)

        # Crate 3 ROBOT uses its own child instance ID so it also fails once independently.
        with self.assertRaises(AssemblyLineFault):
            assemble_toy(store, "child-c3", "ROBOT")
        self.assertEqual(
            assemble_toy(store, "child-c3", "ROBOT"),
            {"toy": "ROBOT", "weightGrams": 2100},
        )

        # Non-ROBOT toys succeed on attempt 1.
        self.assertEqual(
            assemble_toy(store, "child-c1", "TRAIN"),
            {"toy": "TRAIN", "weightGrams": 1200},
        )

    def test_crate_child_fans_out_all_activities_before_single_when_all(self):
        ctx = FakeWorkflowContext("child-c1")
        crate = {"crateId": "C1", "toys": ["TRAIN", "DOLL", "KITE", "ROBOT"]}
        with patch.object(app, "when_all", side_effect=lambda tasks: ("when_all", list(tasks))):
            gen = app.assemble_crate(ctx, crate)
            yielded = next(gen)
            self.assertEqual(yielded[0], "when_all")
            self.assertEqual(len(yielded[1]), 4)
            self.assertEqual(len(ctx.calls), 4)
            for toy, call in zip(crate["toys"], ctx.calls):
                kind, name, payload, policy = call
                self.assertEqual((kind, name), ("activity", "assemble"))
                self.assertEqual(payload, {"toy": toy, "crateInstanceId": "child-c1"})
                self.assertIs(policy, app.ASSEMBLE_RETRY_POLICY)
                self.assertGreaterEqual(policy.max_number_of_attempts, 2)
            with self.assertRaises(StopIteration) as done:
                gen.send([{"toy": t, "weightGrams": TOY_WEIGHTS[t]} for t in crate["toys"]])
            self.assertEqual(
                done.exception.value,
                {"crateId": "C1", "itemCount": 4, "weightGrams": 4050},
            )

    def test_parent_fans_out_all_crate_children_and_preserves_order(self):
        sample = json.loads(Path(__file__).with_name("input.json").read_text(encoding="utf-8"))
        ctx = FakeWorkflowContext("parent-1")
        with patch.object(app, "when_all", side_effect=lambda tasks: ("when_all", list(tasks))):
            gen = app.assemble_batch(ctx, sample)
            yielded = next(gen)
            self.assertEqual(yielded[0], "when_all")
            self.assertEqual(len(yielded[1]), 3)
            self.assertEqual([c[1] for c in ctx.calls], ["assemble_crate"] * 3)
            with self.assertRaises(StopIteration) as done:
                gen.send(
                    [
                        {"crateId": "C1", "itemCount": 4, "weightGrams": 4050},
                        {"crateId": "C2", "itemCount": 4, "weightGrams": 2350},
                        {"crateId": "C3", "itemCount": 4, "weightGrams": 4200},
                    ]
                )
            self.assertEqual(done.exception.value["totalWeightGrams"], 10600)
            self.assertEqual([c["crateId"] for c in done.exception.value["crates"]], ["C1", "C2", "C3"])

    def test_dapr_configuration_limits_assemble_to_three(self):
        cfg_text = (Path(__file__).with_name("config") / "config.yaml").read_text(encoding="utf-8")
        self.assertIn("kind: Configuration", cfg_text)
        self.assertIn("activityConcurrencyLimits:", cfg_text)
        self.assertIn("name: assemble", cfg_text)
        self.assertIn("maxConcurrent: 3", cfg_text)
