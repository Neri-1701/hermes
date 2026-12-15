"""Score private engineering labels offline without changing allocation rules."""

import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from hermes.services import MaterialParser, ReconciliationService
from hermes.services.material_parsing.catalog import POLICIES
from hermes.services.reconciliation import _InventoryRecord


def evaluate(rows):
    counts = defaultdict(Counter)
    errors = defaultdict(list)
    seen = set()
    parser = MaterialParser()
    engine = ReconciliationService()
    for row in rows:
        key, family, label = row["id"], row["family"], row["label"]
        if not key or key in seen or label not in ("positive", "negative", "ambiguous"):
            raise ValueError("Invalid label or duplicate case ID")
        seen.add(key)
        if family not in {k.value for k, p in POLICIES.items() if p.review}:
            raise ValueError("Expected a review-only family")
        left, right = map(parser.parse_description, (row["request"], row["stock"]))
        policy = POLICIES.get(left.family)
        unit = row["unit"]
        target = _InventoryRecord(
            0, "case", row["stock"], 1, 1, right, row["stock_unit"]
        )
        candidate = engine._candidate(left, target, unit)
        if candidate and candidate.exact and left.family.value == family:
            raise ValueError("Review policy bypass")
        # Shadow hypothesis: complete, identical evidence, matching units and no
        # parser warnings except the review designation. Never alter POLICIES.
        predicts = bool(
            candidate
            and left.family.value == family
            and unit == row["stock_unit"] == policy.unit
            and left.attributes == right.attributes
            and all(k in left.attributes for k in (policy.anchor, *policy.required))
            and not (
                set(left.warnings + right.warnings)
                - {"review_required", "technical_review_required"}
            )
        )
        c = counts[family]
        c["total"] += 1
        if label == "ambiguous":
            c["ambiguous"] += 1
            if predicts:
                c["ambiguous_suggested"] += 1
                errors[family].append([key, "ambiguous", row["variation"]])
            continue
        outcome = (
            ("tp" if predicts else "fn")
            if label == "positive"
            else ("fp" if predicts else "tn")
        )
        c[outcome] += 1
        if outcome in ("fp", "fn"):
            errors[family].append([key, outcome, row["variation"]])

    def ratio(a, b):
        return a / b if b else None

    return {
        family: dict(
            c,
            precision=ratio(c["tp"], c["tp"] + c["fp"]),
            recall=ratio(c["tp"], c["tp"] + c["fn"]),
            exceptions=errors[family],
        )
        for family, c in sorted(counts.items())
    }


if __name__ == "__main__":
    with Path(sys.argv[1]).open(encoding="utf-8-sig", newline="") as stream:
        print(json.dumps(evaluate(csv.DictReader(stream)), indent=2))
