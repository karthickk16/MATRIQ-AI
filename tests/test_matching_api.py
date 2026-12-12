"""Day 3 API, migration and fault tests always use pytest-owned databases."""

import csv
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from backend import database
from backend.main import app
from backend.matching_lock import matching_lock
from backend.services import matching_service

ROOT = Path(__file__).resolve().parents[1]
BOLT = "HEX BOLT M12 X 1.75 X 50 MM SS304"


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "matching.db"
    monkeypatch.setenv("MATRIQ_DB_PATH", str(path))
    return path


@pytest.fixture
def client(db_path):
    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def upload(client, rows=None):
    rows = rows or [("A", "000001", BOLT, "Bolts", "PCS"), ("B", "000002", BOLT, "Bolts", "NOS"),
                    ("C", "000003", BOLT.replace("304", "316"), "Bolts", "EA"),
                    ("A", "000004", BOLT, "Bolts", "PCS")]
    stream = io.StringIO(newline="")
    writer = csv.writer(stream)
    writer.writerow(["source_cpse", "source_material_code", "description", "category", "uom"])
    writer.writerows(rows)
    response = client.post("/api/import", files={"file": ("synthetic.csv", stream.getvalue())})
    assert response.status_code == 201
    return response.json()


def run(client, options=None):
    response = client.post("/api/matching/run", json=options) if options else client.post("/api/matching/run")
    assert response.status_code == 200, response.text
    return response.json()


def test_complete_api_workflow_preserves_materials_and_actual_counts(client, db_path):
    upload(client)
    assert client.post("/api/normalize").json()["successful"] == 4
    before = client.get("/api/materials?include_normalization=true").json()
    with sqlite3.connect(db_path) as connection:
        snapshot = connection.execute("SELECT * FROM materials ORDER BY id").fetchall()
    result = run(client)
    assert result["run"]["status"] == "completed" and not result["run"]["stale"]
    assert result["run"]["summary"]["eligible_records"] == 4
    assert result["candidate_count"] == 5
    assert result["classification_counts"]["SPECIFICATION_CONFLICT"] == 3
    assert result["classification_counts"]["POTENTIAL_DUPLICATE"] == 2
    assert client.get("/api/materials?include_normalization=true").json() == before
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("SELECT * FROM materials ORDER BY id").fetchall() == snapshot
    items = client.get("/api/matches").json()["items"]
    assert len(items) == 5
    pairs = {(m["left_material_id"], m["right_material_id"]) for m in items}
    assert len(pairs) == 5 and all(a < b for a, b in pairs)
    assert all(m["left_source"] != m["right_source"] and m["review_status"] == "pending" for m in items)
    detail = client.get(f"/api/matches/{items[0]['id']}").json()
    assert detail["left_snapshot"]["source_material_code"].startswith("000")
    assert detail["run"]["algorithm_version"] == "3.0.0"
    assert detail["matching_attributes"] or detail["conflicting_attributes"]
    assert detail["explanation"]["score_meaning"] == "similarity_not_probability"
    assert client.get("/api/stats").json()["ai_matches"] is None  # Day 1 contract stays intact.


def test_pending_failed_outdated_and_invalid_normalizations_are_excluded(client, db_path):
    upload(client)
    initial = run(client)
    assert initial["run"]["summary"]["excluded_reasons"] == {"pending": 4}
    assert initial["candidate_count"] == 0
    client.post("/api/normalize")
    with sqlite3.connect(db_path) as connection:
        connection.execute("UPDATE materials SET normalization_status='failed' WHERE id=1")
        connection.execute("UPDATE materials SET normalization_version='old' WHERE id=2")
        connection.execute("UPDATE materials SET extracted_attributes='invalid json' WHERE id=3")
    result = run(client)
    assert result["run"]["summary"]["eligible_records"] == 1
    assert result["run"]["summary"]["excluded_reasons"] == {"failed": 1, "outdated_normalization": 1, "invalid_normalization_json": 1}
    assert result["candidate_count"] == 0


def test_empty_dataset_and_single_normalized_record(client):
    assert client.get("/api/matching/stats").json()["run"] is None
    assert client.get("/api/matches").json()["items"] == []
    assert run(client)["candidate_count"] == 0
    upload(client, [("A", "000001", BOLT, "Bolts", "PCS")])
    client.post("/api/normalize")
    assert run(client)["candidate_count"] == 0


