"""Offline fixture evaluation, not a model score or production API feature.

The evaluator compares explicitly authored expectations only. Unlabelled fields
are not counted as correct; every emitted value is separately checked for exact
source-evidence bounds. Duplicate-pair labels are not an accepted fixture schema.
"""

from collections import Counter

from backend.services.normalization import normalize_description
from backend.services.normalization_service import normalize_material


def evaluate_cases(cases: list[dict]) -> dict:
    counts = Counter()
    results = []
    for case in cases:
        failures = []
        record = {"description": case["description"], "category": case.get("category"), "uom": case.get("uom")}
        output = normalize_material(record)
        attributes = output["extracted_attributes"]
        for name, expected in case["expected"].items():
            actual = attributes.get(name)
            passed = actual is not None
            if actual is not None:
                passed = all(key in actual and actual[key] == value for key, value in expected.items() if key != "candidate_values")
                if "candidate_values" in expected:
                    passed = passed and sorted(item["value"] for item in actual.get("candidates", [])) == sorted(expected["candidate_values"])
            counts["expected_attributes"] += 1
            counts["expected_attributes_passed"] += passed
            if not passed:
                failures.append({"check": "attribute", "name": name, "expected": expected, "actual": actual})
        for name in case.get("absent", []):
            passed = name not in attributes or (attributes[name].get("value") is None and not attributes[name].get("candidates"))
            counts["unknown_guards"] += 1
            counts["unknown_guards_passed"] += passed
            if not passed:
                failures.append({"check": "unknown_guard", "name": name, "actual": attributes[name]})
        for warning in case.get("warnings", []):
            passed = warning in output["normalization_warnings"]
            counts["warning_expectations"] += 1
            counts["warning_expectations_passed"] += passed
            if not passed:
                failures.append({"check": "warning", "expected": warning, "actual": output["normalization_warnings"]})
        for name, attribute in attributes.items():
            for candidate in attribute.get("candidates", [attribute]):
                evidence = candidate.get("evidence", [])
                passed = bool(evidence) and all(
                    item.get("field") == "description" and 0 <= item["start"] < item["end"] <= len(case["description"])
                    and item["text"] == case["description"][item["start"]:item["end"]] for item in evidence
                )
                counts["evidenced_candidates"] += 1
                counts["evidenced_candidates_passed"] += passed
                if not passed:
                    failures.append({"check": "evidence", "name": name, "actual": evidence})
        again = normalize_material(record)
        deterministic = output == again
        idempotent = normalize_description(output["normalized_description"], output["normalized_category"]) == output["normalized_description"]
        counts["determinism_passed"] += deterministic
        counts["idempotence_passed"] += idempotent
        if not deterministic: failures.append({"check": "determinism"})
        if not idempotent: failures.append({"check": "idempotence", "first": output["normalized_description"], "second": normalize_description(output["normalized_description"], output["normalized_category"])})
        results.append({"id": case["id"], "category": case.get("category"), "passed": not failures, "failures": failures, "actual": output})
    return {"sample_size": len(cases), "cases_passed": sum(item["passed"] for item in results),
            "cases_failed": sum(not item["passed"] for item in results), "checks": dict(counts), "results": results}
