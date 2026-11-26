"""Day 1 API contracts and regressions. Every database lives under tmp_path."""

import csv
import io
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from backend.main import app
from backend.services.importer import MAX_UPLOAD_BYTES

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ["source_cpse", "source_material_code", "description", "category", "uom"]


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "isolated" / "materials.db"
    monkeypatch.setenv("MATRIQ_DB_PATH", str(path))
    return path


@pytest.fixture
def client(db_path):
    previous = getattr(app.state, "db_path", None)
    try:
        with TestClient(app, raise_server_exceptions=False) as connection:
            assert app.state.db_path == db_path.resolve()
            yield connection
    finally:
        if previous is not None:
            app.state.db_path = previous


def catalogue(kind, rows, headers=FIELDS):
    if kind == "csv":
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerow(headers)
        writer.writerows(rows)
        return stream.getvalue().encode("utf-8")
    workbook = Workbook()
    workbook.active.append(headers)
    for row in rows:
        workbook.active.append(row)
    stream = io.BytesIO()
    workbook.save(stream)
    workbook.close()
    return stream.getvalue()


def upload(client, content, filename):
    # FormData in app.js uses this exact multipart field name.
    return client.post("/api/import", files={"file": (filename, content)})


@pytest.mark.parametrize("kind", ["csv", "xlsx"])
def test_successful_upload_preserves_original_values_and_contract(client, kind):
    row = ["CPSE-A", "000012", "  Hex Bolt M12 SS304  ", "Bolts", "Nos."]
    response = upload(client, catalogue(kind, [row, row]), f"materials.{kind}")
    assert response.status_code == 201
    result = response.json()
    assert set(result) == {"imported_count", "source_filename", "imported_at"}
    assert result["imported_count"] == 2
    assert result["source_filename"] == f"materials.{kind}"
    assert result["imported_at"].endswith("+00:00")
    records = client.get("/api/materials").json()
    assert len(records) == 2  # Duplicates must remain available for future analysis.
    assert records[0]["id"] != records[1]["id"]
    for record in records:
        assert [record[field] for field in FIELDS] == row
        assert record["status"] == "imported"
        assert record["imported_at"] == result["imported_at"]


@pytest.mark.parametrize("kind", ["csv", "xlsx"])
@pytest.mark.parametrize("missing", FIELDS[:3])
def test_each_missing_required_column_is_rejected(client, kind, missing):
    headers = [field for field in FIELDS if field != missing]
    response = upload(client, catalogue(kind, [["value"] * len(headers)], headers), f"missing.{kind}")
    assert response.status_code == 400
    assert missing in response.json()["detail"]
    assert client.get("/api/materials").json() == []


@pytest.mark.parametrize("kind", ["csv", "xlsx"])
@pytest.mark.parametrize("column", [0, 1, 2], ids=["source", "code", "description"])
@pytest.mark.parametrize("blank", ["", " \t "], ids=["empty", "whitespace"])
def test_each_blank_required_value_is_rejected(client, kind, column, blank):
    row = ["CPSE-A", "0001", "Bolt", "Bolts", "ea"]
    row[column] = blank
    response = upload(client, catalogue(kind, [row]), f"blank.{kind}")
    assert response.status_code == 400
    assert FIELDS[column] in response.json()["detail"]
    assert client.get("/api/stats").json()["total_materials"] == 0


@pytest.mark.parametrize("content,filename,status", [
    (b"", "empty.csv", 400), (b"", "empty.xlsx", 400),
    (b"not a zip archive", "broken.xlsx", 400),
    (b'source_cpse,source_material_code,description\nA,1,"unfinished', "broken.csv", 400),
    (b"\xff\xfe\x00", "encoding.csv", 400),
    (b"anything", "old.xls", 415), (b"anything", "macro.xlsm", 415),
    (b"anything", "text.txt", 415), (b"anything", "no-extension", 415),
], ids=["empty-csv", "empty-xlsx", "malformed-xlsx", "malformed-csv", "invalid-utf8", "xls", "xlsm", "txt", "no-extension"])
def test_invalid_empty_and_unsupported_files(client, content, filename, status):
    response = upload(client, content, filename)
    assert response.status_code == status
    assert isinstance(response.json()["detail"], str)
    assert client.get("/api/materials").json() == []


@pytest.mark.parametrize("kind", ["csv", "xlsx"])
def test_oversized_uploads_are_rejected(client, kind):
    response = upload(client, b"x" * (MAX_UPLOAD_BYTES + 1), f"large.{kind}")
    assert response.status_code == 413
    assert client.get("/api/stats").json()["total_materials"] == 0


@pytest.mark.parametrize("kind", ["csv", "xlsx"])
def test_optional_fields_can_be_omitted(client, kind):
    response = upload(client, catalogue(kind, [["CPSE-A", "001", "Bolt"]], FIELDS[:3]), f"optional.{kind}")
    assert response.status_code == 201
    record = client.get("/api/materials").json()[0]
    assert record["source_material_code"] == "001"
    assert record["category"] is record["uom"] is None


def test_database_persists_across_two_application_lifespans(db_path):
    previous = getattr(app.state, "db_path", None)
    try:
        with TestClient(app) as first:
            response = upload(first, catalogue("csv", [["A", "000001", "Persistent bolt", "Bolts", "ea"]]), "persist.csv")
            assert response.status_code == 201
            original = first.get("/api/materials").json()
        # A new lifespan reinitializes the application from the same configured file.
        with TestClient(app) as second:
            assert second.get("/api/materials").json() == original
            assert second.get("/api/stats").json()["total_materials"] == 1
        assert db_path.is_file()
    finally:
        if previous is not None:
            app.state.db_path = previous


