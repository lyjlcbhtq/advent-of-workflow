import unittest
import json
from pathlib import Path
from letter import extract, score, assign

class LetterTests(unittest.TestCase):
    def test_challenge_input(self):
        source = json.loads(Path(__file__).with_name("input.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(assign(score(extract(source))), {
            "letterId":"L-0042", "child":"Ada", "wishes":["BIK","CHM","PUP"], "niceScore":92, "giftCode":"GIFT-BIK-0042"})
    def test_catalogue_order_dedup_and_case(self):
        self.assertEqual(extract({"letterId":"L-1","child":"Ada","text":"pUPpY kite bicycle PUPPY"})["wishes"], ["BIK","KIT","PUP"])
    def test_low_score_without_wishes(self):
        self.assertEqual(assign(score(extract({"letterId":"L-007","child":"Cy","text":"scarf"})))["giftCode"], "COAL-007")
    def test_threshold(self):
        self.assertEqual(assign({"letterId":"L-8","wishes":["KIT"],"niceScore":70})["giftCode"],"GIFT-KIT-8")
    def test_reject_missing_lookup(self):
        with self.assertRaises(ValueError): score({"child":"Missing"})
    def test_reject_missing_id(self):
        with self.assertRaises(ValueError): assign({"letterId":"L-","wishes":["BIK"],"niceScore":92})
    def test_no_gift_for_unlisted_wish(self):
        with self.assertRaises(ValueError): assign({"letterId":"L-8","wishes":[],"niceScore":92})
