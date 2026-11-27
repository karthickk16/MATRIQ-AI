"""Pure audit mathematics and label-only grouping; never generates ground truth."""

from collections import Counter
import hashlib
import json
import random

CLASSES = {"POTENTIAL_DUPLICATE", "REVIEW_REQUIRED", "SPECIFICATION_CONFLICT", "LOW_SIMILARITY", "NOT_RETRIEVED"}


def ratio(numerator, denominator):
    """Undefined denominators stay null, rather than fabricated zero/100%."""
    return numerator / denominator if denominator else None


def binary_metrics(cases, positive_label, positive_prediction):
    counts = Counter({key: 0 for key in ("true_positives", "false_positives", "false_negatives", "true_negatives")})
    for case in cases:
        actual = case["authored_label"] == positive_label
        predicted = case["classification"] == positive_prediction
        key = ("true_positives" if predicted else "false_negatives") if actual else ("false_positives" if predicted else "true_negatives")
        counts[key] += 1
    tp, fp, fn = (counts[key] for key in ("true_positives", "false_positives", "false_negatives"))
    return {**counts, "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn), "f1": ratio(2 * tp, 2 * tp + fp + fn)}


def summarize_cases(cases):
    """End-to-end duplicate recall counts review/unretrieved positives as misses.

    This is labelled-subset performance only. Unlabelled pairs are absent here,
    not silently counted as negative or as correct predictions.
    """
    if len({case["pair_id"] for case in cases}) != len(cases):
        raise ValueError("Duplicate ground-truth pair IDs")
    if any(case["authored_label"] not in ("equivalent", "conflicting") or case["classification"] not in CLASSES for case in cases):
        raise ValueError("Unsupported authored label or prediction")
    positives = [case for case in cases if case["authored_label"] == "equivalent"]
    negatives = [case for case in cases if case["authored_label"] == "conflicting"]
    retrieved = lambda rows: sum(case["classification"] != "NOT_RETRIEVED" for case in rows)
    return {
        "labelled_pairs": len(cases), "equivalent_pairs": len(positives), "conflicting_pairs": len(negatives),
        "retrieval": {"retrieved_labelled_pairs": retrieved(cases), "labelled_pair_coverage": ratio(retrieved(cases), len(cases)),
                      "equivalent_pair_retrieval_recall": ratio(retrieved(positives), len(positives)),
                      "conflicting_pair_retrieval_recall": ratio(retrieved(negatives), len(negatives))},
        "duplicate_recommendations": binary_metrics(cases, "equivalent", "POTENTIAL_DUPLICATE"),
        "specification_conflicts": binary_metrics(cases, "conflicting", "SPECIFICATION_CONFLICT"),
        "manual_review": {label: sum(case["authored_label"] == label and case["classification"] == "REVIEW_REQUIRED" for case in cases)
                          for label in ("equivalent", "conflicting")},
        "classification_matrix": {label: {classification: sum(case["authored_label"] == label and case["classification"] == classification for case in cases)
                                            for classification in sorted(CLASSES)} for label in ("equivalent", "conflicting")},
    }


def endpoints(pair):
    return tuple((pair[f"{side}_source_cpse"], pair[f"{side}_source_material_code"]) for side in ("left", "right"))


def validate_labels(labels, records):
    known = {(record["source_cpse"], record["source_material_code"]) for record in records}
    if len(known) != len(records):
        raise ValueError("Catalogue source/code keys must be unique for labelled evaluation")
    ids, pairs = set(), set()
    # Equivalent-label closure detects internally contradictory authored labels.
    parent = {key: key for key in known}
    def root(key):
        while parent[key] != key:
            key = parent[key]
        return key
    for pair in labels:
        if pair["label_origin"] != "synthetic_author_design_not_ai_prediction" or pair["authored_label"] not in ("equivalent", "conflicting"):
            raise ValueError("Only independently authored synthetic pair labels are accepted")
        a, b = endpoints(pair)
        key = tuple(sorted((a, b)))
        if a == b or a not in known or b not in known or pair["pair_id"] in ids or key in pairs:
            raise ValueError("Invalid, missing, self or duplicate labelled pair")
        ids.add(pair["pair_id"]); pairs.add(key)
        if pair["authored_label"] == "equivalent":
            parent[root(b)] = root(a)
    if any(root(a) == root(b) for pair in labels if pair["authored_label"] == "conflicting" for a, b in [endpoints(pair)]):
        raise ValueError("Conflicting label contradicts equivalent-label closure")


def grouped_partition(labels, seed=26099):
    """Group every labelled edge, including conflicts, before any split.

    This keeps equivalent items AND their closely related conflict variants on
    one side. Grouping uses authored endpoint identities only, never scores.
    The caller must disclose that these labels have been seen in prior work.
    """
    adjacency = {}
    for pair in labels:
        a, b = endpoints(pair)
        adjacency.setdefault(a, set()).add(b); adjacency.setdefault(b, set()).add(a)
    remaining, groups = set(adjacency), []
    while remaining:
        stack, group = [min(remaining)], set()
        while stack:
            key = stack.pop()
            if key in group:
                continue
            group.add(key); stack.extend(adjacency[key] - group)
        remaining -= group
        members = sorted(group)
        group_id = hashlib.sha256(json.dumps(members).encode()).hexdigest()[:12]
        groups.append({"group_id": group_id, "members": members})
    groups.sort(key=lambda group: group["group_id"])
    random.Random(seed).shuffle(groups)
    if len(groups) < 4:
        return {"available": False, "seed": seed, "genuinely_unseen_holdout": False,
                "reason": "Fewer than four independent labelled connected groups; no useful grouped split.", "groups": groups}
    middle = len(groups) // 2
    split = {"threshold_development": groups[:middle], "retrospective_grouped_evaluation": groups[middle:]}
    output = {"available": True, "seed": seed, "genuinely_unseen_holdout": False, "groups": groups}
    for name, selected in split.items():
        members = {tuple(key) for group in selected for key in group["members"]}
        output[name] = {"group_ids": [group["group_id"] for group in selected], "members": sorted(members),
                        "pair_ids": [pair["pair_id"] for pair in labels if set(endpoints(pair)) <= members]}
    assert not set(output["threshold_development"]["members"]) & set(output["retrospective_grouped_evaluation"]["members"])
    return output
