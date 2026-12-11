import json
import unittest
from pathlib import Path
from assembly import build_toy, manifest


class AssemblyTests(unittest.TestCase):
    def test_official_crate(self):
        crate = json.loads(Path(__file__).with_name("input.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(manifest(crate["crateId"], [build_toy(code) for code in crate["toys"]]), {
            "crateId": "CR-7", "totalToys": 6, "builtToys": 5,
            "defectiveToys": ["YOYO"], "totalWeightGrams": 5000,
        })

    def test_all_catalogue_items_and_one_defect(self):
        expected = {"TRAIN": 1200, "DOLL": 450, "KITE": 300, "ROBOT": 2100,
                    "DRUM": 950, "BLOCKS": 600, "PUZZLE": 350, "YOYO": 80}
        for code, grams in expected.items():
            with self.subTest(code=code):
                self.assertEqual(build_toy(code), {"toy":code, "weightGrams":grams, "defective":code=="YOYO"})

    def test_empty_crate(self):
        self.assertEqual(manifest("E", []), {"crateId":"E", "totalToys":0, "builtToys":0,
                                             "defectiveToys":[], "totalWeightGrams":0})

    def test_duplicate_toys_have_distinct_receipts(self):
        receipts = [build_toy(x) for x in ["YOYO","TRAIN","YOYO","TRAIN"]]
        result = manifest("D", receipts)
        self.assertEqual(result["defectiveToys"], ["YOYO","YOYO"])
        self.assertEqual((result["totalToys"],result["builtToys"],result["totalWeightGrams"]), (4,2,2400))

    def test_manifest_uses_returned_weights_and_status(self):
        # Simulated station readings deliberately differ from the catalogue.
        receipts = [
            {"toy": "KITE", "weightGrams": 310, "defective": True},
            {"toy": "TRAIN", "weightGrams": 1211, "defective": False},
            {"toy": "DOLL", "weightGrams": 439, "defective": True},
        ]
        result = manifest("R", receipts)
        self.assertEqual(result["totalWeightGrams"], 1211)
        self.assertEqual(result["defectiveToys"], ["KITE","DOLL"])

    def test_unknown_code_is_an_inspection_result(self):
        unknown = build_toy("SLED")
        self.assertEqual(unknown["reason"], "unknown-code")
        self.assertIsNone(unknown["weightGrams"])
        self.assertEqual(manifest("X",[unknown])["totalWeightGrams"],0)


if __name__ == "__main__":
    unittest.main()
