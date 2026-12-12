"""Backward-compatible snapshot query extensions and a real isolated browser flow."""

import csv
import io
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from backend.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('MATRIQ_DB_PATH', str(tmp_path / 'frontend-matching.db'))
    with TestClient(app) as connection:
        stream = io.StringIO(newline='')
        writer = csv.writer(stream)
        writer.writerow(['source_cpse','source_material_code','description','category','uom'])
        for source, code, grade in [('A','000001','304'),('B','000002','304'),('C','000003','316')]:
            writer.writerow([source, code, f'HEX BOLT M12 X 1.75 X 50 MM SS{grade}', 'Bolts', 'PCS'])
        assert connection.post('/api/import', files={'file': ('synthetic.csv',stream.getvalue())}).status_code == 201
        assert connection.post('/api/normalize').status_code == 200
        assert connection.post('/api/matching/run').status_code == 200
        yield connection


def test_lightweight_snapshot_rows_and_facets_preserve_default_shape(client):
    original = client.get('/api/matches').json()['items'][0]
    assert 'left_material' not in original and 'left_snapshot' not in original
    response = client.get('/api/matches?include_materials=true').json()
    assert len(response['items']) == 3
    row = response['items'][0]
    assert row['left_material']['source_material_code'].startswith('000')
    assert 'extracted_attributes' not in row['left_material']
    assert 'conflicting_attributes' in row
    facets = client.get('/api/matching/stats').json()['facets']
    assert facets == {'categories': ['Bolts'], 'sources': ['A','B','C'], 'conflict_types': ['material_grade']}


def test_search_filter_sort_and_pagination_are_real_sqlite_queries(client):
    assert client.get('/api/matches?search=000001').json()['total'] == 2
    assert client.get('/api/matches?search=SS316').json()['total'] == 2
    assert client.get('/api/matches?search=%25').json()['total'] == 0
    assert client.get('/api/matches?search=_').json()['total'] == 0
    assert client.get('/api/conflicts?conflict_type=material_grade&source=A').json()['total'] == 1
    assert client.get('/api/conflicts?conflict_type=schedule').json()['total'] == 0
    for sort, reverse in [('score_asc',False),('score_desc',True)]:
        items = client.get(f'/api/matches?sort={sort}').json()['items']
        values = [r['combined_score'] for r in items]
        assert values == sorted(values, reverse=reverse)
    assert client.get('/api/matches?sort=newest&limit=1').json()['items'][0]['id'] > client.get('/api/matches?sort=oldest&limit=1').json()['items'][0]['id']
    assert client.get('/api/matches?sort=DROP%20TABLE').status_code == 422
    assert client.get('/api/conflicts?sort=FAKE').status_code == 422


def test_search_and_identity_use_run_snapshot_when_live_material_changes(client):
    with sqlite3.connect(app.state.db_path) as connection:
        connection.execute("UPDATE materials SET source_material_code='CHANGED',description='new live text' WHERE id=1")
    response = client.get('/api/matches?include_materials=true&search=000001').json()
    assert response['total'] == 2 and response['run']['stale']
    assert all(r['left_material']['source_material_code']=='000001' for r in response['items'])
    assert client.get('/api/matches?search=CHANGED').json()['total'] == 0


def test_real_browser_matching_workflow():
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run([sys.executable, str(root / 'scripts/run_frontend_tests.py'), '--matching'],
                            cwd=root, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'PASS' in result.stdout
    print(result.stdout)
