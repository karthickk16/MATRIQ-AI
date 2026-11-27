"""Protected demo access uses disposable SQLite databases and no real secrets."""
import base64
import io
from pathlib import Path
import sqlite3

import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend.access import AccessSettings

SECRET='synthetic-test-password-with-32-characters'
AUTH=('demo',SECRET)


@pytest.fixture
def protected(tmp_path,monkeypatch):
    path=tmp_path/'protected.db'
    monkeypatch.setenv('MATRIQ_DB_PATH',str(path))
    monkeypatch.setenv('MATRIQ_ACCESS_MODE','protected')
    monkeypatch.setenv('MATRIQ_DEMO_USERNAME','demo')
    monkeypatch.setenv('MATRIQ_DEMO_PASSWORD',SECRET)
    monkeypatch.setenv('MATRIQ_SYNTHETIC_DEMO','true')
    monkeypatch.setenv('MATRIQ_PUBLIC_ORIGIN','https://demo.example')
    with TestClient(app,base_url='https://demo.example',client=('203.0.113.10',41000)) as client:
        yield client,path


@pytest.mark.parametrize('method,path',[
    ('GET','/'),('GET','/static/app.js'),('GET','/api/materials'),('GET','/api/analytics'),
    ('GET','/api/audit-log'),('GET','/api/unified-materials'),('GET','/api/export?dataset=materials'),
    ('GET','/docs'),('GET','/openapi.json'),('POST','/api/import'),('POST','/api/normalize'),
    ('POST','/api/matching/run'),('POST','/api/approvals/1/decision')])
def test_anonymous_cannot_read_or_modify_demo(protected,method,path):
    client,db=protected
    response=client.request(method,path)
    assert response.status_code==401
    assert response.headers['www-authenticate'].startswith('Basic ')
    assert response.headers['cache-control']=='no-store'
    with sqlite3.connect(db) as connection:
        for table in ('materials','matching_runs','approval_decisions','audit_events','unified_materials'):
            assert connection.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]==0


@pytest.mark.parametrize('authorization',['Bearer token','Basic broken','Basic !!!',
    'Basic '+base64.b64encode(b'demo:wrong').decode(),'Basic '+base64.b64encode(b'other:wrong').decode()])
def test_malformed_and_wrong_credentials_are_denied(protected,authorization):
    client,_=protected
    assert client.get('/api/materials',headers={'Authorization':authorization}).status_code==401


def test_authenticated_full_workflow_and_export(protected):
    client,_=protected
    assert client.get('/api/health').json()=={'status':'ok'}
    for path in ('/','/static/governance.js','/api/analytics','/docs'):
        response=client.get(path,auth=AUTH)
        assert response.status_code==200
        assert response.headers['cache-control']=='no-store'
        assert response.headers['x-content-type-options']=='nosniff'
        assert SECRET not in response.text
    csv=('source_cpse,source_material_code,description,category,uom\n'
         'SYNTHETIC-A,000001,HEX BOLT M12 X 1.75 X 50 MM SS304,Bolts,EA\n'
         'SYNTHETIC-B,000002,HEX BOLT M12 X 1.75 X 50 MM SS304,Bolts,EA\n')
    response=client.post('/api/import',auth=AUTH,files={'file':('synthetic.csv',csv)},headers={'Origin':'https://demo.example'})
    assert response.status_code==201
    assert client.post('/api/normalize',auth=AUTH).json()['successful']==2
    assert client.post('/api/matching/run',auth=AUTH).status_code==200
    pair=client.get('/api/approvals',auth=AUTH).json()['items'][0]
    receipt=client.post(f"/api/approvals/{pair['id']}/decision",auth=AUTH,json={
        'action':'approved','reviewer':'Synthetic reviewer','reason':'Audited compatible fixture',
        'idempotency_key':'protected-approval-0001'})
    assert receipt.status_code==200,receipt.text
    assert client.get('/api/unified-materials',auth=AUTH).json()['items'][0]['unified_code']=='MAT-FST-000001'
    assert client.get('/api/audit-log',auth=AUTH).json()['total']==1
    for format in ('csv','xlsx'):
        output=client.get('/api/export',auth=AUTH,params={'dataset':'mappings','format':format})
        assert output.status_code==200 and len(output.content)>20
    assert client.get('/api/analytics',auth=AUTH).json()['mapped_source_records']==2