def test_pagination_filters_and_conflict_details(client):
    upload(client)
    client.post("/api/normalize")
    result = run(client)
    first = client.get("/api/matches?limit=2").json()
    second = client.get("/api/matches?limit=2&offset=2").json()
    assert first["total"] == second["total"] == 5
    assert not {m["id"] for m in first["items"]} & {m["id"] for m in second["items"]}
    filtered = client.get("/api/matches?classification=POTENTIAL_DUPLICATE&source=A&category=Bolts").json()
    assert filtered["total"] == 2
    assert client.get("/api/matches?category=Motors").json()["total"] == 0
    conflicts = client.get("/api/conflicts?source=C&category=Bolts").json()
    assert conflicts["total"] == 3
    detail = client.get(f"/api/matches/{conflicts['items'][0]['id']}").json()
    assert detail["conflicting_attributes"][0]["attribute"] == "material_grade"
    assert detail["conflicting_attributes"][0]["left"]["evidence"]
    assert client.get(f"/api/matching/stats?run_id={result['run']['id']}").json() == result
    assert client.get("/api/matches?source=' OR 1=1 --").json()["total"] == 0


def test_repeat_runs_history_and_within_source_option(client, db_path):
    upload(client)
    client.post("/api/normalize")
    first = run(client)
    first_pairs = client.get("/api/matches").json()["items"]
    second = run(client)
    second_pairs = client.get("/api/matches").json()["items"]
    volatile = {"id", "run_id", "created_at"}
    assert [{k: v for k, v in item.items() if k not in volatile} for item in first_pairs] == [
        {k: v for k, v in item.items() if k not in volatile} for item in second_pairs]
    assert first["run"]["id"] != second["run"]["id"]
    assert first["candidate_count"] == second["candidate_count"] == 5
    assert run(client, {"include_within_source": True})["candidate_count"] == 6
    assert client.get(f"/api/matches?run_id={first['run']['id']}").json()["total"] == 5
    database.initialize(db_path)
    database.initialize(db_path)
    assert client.get(f"/api/matching/stats?run_id={first['run']['id']}").json()["candidate_count"] == 5


def test_results_survive_restart_and_source_changes_are_marked_stale(client, db_path):
    upload(client)
    client.post("/api/normalize")
    first = run(client)
    item = client.get("/api/matches").json()["items"][0]
    old = client.get(f"/api/matches/{item['id']}").json()
    with sqlite3.connect(db_path) as connection:
        connection.execute("UPDATE materials SET description='Changed source' WHERE id=?", (item["left_material_id"],))
    assert client.get("/api/matching/stats").json()["run"]["stale"]
    detail = client.get(f"/api/matches/{item['id']}").json()
    assert detail["run"]["stale"] and detail["left_snapshot"] == old["left_snapshot"]
    with TestClient(app) as restarted:
        assert restarted.get(f"/api/matches?run_id={first['run']['id']}").json()["total"] == 5


def test_new_import_or_renormalization_invalidates_previous_results(client):
    upload(client)
    client.post("/api/normalize")
    run(client)
    client.post("/api/normalize", json={"reprocess": True})
    assert client.get("/api/matching/stats").json()["run"]["stale"]
    run(client)
    upload(client, [("D", "000005", BOLT, "Bolts", "PCS")])
    assert client.get("/api/matching/stats").json()["run"]["stale"]


def test_overlapping_run_returns_409_and_live_run_not_recovered(client, db_path):
    with matching_lock(db_path):
        assert client.post("/api/matching/run").status_code == 409
        matching_service.recover_matching_runs(db_path)
    assert run(client)["run"]["status"] == "completed"


def test_crashed_worker_is_recovered_before_next_run(client, db_path):
    with sqlite3.connect(db_path) as connection:
        orphan = connection.execute("""INSERT INTO matching_runs(status,source_fingerprint,algorithm_version,configuration,created_at)
            VALUES('running','','3.0.0','{}','old')""").lastrowid
    assert client.get("/api/matching/stats").json()["latest_run"]["status"] == "interrupted"
    assert run(client)["run"]["id"] > orphan


