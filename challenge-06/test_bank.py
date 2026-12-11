import json
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from bank import Flicker, measure, report, tube_key


class StoreFixture:
    """Test double shares its backing object across client lifetimes."""
    def __init__(self, data):
        self.data = data

    def get_state(self, store_name, key):
        assert store_name == "statestore"
        return SimpleNamespace(data=self.data.get(key, b""))

    def save_state(self, store_name, key, value):
        assert store_name == "statestore"
        self.data[key] = value.encode()


class TubeBankTests(TestCase):
    def test_failure_is_saved_before_exception(self):
        backing = {}
        with self.assertRaises(Flicker):
            measure(StoreFixture(backing), "one", {"tubeId":"T1","failFirst":1})
        self.assertEqual(json.loads(backing[tube_key("one","T1")]), 1)
        self.assertEqual(measure(StoreFixture(backing), "one", {"tubeId":"T1","failFirst":1})["attempts"], 2)

    def test_instances_and_tubes_are_separate(self):
        self.assertNotEqual(tube_key("a/b","c"),tube_key("a","b/c"))
        backing={}
        for instance,tube in [("A","T1"),("B","T1"),("A","T2")]:
            self.assertEqual(measure(StoreFixture(backing),instance,{"tubeId":tube,"failFirst":0})["attempts"],1)

    def test_sample_arithmetic_and_order(self):
        src=json.loads(Path(__file__).with_name("input.json").read_text())
        observations=[{"tubeId":t["tubeId"],"attempts":t["failFirst"]+1} for t in src["tubes"]]
        result=report(src["bankId"],observations)
        self.assertEqual(result["totalAttempts"],11)
        self.assertEqual(result["wornCount"],3)
        self.assertEqual(result["worn"],["T1","T3","T5"])
        self.assertEqual(result["tubes"],observations)

    def test_no_wear(self):
        result=report("new",[{"tubeId":"a","attempts":1}])
        self.assertEqual((result["wornCount"],result["totalAttempts"]),(0,1))
