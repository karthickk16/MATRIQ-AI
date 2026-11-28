"""Startup configuration regressions; never use the real database or credentials."""
import json
from pathlib import Path
import secrets
import subprocess
import sys

import pytest
from backend.access import AccessSettings


@pytest.fixture
def render_env(tmp_path,monkeypatch):
    for name in ('MATRIQ_ACCESS_MODE','MATRIQ_SYNTHETIC_DEMO','MATRIQ_DEMO_USERNAME',
        'MATRIQ_DEMO_PASSWORD','MATRIQ_PUBLIC_ORIGIN','MATRIQ_DB_PATH',
        'MATRIQ_WRITE_REQUESTS_PER_MINUTE','MATRIQ_EXPORTS_PER_MINUTE','RENDER','RENDER_SERVICE_ID','RENDER_EXTERNAL_URL'):
        monkeypatch.delenv(name,raising=False)
    values={'RENDER':'true','RENDER_EXTERNAL_URL':'https://synthetic.example',
        'MATRIQ_ACCESS_MODE':'protected','MATRIQ_SYNTHETIC_DEMO':'true',
        'MATRIQ_DEMO_PASSWORD':secrets.token_urlsafe(32),'MATRIQ_DB_PATH':str(tmp_path/'demo.db')}
    for key,value in values.items():monkeypatch.setenv(key,value)
    return tmp_path/'demo.db'


@pytest.mark.parametrize('name,value,expected',[
    ('MATRIQ_ACCESS_MODE','off','MATRIQ_ACCESS_MODE'),
    ('MATRIQ_SYNTHETIC_DEMO','True','MATRIQ_SYNTHETIC_DEMO'),
    ('MATRIQ_SYNTHETIC_DEMO',' true ','MATRIQ_SYNTHETIC_DEMO'),
    ('MATRIQ_DEMO_USERNAME','contains space','MATRIQ_DEMO_USERNAME'),
    ('MATRIQ_DEMO_USERNAME','x'*81,'MATRIQ_DEMO_USERNAME'),
    ('MATRIQ_DEMO_PASSWORD','','MATRIQ_DEMO_PASSWORD'),
    ('MATRIQ_DEMO_PASSWORD','x'*23,'MATRIQ_DEMO_PASSWORD'),
    ('MATRIQ_DEMO_PASSWORD',' '+'x'*32,'MATRIQ_DEMO_PASSWORD'),
    ('MATRIQ_DEMO_PASSWORD','x'*32+'\n','MATRIQ_DEMO_PASSWORD'),
    ('MATRIQ_DEMO_PASSWORD','é'*257,'MATRIQ_DEMO_PASSWORD'),
    ('MATRIQ_PUBLIC_ORIGIN','https://user:pass@synthetic.example','MATRIQ_PUBLIC_ORIGIN'),
    ('MATRIQ_PUBLIC_ORIGIN','https://synthetic.example/api','MATRIQ_PUBLIC_ORIGIN'),
    ('MATRIQ_PUBLIC_ORIGIN','https://synthetic.example?x=1','MATRIQ_PUBLIC_ORIGIN'),
    ('MATRIQ_PUBLIC_ORIGIN','http://synthetic.example','HTTPS'),
    ('MATRIQ_DB_PATH','','absolute MATRIQ_DB_PATH'),
    ('MATRIQ_DB_PATH','data/demo.db','absolute MATRIQ_DB_PATH'),
    ('MATRIQ_WRITE_REQUESTS_PER_MINUTE','0','MATRIQ_WRITE_REQUESTS_PER_MINUTE'),
    ('MATRIQ_WRITE_REQUESTS_PER_MINUTE','121','MATRIQ_WRITE_REQUESTS_PER_MINUTE'),
    ('MATRIQ_EXPORTS_PER_MINUTE','not-an-integer','MATRIQ_EXPORTS_PER_MINUTE'),
])
def test_invalid_render_values_fail_without_creating_database(render_env,monkeypatch,name,value,expected):
    monkeypatch.setenv(name,value)
    with pytest.raises(ValueError,match=expected):AccessSettings.from_environment()
    assert not render_env.exists()


def test_valid_minimum_secret_and_render_origin_fallback(render_env,monkeypatch):
    monkeypatch.setenv('MATRIQ_DEMO_PASSWORD','x'*24)
    settings=AccessSettings.from_environment()
    assert settings.protected and settings.origin=='https://synthetic.example'
    assert settings.write_limit==settings.export_limit==20
    assert not render_env.exists()  # Validation alone never initializes storage.


def test_render_protected_real_http_startup_and_synthetic_import():
    root=Path(__file__).resolve().parents[1]
    result=subprocess.run([sys.executable,str(root/'scripts/verify_render_startup.py')],cwd=root,
        capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=90)
    assert result.returncode==0,result.stderr
    report=json.loads(result.stdout)
    assert report['temporary_generated_secret'] and not report['secret_disclosed']
    assert report['initial_material_count']==0
    assert report['explicitly_imported_records']==report['normalized_records']==report['records_after_restart']==100
    assert report['original_values_preserved'] and report['synthetic_csv_xlsx_equal']
