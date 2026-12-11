"""Assembly Bay Seven. The activity owns the catalogue and the manifest uses its receipts."""
from __future__ import annotations

# Weight in grams and inspection result, in the organizer's catalogue.
CATALOGUE = {
    "TRAIN": (1200, False), "DOLL": (450, False), "KITE": (300, False),
    "ROBOT": (2100, False), "DRUM": (950, False), "BLOCKS": (600, False),
    "PUZZLE": (350, False), "YOYO": (80, True),
}


def build_toy(code: str) -> dict:
    item = CATALOGUE.get(code) if isinstance(code, str) else None
    if item is None:
        # There is no measured weight for an unlisted item.
        return {"toy": code, "weightGrams": None, "defective": True, "reason": "unknown-code"}
    grams, defective = item
    return {"toy": code, "weightGrams": grams, "defective": defective}


def manifest(crate_id: str, receipts: list[dict]) -> dict:
    defective = [receipt["toy"] for receipt in receipts if receipt["defective"]]
    return {
        "crateId": crate_id,
        "totalToys": len(receipts),
        "builtToys": len(receipts) - len(defective),
        "defectiveToys": defective,
        "totalWeightGrams": sum(r["weightGrams"] for r in receipts if not r["defective"]),
    }