@pytest.mark.parametrize('origin',['https://evil.example','null','http://demo.example'])
def test_cross_origin_writes_are_blocked_even_with_valid_login(protected,origin):
    client,_=protected
    response=client.post('/api/normalize',auth=AUTH,headers={'Origin':origin},json={})
    assert response.status_code==403
    assert client.get('/api/export?dataset=materials',auth=AUTH,headers={'Origin':origin}).status_code==403
    assert client.get('/api/export?dataset=materials',auth=AUTH,headers={'Sec-Fetch-Site':'cross-site'}).status_code==403
    assert client.post('/api/normalize',auth=AUTH,headers={'Origin':'https://demo.example'},json={}).status_code==200


def test_host_spoofing_and_forwarded_headers_do_not_bypass_access(protected):
    client,_=protected
    assert client.get('/api/materials',auth=AUTH,headers={'Host':'evil.example'}).status_code==400
    assert client.get('/api/materials',headers={'X-Forwarded-For':'127.0.0.1','X-Forwarded-Proto':'https'}).status_code==401
    insecure=client.get('http://demo.example/api/materials',auth=AUTH,headers={'X-Forwarded-Proto':'https'})
    assert insecure.status_code==400 and 'www-authenticate' not in insecure.headers
    valid='Basic '+base64.b64encode(('demo:'+SECRET).encode()).decode()
    assert client.get('/api/materials',headers=[('Authorization',valid),('Authorization','Basic bad')]).status_code==401


def test_default_local_mode_blocks_non_loopback_transport(tmp_path,monkeypatch):
    for name in ('RENDER','RENDER_SERVICE_ID','MATRIQ_DEMO_PASSWORD'):
        monkeypatch.delenv(name,raising=False)
    monkeypatch.setenv('MATRIQ_ACCESS_MODE','auto')
    monkeypatch.setenv('MATRIQ_DB_PATH',str(tmp_path/'local.db'))
    with TestClient(app,client=('203.0.113.20',30000)) as remote:
        assert remote.get('/api/materials').status_code==403
        assert remote.post('/api/import',headers={'X-Forwarded-For':'127.0.0.1'}).status_code==403
        assert remote.get('/api/health').status_code==200
    with TestClient(app,client=('127.0.0.1',30000)) as local:
        assert local.get('/api/materials').status_code==200
        assert local.get('/api/materials',headers={'Host':'evil.example'}).status_code==400


def test_render_missing_credentials_fails_before_database_initialization(tmp_path,monkeypatch):
    path=tmp_path/'must-not-create.db'
    monkeypatch.setenv('MATRIQ_DB_PATH',str(path))
    monkeypatch.setenv('RENDER','true')
    monkeypatch.setenv('MATRIQ_ACCESS_MODE','auto')
    monkeypatch.delenv('MATRIQ_DEMO_PASSWORD',raising=False)
    monkeypatch.delenv('MATRIQ_SYNTHETIC_DEMO',raising=False)
    with pytest.raises(ValueError,match='MATRIQ_SYNTHETIC_DEMO'):
        with TestClient(app):pass
    assert not path.exists()


