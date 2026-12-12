"""Exercise Render-style protected startup with an isolated synthetic SQLite DB.

Generates a temporary secret in memory, trusts only a loopback proxy simulation,
and emits status/counts only. It never reads Render secrets or opens the live DB.
"""
from contextlib import contextmanager
import json
import os
import platform
from pathlib import Path
import secrets
import socket
import sys
import tempfile
import threading
import time
from unittest.mock import patch

# Bound native numerical worker allocations in this disposable probe, matching
# the low-resource Render demo configuration, before Pandas/NumPy are imported.
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
os.environ.setdefault('OMP_NUM_THREADS', '1')

import httpx
import uvicorn

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend.services.importer import parse_materials


@contextmanager
def serve():
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0));listener.listen()
        port=listener.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config('backend.main:app',log_level='warning',
            access_log=False,proxy_headers=True,forwarded_allow_ips='127.0.0.1'))
        thread=threading.Thread(target=server.run,kwargs={'sockets':[listener]},daemon=True)
        thread.start()
        try:
            # The actual TCP connection is local HTTP; the trusted-proxy headers
            # represent HTTPS termination without claiming a native Linux/TLS run.
            with httpx.Client(base_url=f'http://127.0.0.1:{port}',timeout=10,
                headers={'Host':'synthetic-render.example','X-Forwarded-Proto':'https'}) as client:
                for _ in range(100):
                    if not thread.is_alive():raise RuntimeError('Temporary startup failed.')
                    try:
                        if client.get('/api/health').status_code==200:break
                    except httpx.TransportError:pass
                    time.sleep(0.1)
                else:raise RuntimeError('Temporary startup did not become ready.')
                yield client
        finally:
            server.should_exit=True;thread.join(timeout=10)
            if thread.is_alive():server.force_exit=True;thread.join(timeout=5)
            if thread.is_alive():raise RuntimeError('Temporary server did not stop cleanly.')


def verify(ephemeral=False):
    metadata=json.loads((ROOT/'data/DATASET_METADATA.json').read_text(encoding='utf-8'))
    if metadata.get('synthetic') is not True:raise ValueError('Only declared synthetic fixtures may be used.')
    csv=(ROOT/'data/sample_materials.csv').read_bytes()
    xlsx=(ROOT/'data/sample_materials.xlsx').read_bytes()
    parsed=parse_materials(csv,'sample.csv')
    if parsed!=parse_materials(xlsx,'sample.xlsx'):raise ValueError('Synthetic CSV/XLSX fixtures differ.')
    secret=secrets.token_urlsafe(32)
    report={'scope':'Real HTTP with trusted loopback proxy simulation; not an actual Render deployment or TLS termination test.',
            'host_platform':platform.system(),'python':platform.python_version(),
            'temporary_generated_secret':True,'secret_disclosed':False,'synthetic_csv_xlsx_equal':True}
    with tempfile.TemporaryDirectory(prefix='matriq-render-startup-') as temporary:
        configuration={'RENDER':'true','RENDER_SERVICE_ID':'synthetic-local-simulation',
            'RENDER_EXTERNAL_URL':'https://synthetic-render.example',
            'MATRIQ_ACCESS_MODE':'protected','MATRIQ_SYNTHETIC_DEMO':'true',
            'MATRIQ_DEMO_USERNAME':'synthetic-operator','MATRIQ_DEMO_PASSWORD':secret,
            'MATRIQ_DB_PATH':str(Path(temporary)/'isolated'/'demo.db')}
        if ephemeral:
            configuration['MATRIQ_EPHEMERAL_DEMO']='true'
        # Remove any inherited MATRIQ/Render settings; no user secret is reused.
        environment={k:v for k,v in os.environ.items() if not k.startswith(('MATRIQ_','RENDER'))}
        with patch.dict(os.environ,{**environment,**configuration},clear=True):
            auth=('synthetic-operator',secret)
            with serve() as client:
                report['health']=client.get('/api/health').json()
                report['anonymous_materials_status']=client.get('/api/materials').status_code
                report['wrong_login_status']=client.get('/api/materials',auth=('synthetic-operator','wrong')).status_code
                report['authenticated_materials_status']=client.get('/api/materials',auth=auth).status_code
                report['initial_material_count']=client.get('/api/stats',auth=auth).json()['total_materials']
                assert report['health']=={'status':'ok'}
                assert report['anonymous_materials_status']==report['wrong_login_status']==401
                assert report['authenticated_materials_status']==200 and report['initial_material_count']==(len(parsed) if ephemeral else 0)
                runtime=client.get('/api/runtime',auth=auth)
                assert runtime.status_code==200 and runtime.json()['ephemeral_storage'] is ephemeral
                report['ephemeral_storage']=ephemeral
                report['automatically_seeded_records']=report['initial_material_count']
                for path in ('/','/static/app.js','/static/governance.js','/static/style.css'):
                    assert client.get(path,auth=auth).status_code==200
                report['static_assets_verified']=True
                report['explicitly_imported_records']=0
                if not ephemeral:
                    imported=client.post('/api/import',auth=auth,files={'file':('synthetic-sample.csv',csv)})
                    assert imported.status_code==201
                    report['explicitly_imported_records']=imported.json()['imported_count']
                records=client.get('/api/materials?limit=1000',auth=auth).json()
                keys=('source_cpse','source_material_code','description','category','uom')
                assert [{k:row[k] for k in keys} for row in records]==parsed
                report['original_values_preserved']=True
                normalized=client.post('/api/normalize',auth=auth).json()
                assert normalized['successful']==len(parsed)
                report['normalized_records']=normalized['successful']
            with serve() as restarted:
                report['restart_health']=restarted.get('/api/health').json()
                report['records_after_restart']=restarted.get('/api/stats',auth=auth).json()['total_materials']
                assert report['records_after_restart']==len(parsed)
    return report


if __name__=='__main__':print(json.dumps(verify('--ephemeral' in sys.argv[1:]),indent=2))
