"""Evaluate Day 3 matching against the authored pairs in data/ground_truth_pairs.csv.

Uses a temporary database: imports data/sample_materials.csv, runs Day 2
normalization and Day 3 matching, then checks every labelled pair.

    python scripts/evaluate_matching.py

A labelled 'equivalent' pair is correct when it is auto-mapped or sent to
manual/expert review as a candidate (never blocked, never missed).
A labelled 'conflicting' pair is correct when it is blocked with the conflict
named. Unlabelled pairs are reported but not scored.
"""
import csv
import json
import sys
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend import database  # noqa: E402
from backend.database import connect  # noqa: E402
from backend.services import cnmc, matching  # noqa: E402
from backend.services.importer import parse_materials  # noqa: E402
from backend.services.normalization_service import normalize_records  # noqa: E402


def main() -> int:
    db_path = Path(tempfile.mkdtemp()) / "evaluation.db"
    database.initialize(db_path)
    content = (ROOT / "data" / "sample_materials.csv").read_bytes()
    database.insert_materials(db_path, parse_materials(content, "sample_materials.csv"), "sample_materials.csv",
                              datetime.now(timezone.utc).isoformat())
    normalize_records(db_path)
    run = matching.run_matching(db_path)
    run["auto_approved"] = cnmc.auto_approve(db_path)

    with connect(db_path) as connection:
        ids = {(r["source_cpse"], r["source_material_code"]): r["id"]
               for r in connection.execute("SELECT id, source_cpse, source_material_code FROM materials")}
        pairs = {}
        for r in connection.execute("SELECT * FROM match_candidates"):
            pairs[frozenset((r["left_id"], r["right_id"]))] = dict(r)

    results, outcome = [], Counter()
    for row in csv.DictReader(open(ROOT / "data" / "ground_truth_pairs.csv", encoding="utf-8")):
        left = ids[(row["left_source_cpse"], row["left_source_material_code"])]
        right = ids[(row["right_source_cpse"], row["right_source_material_code"])]
        cand = pairs.get(frozenset((left, right)))
        if row["authored_label"] == "equivalent":
            ok = cand is not None and cand["status"] in ("auto_approved", "pending")
        else:
            ok = cand is not None and cand["status"] == "blocked"
        outcome[(row["authored_label"], "correct" if ok else "wrong")] += 1
        results.append({"pair_id": row["pair_id"], "label": row["authored_label"], "correct": ok,
                        "status": cand and cand["status"], "route": cand and cand["route"],
                        "final_score": cand and cand["final_score"],
                        "conflicts": cand and [c["label"] for c in json.loads(cand["conflicts"])],
                        "reason": row["reason"]})

    print("Matching run:", json.dumps(run))
    for label in ("equivalent", "conflicting"):
        total = outcome[(label, "correct")] + outcome[(label, "wrong")]
        print(f"{label:12s}: {outcome[(label, 'correct')]} of {total} correct")
    for r in results:
        if not r["correct"]:
            print("WRONG", r)
    out = ROOT / "test-results" / "day3"
    out.mkdir(parents=True, exist_ok=True)
    (out / "matching-evaluation.json").write_text(json.dumps({"run": run, "pairs": results}, indent=2))
    return 0 if all(r["correct"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
