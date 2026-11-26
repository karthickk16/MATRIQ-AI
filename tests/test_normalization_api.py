"""Day 2 migration and API tests never initialize the real application DB."""

import json
from pathlib import Path
import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend import database
from backend.main import app
from backend.migrations import NORMALIZATION_COLUMNS
from backend.services.normalization import NORMALIZATION_VERSION
from backend.services import normalization_service

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "day2.db"
    monkeypatch.setenv("MATRIQ_DB_PATH", str(path))
    return path


@pytest.fixture
def client(db_path):
    with TestClient(app, raise_server_exceptions=False) as connection:
        yield connection


def upload(client, text="A,000001,HEX BOLT M12 X 50 mm SS304\nB,000002,IND MTR 7.5KW 415V 50HZ 3PH\n"):
    response = client.post("/api/import", files={"file": ("source.csv", "source_cpse,source_material_code,description\n" + text)})
    assert response.status_code == 201
    return response.json()


def test_additive_idempotent_migration_preserves_legacy_rows_and_indexes(db_path):
    with sqlite3.connect(db_path) as db:
        db.execute("""CREATE TABLE materials (id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_cpse TEXT NOT NULL, source_material_code TEXT NOT NULL, description TEXT NOT NULL,
            category TEXT, uom TEXT, source_filename TEXT NOT NULL, imported_at TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'imported')""")
        db.execute("CREATE INDEX existing_index ON materials(source_cpse)")
        db.execute("INSERT INTO materials VALUES(17, 'A', '000001', ' Original Bolt ', NULL, 'PCS', 'legacy.csv', 'original-date', 'imported')")
        before = db.execute("SELECT * FROM materials").fetchall()
    database.initialize(db_path)
    database.initialize(db_path)
    with sqlite3.connect(db_path) as db:
        names = [r[1] for r in db.execute("PRAGMA table_info(materials)")]
        assert len(names) == len(set(names)) == len(database.ORIGINAL_COLUMNS) + len(NORMALIZATION_COLUMNS)
        assert db.execute("SELECT " + ",".join(database.ORIGINAL_COLUMNS) + " FROM materials").fetchall() == before
        assert db.execute("SELECT normalization_status,normalization_warnings,normalized_at FROM materials").fetchone() == ('pending', '[]', None)
        assert db.execute("SELECT name FROM sqlite_master WHERE name='existing_index'").fetchone()
    database.insert_materials(db_path, [dict(source_cpse="B", source_material_code="000002", description="New", category=None, uom=None)], "new.csv", "new-date")
    assert database.list_materials(db_path, 10, 0)[-1]["id"] > 17


def test_pending_attributes_successful_processing_and_day1_contract(client):
    upload(client)
    before = client.get("/api/materials").json()
    pending = client.get(f"/api/materials/{before[0]['id']}/attributes").json()
    assert pending["normalization_status"] == "pending" and pending["extracted_attributes"] is None
    assert client.get("/api/normalization/stats").json()["pending"] == 2
    response = client.post("/api/normalize")
    assert response.status_code == 200
    counts = response.json()
    assert counts["processed"] == counts["successful"] == 2 and counts["failed"] == 0
    attributes = client.get(f"/api/materials/{before[0]['id']}/attributes").json()
    assert attributes["normalization_status"] == "successful"
    assert attributes["normalization_version"] == NORMALIZATION_VERSION
    assert attributes["normalized_at"].endswith("+00:00")
    assert attributes["extracted_attributes"]["length"]["value"] == "50"
    assert attributes["normalized_description"] == "HEX BOLT M12 X 50 MM SS304"
    assert client.get("/api/materials").json() == before
    assert client.get("/api/stats").json()["ai_matches"] is None


def test_repeat_pending_processing_is_noop_and_explicit_reprocess_is_idempotent(client):
    upload(client)
    assert client.post("/api/normalize").json()["processed"] == 2
    before = client.get("/api/materials/1/attributes").json()
    assert client.post("/api/normalize").json()["processed"] == 0
    assert client.get("/api/materials/1/attributes").json() == before
    assert client.post("/api/normalize", json={"reprocess": True, "material_ids": [1]}).json()["processed"] == 1
    after = client.get("/api/materials/1/attributes").json()
    assert {k: v for k, v in before.items() if k != "normalized_at"} == {k: v for k, v in after.items() if k != "normalized_at"}


def test_bounded_batches_and_explicit_selection(client):
    upload(client)
    assert client.post("/api/normalize", json={"limit": 1}).json()["processed"] == 1
    assert client.get("/api/normalization/stats").json()["pending"] == 1
    assert client.post("/api/normalize", json={"material_ids": [1]}).json()["processed"] == 0
    assert client.post("/api/normalize", json={"material_ids": [2]}).json()["processed"] == 1