def test_dashboard_statistics_reflect_sqlite_even_after_external_insert(client, db_path):
    rows = [["A", "001", "Bolt", "Bolts", "ea"], ["A", "001", "Bolt", "Bolts", "ea"], ["B", "002", "Pipe", "Pipes", "m"]]
    assert upload(client, catalogue("csv", rows), "stats.csv").status_code == 201
    with sqlite3.connect(db_path) as connection:
        connection.execute("""INSERT INTO materials
            (source_cpse, source_material_code, description, source_filename, imported_at)
            VALUES (?, ?, ?, ?, ?)""", ("C", "000003", "Uncategorized nut", "external.csv", "2026-11-26T00:00:00+00:00"))
    assert client.get("/api/stats").json() == {
        "total_materials": 4, "total_cpses": 3,
        "by_category": [{"category": None, "count": 1}, {"category": "Bolts", "count": 2}, {"category": "Pipes", "count": 1}],
        "ai_matches": None, "conflicts": None,
    }


@pytest.mark.parametrize("kind", ["csv", "xlsx"])
def test_invalid_last_row_rejects_whole_import_preserving_existing_rows(client, kind):
    good = ["A", "0001", "Existing bolt", "Bolts", "ea"]
    assert upload(client, catalogue(kind, [good]), f"existing.{kind}").status_code == 201
    before = client.get("/api/materials").json()
    response = upload(client, catalogue(kind, [good] * 25 + [["A", "0002", "", "Bolts", "ea"]]), f"invalid.{kind}")
    assert response.status_code == 400
    assert "Row 27" in response.json()["detail"]
    assert client.get("/api/materials").json() == before


def test_database_error_during_api_import_rolls_back_all_new_rows(client, db_path):
    assert upload(client, catalogue("csv", [["A", "0001", "Existing", "Bolts", "ea"]]), "existing.csv").status_code == 201
    before = client.get("/api/materials").json()
    # A trigger fails the SECOND insert, after the first new row was written.
    with sqlite3.connect(db_path) as connection:
        connection.executescript("""CREATE TRIGGER fail_test_insert BEFORE INSERT ON materials
            WHEN NEW.source_material_code = 'FAIL'
            BEGIN SELECT RAISE(ABORT, 'simulated test database failure'); END;""")
    response = upload(client, catalogue("csv", [["A", "0002", "Would insert", "Bolts", "ea"], ["A", "FAIL", "Fails", "Bolts", "ea"]]), "rollback.csv")
    assert response.status_code == 500
    assert response.json() == {"detail": "A database error occurred. Please try again."}
    assert "simulated test database failure" not in response.text
    assert client.get("/api/materials").json() == before


def test_frontend_upload_and_registry_contract_preserve_hostile_text(client):
    description = '<img src=x onerror="window.__matriqXss=1"> <script>alert(1)</script>'
    response = upload(client, catalogue("csv", [["A", "000001", description, "<b>Bolts</b>", "ea"]]), "unsafe-name<img>.csv")
    assert response.status_code == 201
    assert response.json()["source_filename"] == "unsafe-name<img>.csv"
    registry = client.get("/api/materials?limit=1000&offset=0")
    assert registry.headers["content-type"].startswith("application/json")
    record = registry.json()[0]
    assert record["description"] == description
    assert record["category"] == "<b>Bolts</b>"
    assert set(record) == {"id", *FIELDS, "source_filename", "imported_at", "status"}
    # This API check establishes data preservation; the browser test below verifies
    # that these values become text nodes instead of executable HTML.
    script = client.get("/static/app.js").text
    assert 'form.append(\'file\'' in script
    assert "textContent" in script
    assert "innerHTML" not in script and "insertAdjacentHTML" not in script


@pytest.mark.parametrize("query", ["limit=0", "limit=1001", "limit=no", "offset=-1", "offset=no"])
def test_invalid_pagination_arguments_are_rejected(client, query):
    assert client.get(f"/api/materials?{query}").status_code == 422


def test_registry_pages_cover_more_than_one_thousand_records(client):
    rows = [["A", f"{index:06d}", f"Material {index}", "Bolts", "ea"] for index in range(1001)]
    assert upload(client, catalogue("csv", rows), "pages.csv").status_code == 201
    first = client.get("/api/materials?limit=1000&offset=0").json()
    second = client.get("/api/materials?limit=1000&offset=1000").json()
    assert len(first) == 1000 and len(second) == 1
    assert second[0]["source_material_code"] == "001000"
    assert len({row["id"] for row in first + second}) == 1001


def test_frontend_assets_and_swagger_are_accessible_from_another_working_directory(client, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for path in ["/", "/static/style.css", "/static/app.js", "/docs", "/openapi.json"]:
        assert client.get(path).status_code == 200
    assert client.get("/static/../backend/database.py").status_code == 404
    schema = client.get("/openapi.json").json()
    assert {"/api/health", "/api/materials", "/api/stats", "/api/import"} <= set(schema["paths"])


def test_real_browser_frontend_integration_uses_temporary_database():
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "run_frontend_tests.py")],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PASS" in result.stdout
    print(result.stdout)
