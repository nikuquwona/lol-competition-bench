"""Separate correctness from evidentiary eligibility.

A publication-date filter is never a guarantee of historical content.
Review records are operator annotations, not agent outputs.
"""
from forecasting.core import load, stamp


def classify(case, receipt_path, receipt, q):
    review_path = case / "reviews" / receipt_path.name
    if review_path.is_file():
        review = load(review_path)
        if review.get("status") != "contaminated" or not review.get("evidence"):
            raise ValueError("Invalid contamination review")
        return {"status": "contaminated", "eligible": False, "evidence": review["evidence"]}
    if receipt.get("configuration", {}).get("mode") == "fixture":
        return {"status": "fixture", "eligible": False, "evidence": []}
    if stamp(receipt["submitted_at"]) < stamp(q["cutoff"]) and stamp(receipt["submitted_at"]) >= stamp(q["as_of"]):
        return {"status": "prospective", "eligible": True, "evidence": []}
    return {"status": "unverified_replay", "eligible": False, "evidence": []}