def test_mid_publication_failure_rolls_back_all_candidates_and_persists_safe_error(client, db_path, monkeypatch):
    upload(client)
    client.post("/api/normalize")
    original = matching_service.insert_candidates
    def fail(connection, run_id, rows):
        original(connection, run_id, rows[:1])
        raise RuntimeError("private implementation details must not leak")
    monkeypatch.setattr(matching_service, "insert_candidates", fail)
    response = client.post("/api/matching/run")
    assert response.status_code == 500 and "private implementation" not in response.text
    stats = client.get("/api/matching/stats").json()
    assert stats["latest_run"]["status"] == "failed"
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM match_candidates").fetchone()[0] == 0


@pytest.mark.parametrize("options", [{"max_pairs": 1}, {"max_records": 1}])
def test_limits_fail_explicitly_without_partial_results(client, options):
    upload(client)
    client.post("/api/normalize")
    response = client.post("/api/matching/run", json=options)
    assert response.status_code == 413
    assert client.get("/api/matching/stats").json()["latest_run"]["status"] == "failed"
    assert client.get("/api/matches").json()["total"] == 0


@pytest.mark.parametrize("url", ["/api/matches?limit=0", "/api/matches?offset=-1", "/api/matches?classification=FAKE",
                                "/api/conflicts?run_id=0", "/api/matches/0"])
def test_invalid_query_parameters(client, url):
    assert client.get(url).status_code == 422


def test_missing_records_strict_configuration_body_limit_and_openapi(client):
    for url in ("/api/matches/999", "/api/matches?run_id=999", "/api/matching/stats?run_id=999"):
        assert client.get(url).status_code == 404
    assert client.post("/api/matching/run", json={"cosine_weight": 0.1}).status_code == 422
    assert client.post("/api/matching/run", json={"top_k": True}).status_code == 422
    assert client.post("/api/matching/run", content=b" " * (65536 + 1), headers={"content-type": "application/json"}).status_code == 413
    schema = client.get("/openapi.json").json()
    assert {"/api/matching/run", "/api/matching/stats", "/api/matches", "/api/matches/{match_id}", "/api/conflicts"} <= schema["paths"].keys()


def test_matching_migration_preserves_populated_day2_records_indexes_and_constraints(client, db_path):
    upload(client)
    client.post("/api/normalize")
    with sqlite3.connect(db_path) as connection:
        before = connection.execute("SELECT * FROM materials").fetchall()
        connection.execute("CREATE INDEX custom_material_index ON materials(description)")
        # Recreate an actual pre-Day-3 database in this disposable test only.
        connection.execute("DROP TABLE match_candidates")
        connection.execute("DROP TABLE matching_runs")
    database.initialize(db_path)
    database.initialize(db_path)
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("SELECT * FROM materials").fetchall() == before
        assert connection.execute("SELECT name FROM sqlite_master WHERE name='custom_material_index'").fetchone()
    run(client)
    with sqlite3.connect(db_path) as connection:
        row = connection.execute("SELECT * FROM match_candidates LIMIT 1").fetchone()
        names = [column[1] for column in connection.execute("PRAGMA table_info(match_candidates)")]
        fields = ','.join(names[1:])
        marks = ','.join('?' for _ in names[1:])
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(f"INSERT INTO match_candidates ({fields}) VALUES ({marks})", row[1:])


def test_external_source_edit_requires_renormalization_before_new_matching(client, db_path):
    upload(client)
    client.post("/api/normalize")
    with sqlite3.connect(db_path) as connection:
        connection.execute("UPDATE materials SET description=description || ' LENGTH 60 MM' WHERE id=1")
    result = run(client)
    assert result["run"]["summary"]["excluded_reasons"] == {"normalization_source_changed": 1}
    assert result["run"]["summary"]["eligible_records"] == 3
    client.post("/api/normalize", json={"reprocess": True, "material_ids": [1]})
    assert run(client)["run"]["summary"]["eligible_records"] == 4


def test_material_change_during_run_publishes_only_stale_snapshots(client, db_path, monkeypatch):
    upload(client)
    client.post("/api/normalize")
    original = matching_service.retrieve_candidates
    def change_during_compute(records, config):
        with sqlite3.connect(db_path) as connection:
            connection.execute("UPDATE materials SET source_material_code='CHANGED' WHERE id=1")
        yield from original(records, config)
    monkeypatch.setattr(matching_service, "retrieve_candidates", change_during_compute)
    result = run(client)
    assert result["run"]["stale"] and result["run"]["summary"]["stale_at_completion"]
    item = client.get("/api/matches").json()["items"][0]
    detail = client.get(f"/api/matches/{item['id']}").json()
    assert detail["left_snapshot"]["source_material_code"].startswith("000")


