"""Independent authored attribute expectations, not duplicate-pair labels."""

import csv
import json
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.services.attribute_evaluation import evaluate_cases
from backend.services.normalization_service import normalize_material

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT / "tests/fixtures/attribute_ground_truth.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda case: case["id"])
def test_authored_attribute_expectations_and_no_guesses(case):
    result = evaluate_cases([case])
    assert result["cases_failed"] == 0, result["results"][0]["failures"]


def test_fixture_provenance_and_sample_references_are_explicit():
    assert FIXTURE["synthetic"]
    assert FIXTURE["label_origin"] == "manually_authored_attribute_expectations_not_ai_predictions"
    with (ROOT / "data/sample_materials.csv").open(encoding="utf-8", newline="") as stream:
        samples = {row["source_material_code"]: row for row in csv.DictReader(stream) if row["source_cpse"] == "CPSE-A"}
    assert len(FIXTURE["cases"]) == 40
    for case in FIXTURE["cases"]:
        assert isinstance(case["expected"], dict) and "authored_label" not in case
        if case.get("sample_code"):
            assert case["description"] == samples[case["sample_code"]]["description"]
            assert case["category"] == samples[case["sample_code"]]["category"]


def test_authored_cases_survive_import_persistence_and_explicit_reprocessing(tmp_path, monkeypatch):
    """Exercise the same authored cases through real HTTP handlers and SQLite."""
    monkeypatch.setenv("MATRIQ_DB_PATH", str(tmp_path / "attribute-audit.db"))
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["source_cpse", "source_material_code", "description", "category", "uom"])
    for index, case in enumerate(FIXTURE["cases"], 1):
        writer.writerow(["SYNTHETIC-AUDIT", f"{index:06d}", case["description"], case["category"], "PCS"])
    with TestClient(app) as client:
        uploaded = client.post("/api/import", files={"file": ("synthetic-attributes.csv", stream.getvalue())})
        assert uploaded.status_code == 201
        assert uploaded.json()["imported_count"] == 40
        originals = client.get("/api/materials").json()
        assert len(originals) == 40
        for index, (row, case) in enumerate(zip(originals, FIXTURE["cases"]), 1):
            assert row["source_material_code"] == f"{index:06d}"
            assert row["description"] == case["description"]
        response = client.post("/api/normalize")
        assert response.status_code == 200
        counts = response.json()
        assert counts["processed"] == counts["successful"] == 40
        assert counts["failed"] == 0
        expected_warnings = 0
        for row in originals:
            expected = normalize_material(row)
            details = client.get(f"/api/materials/{row['id']}/attributes").json()
            for key, value in expected.items():
                assert details[key] == value
            expected_warnings += bool(expected["normalization_warnings"])
        stats = client.get("/api/normalization/stats").json()
        assert stats["total"] == stats["successful"] == 40
        assert stats["pending"] == stats["failed"] == 0
        assert stats["records_with_warnings"] == expected_warnings
        assert client.post("/api/normalize").json()["processed"] == 0
        assert client.post("/api/normalize", json={"reprocess": True}).json()["processed"] == 40
        assert client.get("/api/materials").json() == originals
        assert client.get("/api/stats").json()["total_materials"] == 40
    # A fresh lifespan must read the persisted results rather than recomputing them.
    with TestClient(app) as restarted:
        assert restarted.get("/api/normalization/stats").json() == stats
        assert restarted.get("/api/materials").json() == originals