def test_render_cannot_downgrade_to_local_or_weak_secret(monkeypatch):
    monkeypatch.setenv('RENDER','true')
    monkeypatch.setenv('MATRIQ_SYNTHETIC_DEMO','true')
    monkeypatch.setenv('MATRIQ_ACCESS_MODE','auto')
    monkeypatch.setenv('MATRIQ_PUBLIC_ORIGIN','https://demo.example')
    monkeypatch.setenv('MATRIQ_DEMO_PASSWORD','short')
    with pytest.raises(ValueError,match='MATRIQ_DEMO_PASSWORD'):AccessSettings.from_environment()
    monkeypatch.setenv('MATRIQ_ACCESS_MODE','off')
    with pytest.raises(ValueError,match='MATRIQ_ACCESS_MODE'):AccessSettings.from_environment()
    monkeypatch.setenv('MATRIQ_ACCESS_MODE','protected')
    monkeypatch.setenv('MATRIQ_DEMO_PASSWORD',SECRET)
    monkeypatch.setenv('MATRIQ_PUBLIC_ORIGIN','http://demo.example')
    with pytest.raises(ValueError,match='HTTPS'):AccessSettings.from_environment()


def test_protected_demo_login_write_and_export_limits(protected,monkeypatch):
    from dataclasses import replace
    client,_=protected
    app.state.access_settings=replace(app.state.access_settings,write_limit=1,export_limit=1)
    assert client.post('/api/normalize',auth=AUTH).status_code==200
    limited=client.post('/api/normalize',auth=AUTH)
    assert limited.status_code==429 and limited.headers['Retry-After']=='60'
    assert client.get('/api/export?dataset=materials',auth=AUTH).status_code==200
    assert client.get('/api/export?dataset=materials',auth=AUTH).status_code==429
    assert [client.get('/api/analytics').status_code for _ in range(11)]==[401]*10+[429]


def test_health_fails_safely_if_storage_disappears(protected,tmp_path):
    client,_=protected
    original=app.state.db_path
    missing=tmp_path/'unavailable.db'
    app.state.db_path=missing
    try:
        response=client.get('/api/health')
        assert response.status_code==503 and response.json()=={'status':'unavailable'}
        assert not missing.exists() and str(missing) not in response.text
    finally:app.state.db_path=original


def test_protected_demo_bounds_concurrent_import_jobs(protected,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Condition,Event
    import importlib
    main=importlib.import_module('backend.main')
    client,db=protected
    parse=main.parse_materials;release=Event();condition=Condition();entered=0
    def delayed_parse(*args):
        nonlocal entered
        with condition:
            entered+=1;condition.notify_all()
        assert release.wait(10)
        return parse(*args)
    monkeypatch.setattr(main,'parse_materials',delayed_parse)
    def send():return client.post('/api/import',auth=AUTH,files={'file':('synthetic.csv',
        'source_cpse,source_material_code,description\nSYNTHETIC-A,001,HEX BOLT M12 SS304')})
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(send) for _ in range(2)]
        try:
            with condition:assert condition.wait_for(lambda:entered==2,timeout=5)
            assert send().status_code==429
        finally:release.set()
        assert [future.result().status_code for future in futures]==[201,201]
    with sqlite3.connect(db) as connection:
        assert connection.execute('SELECT COUNT(*) FROM materials').fetchone()[0]==2


def test_render_requires_explicit_absolute_database_path(tmp_path,monkeypatch):
    monkeypatch.setenv('RENDER','true')
    monkeypatch.setenv('MATRIQ_ACCESS_MODE','protected')
    monkeypatch.setenv('MATRIQ_SYNTHETIC_DEMO','true')
    monkeypatch.setenv('MATRIQ_DEMO_PASSWORD',SECRET)
    monkeypatch.setenv('MATRIQ_PUBLIC_ORIGIN','https://demo.example')
    monkeypatch.setenv('MATRIQ_DB_PATH','data/ephemeral.db')
    with pytest.raises(ValueError,match='absolute MATRIQ_DB_PATH'):AccessSettings.from_environment()
    monkeypatch.setenv('MATRIQ_DB_PATH',str(tmp_path/'persistent-demo.db'))
    assert AccessSettings.from_environment().protected
