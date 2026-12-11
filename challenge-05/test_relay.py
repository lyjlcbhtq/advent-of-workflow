import json
from pathlib import Path
import unittest

from relay import allocate, assemble_plan, read_roster, seal


class DistrictTests(unittest.TestCase):
    def test_capacity_boundaries(self):
        for size, expected in [(0, 0), (1, 1), (49, 1), (50, 1), (51, 2), (10**18, 2*10**16)]:
            with self.subTest(households=size):
                self.assertEqual(allocate({"households": size})["sleighLoads"], expected)

    def test_roster_rejects_invalid_counts(self):
        for size in [-1, 0.5, True, "50"]:
            with self.subTest(size=size), self.assertRaises(ValueError):
                read_roster({"district": "a", "households": size})

    def test_blank_name(self):
        with self.assertRaises(ValueError):
            read_roster({"district": "  ", "households": 1})

    def test_published_input(self):
        source = json.loads(Path(__file__).with_name("input.json").read_text())
        manifests = [seal(allocate(read_roster(d))) for d in source["districts"]]
        plan = assemble_plan(source["planId"], manifests)
        self.assertEqual([row["manifestId"] for row in plan["districts"]],
                         ["MAN-north-ridge", "MAN-glacier-bay", "MAN-aurora-flats"])
        self.assertEqual([row["sleighLoads"] for row in plan["districts"]], [3, 2, 5])
        self.assertEqual((plan["totalHouseholds"], plan["totalSleighLoads"]), (405, 10))

    def test_station_uses_completed_manifest_values(self):
        manifest = {"district": "z", "households": 101, "sleighLoads": 7, "manifestId": "MAN-z"}
        self.assertEqual(assemble_plan("P", [manifest])["totalSleighLoads"], 7)

    def test_empty_plan(self):
        self.assertEqual(assemble_plan("P", []),
                         {"planId": "P", "districts": [], "totalHouseholds": 0, "totalSleighLoads": 0})


if __name__ == "__main__":
    unittest.main()
