"""Integration tests use a fresh temporary SQLite database for every test."""

import io
import sqlite3
import zipfile

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook

from backend.main import app
from backend.services import importer

HEADER = "source_cpse,source_material_code,description"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MATRIQ_DB_PATH", str(tmp_path / "nested" / "test.db"))
    with TestClient(app) as connection:
        yield connection


def upload(client, content, filename="materials.csv"):
    return client.post("/api/import", files={"file": (filename, content)})


def xlsx(rows):
    workbook = Workbook()
    for row in rows:
        workbook.active.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    return buffer.getvalue()


def test_health_and_empty_stats(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/materials").json() == []
    assert client.get("/api/stats").json() == {
        "total_materials": 0, "total_cpses": 0, "by_category": [],
        "ai_matches": None, "conflicts": None,
    }


def test_root_and_swagger_documentation(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "MATRIQ AI" in response.text
    assert '/static/app.js' in response.text
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/style.css").status_code == 200
    docs = client.get("/docs")
    assert docs.status_code == 200
    assert "text/html" in docs.headers["content-type"]
    assert "SwaggerUIBundle" in docs.text
    assert "/openapi.json" in docs.text
    schema = client.get("/openapi.json")
    assert schema.status_code == 200
    paths = schema.json()["paths"]
    assert "get" in paths["/"]
    for path in ("/api/health", "/api/materials", "/api/stats"):
        assert "get" in paths[path]
    assert "post" in paths["/api/import"]


def test_csv_preserves_text_duplicates_and_sql_strings(client):
    description = "  Bolt's SELECT * FROM materials;  "
    row = f"CPSE,000042,{description}"
    response = upload(client, f"{HEADER}\n{row}\n{row}\n".encode(), "C:\\uploads\\materials.csv")
    assert response.status_code == 201, response.text
    assert response.json()["imported_count"] == 2
    records = client.get("/api/materials").json()
    assert len(records) == 2
    assert all(item["source_material_code"] == "000042" for item in records)
    assert records[0]["description"] == description
    assert records[0]["category"] is None
    assert records[0]["status"] == "imported"
    assert records[0]["source_filename"] == "materials.csv"
    assert records[0]["imported_at"].endswith("+00:00")
    assert client.get("/api/stats").json()["total_materials"] == 2
    assert len(client.get("/api/materials?limit=1&offset=1").json()) == 1
    assert client.get("/api/materials?limit=1001").status_code == 422


def test_xlsx_text_and_formatted_leading_zeros(client):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append([*HEADER.split(","), "category", "uom"])
    sheet.append(["A", "00123", " Original description ", "Steel", "kg"])
    sheet.append(["B", 42, "Bolt", "Hardware", "ea"])
    sheet["B3"].number_format = "00000"
    content = io.BytesIO()
    workbook.save(content)
    workbook.close()
    response = upload(client, content.getvalue(), "materials.XLSX")
    assert response.status_code == 201, response.text
    records = client.get("/api/materials").json()
    assert [row["source_material_code"] for row in records] == ["00123", "00042"]
    assert records[0]["description"] == " Original description "
    assert client.get("/api/stats").json() == {
        "total_materials": 2, "total_cpses": 2,
        "by_category": [{"category": "Hardware", "count": 1}, {"category": "Steel", "count": 1}],
        "ai_matches": None, "conflicts": None,
    }


@pytest.mark.parametrize("content,filename,status", [
    (b"", "a.csv", 400),
    (HEADER.encode(), "a.csv", 400),
    (b"foo,bar\na,b", "a.csv", 400),
    (f"{HEADER}\nA,1,Good\nB,,Bad".encode(), "a.csv", 400),
    (f"{HEADER}\nA,1".encode(), "a.csv", 400),
    (f'{HEADER}\nA,1,"unclosed'.encode(), "a.csv", 400),
    (b"\xff\xfe", "a.csv", 400),
    (f"{HEADER}\nA,1,ab\x00cd".encode(), "a.csv", 400),
    (b"source_cpse,source_cpse,description\nA,B,C", "a.csv", 400),
    (b"fake workbook", "a.xlsx", 400),
    (b"anything", "a.xls", 415),
    (b"x" * (importer.MAX_UPLOAD_BYTES + 1), "a.csv", 413),
    (b"x" * (importer.MAX_UPLOAD_BYTES + 70_000), "a.csv", 413),
], ids=["empty", "header-only", "missing-columns", "missing-code", "short-row", "unclosed-quote", "bad-encoding", "nul", "duplicate-headers", "fake-xlsx", "xls", "file-limit", "request-limit"])
def test_invalid_upload_is_atomic(client, content, filename, status):
    assert upload(client, f"{HEADER}\nA,0001,Existing".encode()).status_code == 201
    response = upload(client, content, filename)
    assert response.status_code == status, response.text
    assert client.get("/api/stats").json()["total_materials"] == 1


def test_csv_row_boundary(client):
    assert upload(client, (HEADER + "\n" + "A,001,Bolt\n" * 10_000).encode()).status_code == 201
    assert upload(client, (HEADER + "\n" + "A,001,Bolt\n" * 10_001).encode()).status_code == 413
    assert client.get("/api/stats").json()["total_materials"] == 10_000


def test_xlsx_row_limit_and_sparse_column(client):
    rows = [HEADER.split(",")] + [["A", "001", "Bolt"]] * 10_001
    assert upload(client, xlsx(rows), "a.xlsx").status_code == 413
    workbook = Workbook()
    workbook.active.append(HEADER.split(","))
    workbook.active.append(["A", "001", "Bolt"])
    workbook.active.cell(row=2, column=102, value="hidden value")
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    assert upload(client, buffer.getvalue(), "a.xlsx").status_code == 400


def test_xlsx_formula_rejected(client):
    response = upload(client, xlsx([HEADER.split(","), ["A", "001", "=1+1"]]), "a.xlsx")
    assert response.status_code == 400
    assert client.get("/api/stats").json()["total_materials"] == 0


def test_real_decompression_limit(client):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/worksheets/sheet1.xml", b"x" * (importer.MAX_XLSX_UNCOMPRESSED_BYTES + 1))
    assert len(buffer.getvalue()) < importer.MAX_UPLOAD_BYTES
    assert upload(client, buffer.getvalue(), "bomb.xlsx").status_code == 413


def test_xml_entities_rejected(client):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("xl/worksheets/sheet1.xml", '<!DOCTYPE x [<!ENTITY e "boom">]><x>&e;</x>')
    assert upload(client, buffer.getvalue(), "entities.xlsx").status_code == 400


def test_database_rolls_back_partial_inserts(client):
    from backend.database import connect, insert_materials

    good = dict(source_cpse="A", source_material_code="001", description="Bolt", category=None, uom=None)
    bad = {**good, "description": None}
    with pytest.raises(sqlite3.IntegrityError):
        insert_materials(app.state.db_path, [good, bad], "test.csv", "2026-11-26T00:00:00+00:00")
    with connect(app.state.db_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM materials").fetchone()[0] == 0


def test_missing_upload(client):
    assert client.post("/api/import").status_code == 422


def test_exact_five_mib_csv_is_accepted(client):
    prefix = (HEADER + "\nA,0001,").encode()
    content = prefix + b"x" * (importer.MAX_UPLOAD_BYTES - len(prefix))
    assert upload(client, content).status_code == 201
    assert client.get("/api/stats").json()["total_materials"] == 1


def test_utf8_bom_quotes_newlines_and_na_text(client):
    content = ('\ufeff' + HEADER + '\nNA,0001,"Stainless, steel\nwasher \u2014 M8"\n').encode("utf-8")
    assert upload(client, content).status_code == 201
    record = client.get("/api/materials").json()[0]
    assert record["source_cpse"] == "NA"
    assert record["description"] == "Stainless, steel\nwasher \u2014 M8"


def test_request_without_content_length_is_bounded(client):
    def chunks():
        for _ in range(90):
            yield b"x" * (64 * 1024)

    response = client.post("/api/import", content=chunks(), headers={"content-type": "application/octet-stream"})
    assert response.status_code == 413


def test_multiple_worksheets_are_rejected(client):
    workbook = Workbook()
    workbook.active.append(HEADER.split(","))
    workbook.active.append(["A", "0001", "Bolt"])
    workbook.create_sheet("Other")
    buffer = io.BytesIO()
    workbook.save(buffer)
    workbook.close()
    assert upload(client, buffer.getvalue(), "a.xlsx").status_code == 400


def test_excessive_archive_entries(client):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for index in range(importer.MAX_XLSX_ENTRIES + 1):
            archive.writestr(f"entry{index}", b"")
    assert upload(client, buffer.getvalue(), "a.xlsx").status_code == 413


def test_data_survives_database_reinitialization(client):
    from backend.database import initialize

    assert upload(client, f"{HEADER}\nA,0001,Bolt".encode()).status_code == 201
    initialize(app.state.db_path)
    assert client.get("/api/stats").json()["total_materials"] == 1
