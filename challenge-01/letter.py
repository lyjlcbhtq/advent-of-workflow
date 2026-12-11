"""The lookup tables and transformation contract for North Pole Station."""
from __future__ import annotations
import re

CATALOGUE = (("bicycle", "BIK"), ("chemistry set", "CHM"), ("kite", "KIT"), ("puppy", "PUP"))
NICE_LIST = {"Ada": 92, "Bo": 50, "Cy": 31}

def extract(letter: dict) -> dict:
    text = letter["text"].casefold()
    return {"letterId": letter["letterId"], "child": letter["child"],
            "wishes": [code for word, code in CATALOGUE if word in text]}

def score(result: dict) -> dict:
    child = result["child"]
    if child not in NICE_LIST:
        raise ValueError("Child is absent from the published nice list")
    return {**result, "niceScore": NICE_LIST[child]}

def assign(result: dict) -> dict:
    digits = "".join(re.findall(r"[0-9]", result["letterId"]))
    if not digits:
        raise ValueError("Letter ID contains no digits")
    if result["niceScore"] >= 70 and not result["wishes"]:
        raise ValueError("No recognised gift for this letter")
    code = f"GIFT-{result['wishes'][0]}-{digits}" if result["niceScore"] >= 70 else f"COAL-{digits}"
    return {**result, "giftCode": code}
