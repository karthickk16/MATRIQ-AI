"""Explicit Free-demo storage, seeding, security and workflow regressions."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from backend import database
from backend.access import AccessSettings
from backend.main import app
from backend.runtime import startup_diagnostics


@pytest.fixture
def demo(tmp_path, monkeypatch):
    for key in ('RENDER','RENDER_SERVICE_ID','RENDER_EXTERNAL_URL'):
        monkeypatch.delenv(key,raising=False)
    secret=secrets.token_urlsafe(32)
    values={'RENDER':'true','RENDER_EXTERNAL_URL':'https://synthetic.example',
        'MATRIQ_ACCESS_MODE':'protected','MATRIQ_SYNTHETIC_DEMO':'true',
        'MATRIQ_EPHEMERAL_DEMO':'true','MATRIQ_DEMO_USERNAME':'demo',
        'MATRIQ_DEMO_PASSWORD':secret,'MATRIQ_DB_PATH':str(tmp_path/'ephemeral.db')}
    for key,value in values.items():monkeypatch.setenv(key,value)
    monkeypatch.delenv('MATRIQ_PUBLIC_ORIGIN',raising=False)
    return tmp_path/'ephemeral.db',('demo',secret)


def test_seed_once_and_preserve_originals_on_restart(demo):
    path,auth=demo
    from backend.services.demo_seed import load_synthetic_fixture
    expected=load_synthetic_fixture()
    for _ in range(2):
        with TestClient(app,base_url='https://synthetic.example') as client:
            assert client.get('/api/health').json()=={'status':'ok'}
            assert client.get('/api/runtime').status_code==401
            assert client.get('/api/materials',auth=('demo','wrong')).status_code==401
            runtime=client.get('/api/runtime',auth=auth).json()
            assert runtime['ephemeral_storage'] and runtime['data_may_reset']
            assert 'may reset' in runtime['message']
            rows=client.get('/api/materials?limit=1000',auth=auth).json()
            assert [{key:row[key] for key in expected[0]} for row in rows]==expected
            assert len(rows)==100


def test_default_path_is_isolated_temporary_storage(demo,monkeypatch,tmp_path):
    monkeypatch.delenv('MATRIQ_DB_PATH')
    monkeypatch.setattr('backend.runtime.tempfile.gettempdir',lambda:str(tmp_path))
    assert AccessSettings.from_environment().ephemeral_demo
    assert database.get_db_path()==tmp_path/'matriq-demo'/'matriq.db'


@pytest.mark.parametrize('value',['TRUE','','yes'])
def test_invalid_opt_in_fails_closed(demo,monkeypatch,value):
    monkeypatch.setenv('MATRIQ_EPHEMERAL_DEMO',value)
    with pytest.raises(ValueError,match='MATRIQ_EPHEMERAL_DEMO'):AccessSettings.from_environment()
    assert not demo[0].exists()


@pytest.mark.parametrize('change',[('MATRIQ_SYNTHETIC_DEMO','false'),('MATRIQ_DEMO_PASSWORD','short'),
    ('MATRIQ_PUBLIC_ORIGIN','http://synthetic.example'),('MATRIQ_DB_PATH','data/demo.db')])
def test_ephemeral_mode_preserves_security_validation(demo,monkeypatch,change):
    monkeypatch.setenv(*change)
    with pytest.raises(ValueError):AccessSettings.from_environment()
    assert not demo[0].exists()


def test_unprotected_ephemeral_mode_is_rejected(demo,monkeypatch):
    for key in ('RENDER','RENDER_SERVICE_ID','MATRIQ_DEMO_PASSWORD'):monkeypatch.delenv(key,raising=False)
    monkeypatch.setenv('MATRIQ_ACCESS_MODE','auto')
    with pytest.raises(ValueError,match='requires protected mode'):AccessSettings.from_environment()


def test_ephemeral_path_cannot_target_workspace_database(demo,monkeypatch):
    root=Path(__file__).resolve().parents[1]
    monkeypatch.setenv('MATRIQ_DB_PATH',str(root/'data/matriq.db'))
    with pytest.raises(ValueError,match='temporary directory'):AccessSettings.from_environment()


@pytest.mark.parametrize('with_record',[False,True])
def test_existing_database_is_never_seeded(demo,with_record):
    path,_=demo
    database.initialize(path)
    if with_record:
        database.insert_materials(path,[{'source_cpse':'Synthetic','source_material_code':'0001',
            'description':'Original 1/2 M12-X','category':None,'uom':None}],'original.csv','original-time')
    assert database.initialize(path,seed_demo=True)==0
    assert database.get_stats(path)['total_materials']==int(with_record)


def test_concurrent_initialization_seeds_one_catalogue(demo):
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:database.initialize(demo[0],seed_demo=True),range(2)))
    assert sorted(results)==[0,100]
    assert database.get_stats(demo[0])['total_materials']==100


def test_seed_failure_rolls_back_and_retry_succeeds(demo,monkeypatch):
    from backend.services import demo_seed
    original=demo_seed.load_synthetic_fixture
    def fail():raise ValueError('Synthetic fixture fault')
    monkeypatch.setattr(demo_seed,'load_synthetic_fixture',fail)
    with pytest.raises(ValueError,match='fixture fault'):database.initialize(demo[0],seed_demo=True)
    with sqlite3.connect(demo[0]) as db:
        assert db.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]==0
    monkeypatch.setattr(demo_seed,'load_synthetic_fixture',original)
    assert database.initialize(demo[0],seed_demo=True)==100


def test_diagnostics_precede_failure_without_secret(demo,monkeypatch,caplog):
    password=demo[1][1]+'\n'
    monkeypatch.setenv('MATRIQ_DEMO_PASSWORD',password)
    info=startup_diagnostics()
    assert info['password_characters']==len(password)
    assert info['password_utf8_bytes']==len(password.encode())
    assert info['password_has_outer_whitespace'] is True
    assert info['variables_present']['MATRIQ_DEMO_PASSWORD'] is True
    with pytest.raises(ValueError,match='MATRIQ_DEMO_PASSWORD'):
        with TestClient(app):pass
    assert 'MATRIQ startup diagnostics' in caplog.text
    assert demo[1][1] not in caplog.text
    assert not demo[0].exists()


def test_authenticated_seeded_end_to_end_workflow(demo):
    path,auth=demo
    with TestClient(app,base_url='https://synthetic.example') as client:
        csv=('source_cpse,source_material_code,description,category,uom\n'
             'SYNTHETIC-AUDIT-A,000101,HEX BOLT M12 X 1.75 X 50 MM SS304,Bolts,EA\n'
             'SYNTHETIC-AUDIT-B,000102,HEX BOLT M12 X 1.75 X 50 MM SS304,Bolts,EA\n')
        assert client.post('/api/import',auth=auth,files={'file':('synthetic.csv',csv)}).status_code==201
        assert client.post('/api/normalize',auth=auth).json()['successful']==102
        assert client.post('/api/matching/run',auth=auth).status_code==200
        pairs=client.get('/api/matches?source=SYNTHETIC-AUDIT-A&limit=1000',auth=auth).json()['items']
        pair=next(p for p in pairs if (p['left_material_id'],p['right_material_id'])==(101,102))
        decision=client.post(f"/api/approvals/{pair['id']}/decision",auth=auth,json={
            'action':'approved','reviewer':'Synthetic operator','reason':'Complete compatible authored specifications',
            'idempotency_key':'ephemeral-demo-approval-01'})
        assert decision.status_code==200,decision.text
        assert client.get('/api/unified-materials',auth=auth).json()['total']==1
        assert client.get('/api/analytics',auth=auth).json()['mapped_source_records']==2
        assert client.get('/api/audit-log',auth=auth).json()['total']==1
        for format in ('csv','xlsx'):
            exported=client.get(f'/api/export?dataset=mappings&format={format}',auth=auth)
            assert exported.status_code==200 and len(exported.content)>20
        assert client.post('/api/normalize',auth=auth,headers={'Origin':'https://evil.example'}).status_code==403
    with TestClient(app,base_url='https://synthetic.example') as restarted:
        assert restarted.get('/api/stats',auth=auth).json()['total_materials']==102
        assert restarted.get('/api/unified-materials',auth=auth).json()['total']==1


def test_exact_render_ephemeral_real_http_simulation():
    root=Path(__file__).resolve().parents[1]
    result=subprocess.run([sys.executable,str(root/'scripts/verify_render_startup.py'),'--ephemeral'],
        cwd=root,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=90)
    assert result.returncode==0,result.stderr
    report=json.loads(result.stdout)
    assert report['ephemeral_storage'] and not report['secret_disclosed']
    assert report['automatically_seeded_records']==report['records_after_restart']==100
    assert report['explicitly_imported_records']==0


def test_real_browser_ephemeral_notice():
    root=Path(__file__).resolve().parents[1]
    result=subprocess.run([sys.executable,str(root/'scripts/run_frontend_tests.py'),'--ephemeral'],
        cwd=root,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=180)
    assert result.returncode==0,result.stdout+result.stderr
    assert 'PASS' in result.stdout