def test_catalogue_snapshot_limit_fails_safely(client, monkeypatch):
    upload(client)
    monkeypatch.setattr(matching_service, "MAX_CATALOGUE_RECORDS", 1)
    response = client.post("/api/matching/run")
    assert response.status_code == 413
    assert client.get("/api/matching/stats").json()["latest_run"]["status"] == "failed"


def test_output_limit_fails_without_publishing_partial_pairs(client, monkeypatch):
    upload(client)
    client.post("/api/normalize")
    monkeypatch.setattr(matching_service, "MAX_RESULT_BYTES", 1)
    assert client.post("/api/matching/run").status_code == 413
    assert client.get("/api/matches").json()["total"] == 0


def test_live_running_row_is_not_interrupted_by_stats(client, db_path):
    with sqlite3.connect(db_path) as connection:
        connection.execute("""INSERT INTO matching_runs(status,source_fingerprint,algorithm_version,configuration,created_at)
            VALUES('running','','3.0.0','{}','live')""")
    with matching_lock(db_path):
        assert client.get("/api/matching/stats").json()["latest_run"]["status"] == "running"
    assert client.get("/api/matching/stats").json()["latest_run"]["status"] == "interrupted"


def test_authored_synthetic_pairs_are_retrieved_without_treating_pair_labels_as_attributes(client):
    response = client.post("/api/import", files={"file": ("sample.csv", (ROOT / "data/sample_materials.csv").read_bytes())})
    assert response.status_code == 201
    assert client.post("/api/normalize").json()["successful"] == 100
    run(client)
    materials = client.get("/api/materials?limit=1000").json()
    lookup = {(r["source_cpse"], r["source_material_code"]): r["id"] for r in materials}
    matches = client.get("/api/matches?limit=1000").json()["items"]
    pairs = {(m["left_material_id"], m["right_material_id"]): m for m in matches}
    with (ROOT / "data/ground_truth_pairs.csv").open(encoding="utf-8", newline="") as stream:
        labels = list(csv.DictReader(stream))
    assert len(labels) == 32
    for label in labels:
        assert label["label_origin"] == "synthetic_author_design_not_ai_prediction"
        key = tuple(sorted((lookup[(label["left_source_cpse"], label["left_source_material_code"])],
                            lookup[(label["right_source_cpse"], label["right_source_material_code"]) ])))
        assert key in pairs, label["pair_id"]
        if label["authored_label"] == "conflicting":
            assert pairs[key]["classification"] == "SPECIFICATION_CONFLICT", label["pair_id"]
        else:
            assert pairs[key]["classification"] != "SPECIFICATION_CONFLICT", label["pair_id"]


def test_matching_lock_excludes_another_python_process(client, db_path):
    script = """
import sys
from pathlib import Path
from backend.matching_lock import matching_lock, MatchingBusy
try:
    with matching_lock(Path(sys.argv[1])):
        raise SystemExit(2)
except MatchingBusy:
    raise SystemExit(0)
"""
    with matching_lock(db_path):
        result = subprocess.run([sys.executable, "-c", script, str(db_path)], cwd=ROOT,
                                capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr


def test_real_process_exit_releases_lock_and_orphan_is_recovered(client, db_path):
    script = """
import os, sqlite3, sys
from pathlib import Path
from backend.matching_lock import matching_lock
with matching_lock(Path(sys.argv[1])):
    with sqlite3.connect(sys.argv[1]) as connection:
        connection.execute(\"INSERT INTO matching_runs(status,source_fingerprint,algorithm_version,configuration,created_at) VALUES('running','','3.0.0','{}','crash-test')\")
    os._exit(0)
"""
    result = subprocess.run([sys.executable, "-c", script, str(db_path)], cwd=ROOT,
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr
    assert client.get("/api/matching/stats").json()["latest_run"]["status"] == "interrupted"
    assert run(client)["run"]["status"] == "completed"
