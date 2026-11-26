"""Write measured synthetic fixture results without touching any database."""

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.services.attribute_evaluation import evaluate_cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="test-results/day2-audit/attribute-evaluation.json")
    options = parser.parse_args()
    fixture = json.loads((ROOT / "tests/fixtures/attribute_ground_truth.json").read_text(encoding="utf-8"))
    assert fixture["synthetic"] and fixture["label_origin"] == "manually_authored_attribute_expectations_not_ai_predictions"
    report = evaluate_cases(fixture["cases"])
    output = Path(options.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "results"}, indent=2))
    for case in report["results"]:
        if not case["passed"]:
            print(case["id"], json.dumps(case["failures"], ensure_ascii=False))
    return int(report["cases_failed"] > 0)


if __name__ == "__main__":
    sys.exit(main())