def test_all_synthetic_records_normalize_with_real_persisted_counts(client, db_path):
    response = client.post("/api/import", files={"file": ("sample.csv", (ROOT / "data/sample_materials.csv").read_bytes())})
    assert response.status_code == 201
    originals = client.get("/api/materials?limit=1000").json()
    counts = client.post("/api/normalize", json={"limit": 10000}).json()
    assert counts["processed"] == counts["successful"] == 100 and counts["failed"] == 0
    with sqlite3.connect(db_path) as db:
        rows = db.execute("SELECT normalization_status, normalization_warnings, extracted_attributes FROM materials").fetchall()
    assert all(r[0] == "successful" and json.loads(r[2]) for r in rows)
    warning_count = sum(len(json.loads(r[1])) for r in rows)
    warning_records = sum(bool(json.loads(r[1])) for r in rows)
    assert counts["warning_count"] == warning_count > 0
    assert counts["records_with_warnings"] == warning_records
    stats = client.get("/api/normalization/stats").json()
    assert stats == {"total": 100, "pending": 0, "successful": 100, "failed": 0,
                     "warning_count": warning_count, "records_with_warnings": warning_records,
                     "outdated": 0, "normalization_version": NORMALIZATION_VERSION}
    assert client.get("/api/materials?limit=1000").json() == originals


def test_record_failure_is_persisted_and_retry_requires_explicit_reprocess(client, monkeypatch):
    upload(client)
    original_function = normalization_service.normalize_material
    def fail_one(row):
        if row['id'] == 1:
            raise ValueError("sensitive internal test detail")
        return original_function(row)
    monkeypatch.setattr(normalization_service, "normalize_material", fail_one)
    counts = client.post("/api/normalize").json()
    assert counts["processed"] == 2 and counts["failed"] == counts["successful"] == 1
    failed = client.get("/api/materials/1/attributes").json()
    assert failed["normalization_status"] == "failed" and failed["normalized_description"] is None
    assert failed["normalization_warnings"] == ["record_processing_failed"]
    assert 'sensitive internal test detail' not in json.dumps(failed)
    monkeypatch.setattr(normalization_service, "normalize_material", original_function)
    assert client.post("/api/normalize").json()["processed"] == 0
    assert client.post("/api/normalize", json={"reprocess": True, "material_ids": [1]}).json()["successful"] == 1


def test_sql_failure_rolls_back_all_normalization_updates(client, db_path):
    upload(client)
    with sqlite3.connect(db_path) as db:
        db.execute("""CREATE TRIGGER fail_normalize BEFORE UPDATE ON materials WHEN NEW.id=2
                    BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
    response = client.post("/api/normalize")
    assert response.status_code == 500
    assert response.json() == {"detail": "A database error occurred. Please try again."}
    assert client.get("/api/normalization/stats").json()["pending"] == 2


@pytest.mark.parametrize("body", [{"limit": 0}, {"limit": 10001}, {"limit": True}, {"reprocess": "yes"}, {"material_ids": []}, {"material_ids": [0]}, {"material_ids": [True]}, {"material_ids": ["1"]}, {"material_ids": [2**63]}, {"material_ids": [1, 1]}, {"unknown": True}])
def test_invalid_normalize_requests_are_rejected(client, body):
    assert client.post("/api/normalize", json=body).status_code == 422


def test_missing_materials_and_invalid_attribute_paths(client):
    upload(client)
    assert client.get("/api/materials/999/attributes").status_code == 404
    assert client.get("/api/materials/0/attributes").status_code == 422
    assert client.post("/api/normalize", json={"material_ids": [1, 999]}).status_code == 404
    assert client.get("/api/normalization/stats").json()["pending"] == 2


def test_normalize_json_body_limit(client):
    assert client.post("/api/normalize", content=b' ' * (64 * 1024 + 1), headers={"content-type": "application/json"}).status_code == 413


def test_derived_fields_persist_after_lifespan_restart(db_path):
    with TestClient(app) as first:
        upload(first)
        first.post("/api/normalize")
        expected = first.get("/api/materials/1/attributes").json()
    with TestClient(app) as second:
        assert second.get("/api/materials/1/attributes").json() == expected


def test_empty_normalization_stats_and_outdated_version_reprocessing(client, db_path):
    assert client.get("/api/normalization/stats").json() == {
        "total": 0, "pending": 0, "successful": 0, "failed": 0,
        "warning_count": 0, "records_with_warnings": 0, "outdated": 0,
        "normalization_version": NORMALIZATION_VERSION,
    }
    upload(client)
    client.post("/api/normalize")
    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE materials SET normalization_version = 'older-rules' WHERE id=1")
    assert client.get("/api/normalization/stats").json()["outdated"] == 1
    assert client.post("/api/normalize").json()["processed"] == 0
    client.post("/api/normalize", json={"reprocess": True, "material_ids": [1]})
    assert client.get("/api/normalization/stats").json()["outdated"] == 0


def test_oversized_description_fails_processing_without_modifying_raw_data(client):
    upload(client, "A,000001," + "x" * 100001 + "\n")
    before = client.get("/api/materials").json()
    assert client.post("/api/normalize").json()["failed"] == 1
    assert client.get("/api/materials").json() == before


def test_optional_normalization_summaries_preserve_default_registry_contract(client):
    upload(client)
    original = client.get("/api/materials").json()
    pending = client.get("/api/materials?include_normalization=true").json()
    assert len(pending) == len(original)
    assert pending[0]["normalization_status"] == "pending"
    assert pending[0]["normalization_warnings"] == []
    assert pending[0]["normalized_description"] is None
    assert "extracted_attributes" not in pending[0]
    client.post("/api/normalize")
    summary = client.get("/api/materials?include_normalization=true&limit=1&offset=0").json()[0]
    assert summary["normalization_status"] == "successful"
    assert summary["normalized_description"]
    assert isinstance(summary["normalization_warnings"], list)
    assert client.get("/api/materials").json() == original
