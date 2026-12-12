"""Day 4 safety checks: all records and decisions belong to temporary databases."""
import csv
from concurrent.futures import ThreadPoolExecutor
import io
import json
import sqlite3

import pandas as pd
from openpyxl import load_workbook
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend import database
from backend.services import governance, exports

BOLT = 'HEX BOLT M12 X 1.75 X 50 MM SS304'


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv('MATRIQ_DB_PATH', str(tmp_path / 'review.db'))
    with TestClient(app, raise_server_exceptions=False) as value:
        yield value


def seed(client, descriptions=None, category='Bolts'):
    descriptions = descriptions or [BOLT, BOLT, BOLT, BOLT.replace('304','316')]
    stream = io.StringIO(newline='')
    writer = csv.writer(stream)
    writer.writerow(['source_cpse','source_material_code','description','category','uom'])
    writer.writerows((f'CPSE-{i}',f'{i:06}',text,category,'EA') for i,text in enumerate(descriptions,1))
    assert client.post('/api/import',files={'file':('synthetic.csv',stream.getvalue())}).status_code == 201
    assert client.post('/api/normalize').status_code == 200
    rerun(client)


def rerun(client):
    result = client.post('/api/matching/run')
    assert result.status_code == 200, result.text


def pair(client, a=1, b=2):
    return next(x for x in client.get('/api/matches?limit=1000').json()['items']
                if (x['left_material_id'],x['right_material_id']) == (a,b))


def decide(client, candidate=None, action='approved', key='decision-0001', **extra):
    candidate = candidate or pair(client)['id']
    return client.post(f'/api/approvals/{candidate}/decision',json={
        'action':action,'reviewer':'Reviewer A','reason':'Synthetic manual review',
        'idempotency_key':key,**extra})


def proof(material_id, **extra):
    return {'material_id':material_id,'verified_by':'Independent inspector',
            'verified_at':'2026-01-01T00:00:00Z','reference':'SYNTHETIC-CERT-1',
            'source_quote':'Synthetic independent specification: pitch 1.75 mm',
            'verification_reason':'Independently authored synthetic fixture',
            'attributes':{'thread_pitch':{'value':'1.75','unit':'mm','source_quote':'pitch 1.75 mm'}},**extra}


def table_counts(client):
    with database.connect(app.state.db_path) as conn:
        return {t:conn.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0] for t in
                ('materials','unified_materials','source_material_mappings','approval_decisions','audit_events','code_sequences')}


def test_approval_atomic_persistent_idempotent_and_originals_preserved(client):
    seed(client)
    with database.connect(app.state.db_path) as conn:
        before = conn.execute('SELECT * FROM materials ORDER BY id').fetchall()
        before = [tuple(r) for r in before]
    response = decide(client)
    assert response.status_code == 200, response.text
    assert response.json()['created_group'] and response.json()['newly_mapped_material_ids'] == [1,2]
    assert decide(client).json()['idempotent_replay'] is True
    assert decide(client,reason='Changed request').status_code == 409
    assert table_counts(client) == dict(materials=4,unified_materials=1,source_material_mappings=2,
                                       approval_decisions=1,audit_events=1,code_sequences=1)
    database.initialize(app.state.db_path)  # Additive migration reruns preserve decisions.
    group = client.get('/api/unified-materials/1').json()
    assert group['unified_code'] == 'MAT-FST-000001'
    assert group['mapped_source_records'] == group['distinct_cpse_sources'] == 2
    assert not group['needs_revalidation']
    assert group['members'][0]['current_material']['source_material_code'] == '000001'
    assert pair(client)['review_status'] == 'approved'
    assert client.get('/api/approvals?status=approved').json()['total'] == 1
    with database.connect(app.state.db_path) as conn:
        assert [tuple(r) for r in conn.execute('SELECT * FROM materials ORDER BY id')] == before
        for table in ('approval_decisions','audit_events','source_material_mappings','unified_materials'):
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(f'DELETE FROM {table}')
        assert conn.execute('PRAGMA foreign_key_check').fetchall() == []


def test_group_addition_checks_all_members_and_terminal_approval(client):
    seed(client)
    assert decide(client).status_code == 200
    result = decide(client,pair(client,2,3)['id'],key='decision-0002')
    assert result.status_code == 200, result.text
    assert result.json()['newly_mapped_material_ids'] == [3]
    assert not result.json()['created_group']
    assert decide(client,pair(client,1,3)['id'],key='decision-0003').status_code == 200
    assert table_counts(client)['source_material_mappings'] == 3
    assert table_counts(client)['unified_materials'] == 1
    assert decide(client,action='rejected',key='reject-approved').status_code == 409
    assert decide(client,pair(client,3,4)['id'],key='conflict-0004').status_code == 409


@pytest.mark.parametrize('left,right,category',[
    (BOLT,BOLT.replace('304','316'),'Bolts'),
    ('PIPE SS304 NPS 2 SCH40','PIPE SS304 NPS 2 SCH80','Pipes'),
    ('BALL VALVE SS304 DN25 CLASS 150','BALL VALVE SS304 DN25 CLASS 300','Valves'),
    (BOLT,BOLT.replace('50 MM','60 MM'),'Bolts'),
    ('DGBB 6205 2RS C3','DGBB 6205 ZZ C3','Bearings'),
])
def test_known_conflicts_cannot_be_approved_even_with_evidence(client,left,right,category):
    seed(client,[left,right],category)
    candidate = pair(client)
    assert candidate['classification'] == 'SPECIFICATION_CONFLICT'
    response = decide(client,technical_evidence=[proof(1),proof(2)])
    assert response.status_code == 409
    assert table_counts(client)['approval_decisions'] == 0


def test_missing_specs_require_independent_supported_evidence(client):
    seed(client,[BOLT.replace(' X 1.75','')]*2)
    assert pair(client)['classification'] == 'REVIEW_REQUIRED'
    assert decide(client).status_code == 409
    assert decide(client,technical_evidence=[proof(1)]).status_code == 409
    assert decide(client,technical_evidence=[proof(1,verified_by='Reviewer A'),proof(2)]).status_code == 422
    bad = proof(1); bad['attributes']['thread_pitch']['source_quote'] = 'No pitch specified'
    assert decide(client,technical_evidence=[bad,proof(2)]).status_code == 422
    response = decide(client,technical_evidence=[proof(1),proof(2)])
    assert response.status_code == 200, response.text
    group = client.get('/api/unified-materials/1').json()
    assert group['members'][0]['technical_evidence']['reference'] == 'SYNTHETIC-CERT-1'
    assert '1.75' not in group['members'][0]['current_material']['description']


def test_known_value_cannot_be_replaced_by_verifier(client):
    seed(client)
    bad = proof(1); bad['attributes']['thread_pitch'].update(value='2',source_quote='pitch 2 mm')
    assert decide(client,technical_evidence=[bad]).status_code == 409
    assert table_counts(client)['audit_events'] == 0


def test_stale_historical_and_reprocessed_results(client):
    seed(client)
    old = pair(client)['id']
    assert decide(client).status_code == 200
    rerun(client)
    assert pair(client)['review_status'] == 'approved'  # Same exact revision survives matching reruns.
    assert decide(client,old,key='old-run-0001').status_code == 409
    assert client.post('/api/normalize',json={'reprocess':True}).status_code == 200
    assert decide(client,key='stale-run-001').status_code == 409
    assert client.get('/api/unified-materials/1').json()['needs_revalidation']
    rerun(client)
    assert pair(client)['review_status'] == 'pending'
    result = decide(client,key='reverify-0001')
    assert result.status_code == 200, result.text
    assert table_counts(client)['source_material_mappings'] == 2
    assert not client.get('/api/unified-materials/1').json()['needs_revalidation']


def test_decisions_rejection_deferral_and_paging(client):
    seed(client)
    assert decide(client,action='deferred').status_code == 200
    assert decide(client,action='rejected',key='reject-00002').status_code == 200
    assert client.get('/api/approvals?status=rejected&source=CPSE-1&limit=1').json()['total'] == 1
    assert client.get('/api/audit-log?action=deferred').json()['total'] == 1
    assert client.get('/api/audit-log?reviewer=Reviewer%20A&limit=1&offset=1').json()['total'] == 2
    assert table_counts(client)['source_material_mappings'] == 0


def test_approval_queue_filters_by_match_type(client):
    seed(client)
    everything = client.get('/api/approvals?limit=1000').json()['items']
    expected = {}
    for item in everything:
        expected[item['classification']] = expected.get(item['classification'], 0) + 1
    # The default seed has identical SS304 bolts and one SS316 bolt.
    assert {'POTENTIAL_DUPLICATE', 'SPECIFICATION_CONFLICT'} <= set(expected)
    for name, count in expected.items():
        result = client.get(f'/api/approvals?classification={name}&limit=1000').json()
        assert result['total'] == count
        assert {item['classification'] for item in result['items']} == {name}
    combined = client.get('/api/approvals?classification=POTENTIAL_DUPLICATE&status=pending&source=CPSE-1').json()
    assert combined['total'] > 0 and all(item['classification'] == 'POTENTIAL_DUPLICATE' for item in combined['items'])
    assert client.get('/api/approvals?classification=made-up').status_code == 422
    assert decide(client,key='approve-later').status_code == 200


def test_rollback_restores_sequence_and_every_publication(client,monkeypatch):
    seed(client)
    original = governance.insert_mappings
    def fail_after_insert(*args):
        original(*args)
        raise sqlite3.IntegrityError('Synthetic fault after mappings')
    with monkeypatch.context() as patch:
        patch.setattr(governance,'insert_mappings',fail_after_insert)
        assert decide(client).status_code == 500
    assert table_counts(client) == dict(materials=4,unified_materials=0,source_material_mappings=0,
                                       approval_decisions=0,audit_events=0,code_sequences=0)
    assert decide(client).status_code == 200
    assert client.get('/api/unified-materials/1').json()['unified_code'] == 'MAT-FST-000001'


def test_concurrent_same_request_commits_once(client):
    seed(client)
    candidate = pair(client)['id']
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _:decide(client,candidate),range(2)))
    assert [r.status_code for r in results] == [200,200]
    assert sorted(r.json()['idempotent_replay'] for r in results) == [False,True]
    assert table_counts(client)['audit_events'] == table_counts(client)['unified_materials'] == 1


def test_distinct_existing_groups_never_auto_merge(client):
    seed(client,[BOLT]*4)
    assert decide(client).status_code == 200
    assert decide(client,pair(client,3,4)['id'],key='group-two-001').status_code == 200
    assert decide(client,pair(client,2,3)['id'],key='merge-block-1').status_code == 409
    codes = [g['unified_code'] for g in client.get('/api/unified-materials').json()['items']]
    assert codes == ['MAT-FST-000001','MAT-FST-000002']


def test_target_group_validates_non_candidate_members(client):
    seed(client,[BOLT]*2+[BOLT.replace('304','316')]*2)
    assert decide(client).status_code == 200
    # Pair 3/4 is internally compatible, but conflicts with members 1/2.
    response = decide(client,pair(client,3,4)['id'],key='target-conflict',target_unified_id=1)
    assert response.status_code == 409
    assert table_counts(client)['source_material_mappings'] == 2


def test_actual_analytics_separates_records_pairs_and_events(client):
    empty = client.get('/api/analytics').json()
    assert empty['harmonization_coverage_pct'] is None
    seed(client)
    assert decide(client).status_code == 200
    assert decide(client,pair(client,1,4)['id'],action='rejected',key='reject-conflict').status_code == 200
    assert decide(client,pair(client,1,3)['id'],action='deferred',key='defer-review').status_code == 200
    data = client.get('/api/analytics').json()
    assert data['total_imported_source_records'] == data['normalized_source_records'] == 4
    assert data['mapped_source_records'] == 2 and data['unified_material_groups'] == 1
    assert data['harmonization_coverage_pct'] == 50
    assert data['consolidated_group_reduction'] == 1
    assert data['decisions_current_run'] == dict(pending=3,approved=1,rejected=1,deferred=1)
    assert data['historical_decision_events'] == dict(approved=1,rejected=1,deferred=1)
    assert data['group_cpse_representation'][0]['distinct_cpse_sources'] == 2
    assert data['conflict_attribute_distribution'] == [{'attribute':'material_grade','conflicting_attribute_occurrences':3}]


@pytest.mark.parametrize('dataset,expected', [('materials',4),('normalized',4),('matches',6),('conflicts',3),('unified',1),('mappings',2),('audit',1)])
@pytest.mark.parametrize('format',['csv','xlsx'])
def test_all_exports_use_actual_rows(client,dataset,expected,format):
    seed(client)
    assert decide(client).status_code == 200
    response = client.get('/api/export',params={'dataset':dataset,'format':format})
    assert response.status_code == 200, response.text[:200] if format=='csv' else response.status_code
    if format=='csv':
        frame = pd.read_csv(io.BytesIO(response.content),dtype=str,keep_default_na=False)
    else:
        frame = pd.read_excel(io.BytesIO(response.content),dtype=str,keep_default_na=False)
        book = load_workbook(io.BytesIO(response.content))
        assert book.sheetnames == ['Records','Metadata']
        assert book['Records'].freeze_panes == 'A2'
        assert not any(c.data_type=='f' for row in book['Records'] for c in row)
    assert len(frame) == expected
    assert frame['exported_at'].str.len().min() > 10
    if dataset in ('materials','normalized','mappings'):
        assert frame.iloc[0]['source_material_code'] == '000001'
    if dataset=='matches':
        assert (frame['review_status']=='approved').sum() == 1


@pytest.mark.parametrize('text',['=1+1','+CMD','-1+2','@SUM(A1:A2)','  =1+1','\t=1+1'])
def test_formula_exports_preserve_xlsx_and_neutralize_csv(client,text):
    stream=io.StringIO(); writer=csv.writer(stream)
    writer.writerow(['source_cpse','source_material_code','description'])
    writer.writerow(['Synthetic CPSE','000001',text])
    assert client.post('/api/import',files={'file':('synthetic.csv',stream.getvalue())}).status_code==201
    csv_file=client.get('/api/export?dataset=materials').content.decode('utf-8-sig')
    row=next(csv.DictReader(io.StringIO(csv_file)))
    assert row['description']=="'"+text
    book=load_workbook(io.BytesIO(client.get('/api/export?dataset=materials&format=xlsx').content))
    sheet=book['Records']; headers=[c.value for c in sheet[1]]
    cell=sheet.cell(2,headers.index('description')+1)
    assert cell.value==text and cell.data_type=='s' and cell.number_format=='@'
    assert sheet.cell(2,headers.index('source_material_code')+1).value=='000001'


def test_export_bounds_empty_headers_and_invalid_parameters(client,monkeypatch):
    for dataset in exports.DATASETS:
        response=client.get('/api/export',params={'dataset':dataset})
        assert response.status_code==200 and 'exported_at' in response.text
    assert client.get('/api/export?dataset=materials&run_id=1').status_code==422
    assert client.get('/api/export?dataset=matches&run_id=999').status_code==404
    seed(client)
    monkeypatch.setattr(exports,'MAX_EXPORT_ROWS',1)
    assert client.get('/api/export?dataset=materials').status_code==413


@pytest.mark.parametrize('change',[{'reviewer':' '},{'reason':''},{'idempotency_key':'tiny'}, {'action':'pending'}, {'unexpected':True}])
def test_invalid_decision_contract(client,change):
    seed(client)
    assert decide(client,**change).status_code==422
    assert table_counts(client)['audit_events']==0


def test_missing_resources_and_swagger(client):
    assert decide(client,999).status_code==404
    assert client.get('/api/unified-materials/999').status_code==404
    assert client.get('/api/approvals?status=made-up').status_code==422
    assert client.get('/docs').status_code==200
    paths=client.get('/openapi.json').json()['paths']
    assert '/api/approvals/{candidate_id}/decision' in paths and '/api/export' in paths


@pytest.mark.parametrize('description,category,prefix',[
    (BOLT,'Bolts','FST'),
    ('PIPE SS304 NPS 2 SCH40','Pipes','PIP'),
    ('BALL VALVE SS304 DN25 PN16','Valves','VLV'),
    ('DGBB 6205 2RS C3','Bearings','BRG'),
    ('INDUCTION MOTOR 7.5 KW 415 V 50 HZ 1440 RPM 3 PH','Motors','MTR'),
    ('CENTRIFUGAL PUMP FLOW 10 M3/H HEAD 20 M 5 KW','Pumps','PMP'),
    ('CONTACTOR 415 V 18 A 5 KW MODEL AX-12.5/4','Electrical components','ELC'),
])
def test_category_sequences_and_complete_technical_approval(client,description,category,prefix):
    seed(client,[description]*2,category)
    result=decide(client)
    assert result.status_code==200, result.text
    assert client.get('/api/unified-materials/1').json()['unified_code']==f'MAT-{prefix}-000001'


def test_generic_requires_explicit_independent_critical_schema(client):
    seed(client,['SPECIAL WIDGET MODEL AX-12']*2,'Widgets')
    assert decide(client).status_code==409
    evidence=[]
    with database.connect(app.state.db_path) as conn:
        for row in conn.execute('SELECT id,normalization_warnings FROM materials ORDER BY id'):
            evidence.append(proof(row['id'],normalized_category='Widgets',attributes={
                'model_number':{'value':'AX-12','source_quote':'Verified widget model AX-12'}},
                critical_attributes=['model_number'],resolved_warnings=json.loads(row['normalization_warnings'])))
    response=decide(client,technical_evidence=evidence)
    assert response.status_code==200,response.text
    assert client.get('/api/unified-materials/1').json()['unified_code']=='MAT-GEN-000001'


def test_approval_survives_an_application_restart(client):
    seed(client)
    assert decide(client).status_code==200
    with TestClient(app) as restarted:
        assert restarted.get('/api/audit-log').json()['total']==1
        assert restarted.get('/api/approvals?status=approved').json()['total']==1
        assert restarted.get('/api/unified-materials').json()['total']==1


def test_concurrent_distinct_approvals_share_group_without_duplicate_mapping(client):
    seed(client)
    candidates=[pair(client,1,2)['id'],pair(client,2,3)['id']]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda entry:decide(client,entry[1],key=f'concurrent-{entry[0]:04}'),enumerate(candidates)))
    assert [r.status_code for r in results]==[200,200]
    assert table_counts(client)['unified_materials']==1
    assert table_counts(client)['source_material_mappings']==3


def test_changed_existing_source_member_blocks_group_extension(client):
    seed(client)
    assert decide(client).status_code==200
    with database.connect(app.state.db_path) as conn:
        conn.execute("UPDATE materials SET description=? WHERE id=1",(BOLT.replace('304','316'),))
    assert client.post('/api/normalize',json={'reprocess':True}).status_code==200
    rerun(client)
    response=decide(client,pair(client,2,3)['id'],key='changed-member')
    assert response.status_code==409 and 'source changed' in response.text
    assert table_counts(client)['source_material_mappings']==2


def test_generic_evidence_keeps_verified_provenance(client):
    seed(client,['SPECIAL WIDGET MODEL AX-12']*2,'Widgets')
    bundles=[]
    for material_id in (1,2):
        bundle=proof(material_id,normalized_category='Widgets',critical_attributes=['model_number'])
        bundle['attributes']={'model_number':{'value':'AX-12','source_quote':'SYNTHETIC certified model AX-12'}}
        with database.connect(app.state.db_path) as conn:
            bundle['resolved_warnings']=json.loads(conn.execute('SELECT normalization_warnings FROM materials WHERE id=?',(material_id,)).fetchone()[0])
        bundles.append(bundle)
    response=decide(client,technical_evidence=bundles)
    assert response.status_code==200, response.text
    assert client.get('/api/unified-materials/1').json()['unified_code']=='MAT-GEN-000001'


def test_existing_member_source_changes_block_group_additions(client):
    seed(client)
    assert decide(client).status_code==200
    with database.connect(app.state.db_path) as conn:
        conn.execute("UPDATE materials SET description=? WHERE id=1",(BOLT+' ',))
    assert client.post('/api/normalize',json={'reprocess':True}).status_code==200
    rerun(client)
    assert decide(client,pair(client,2,3)['id'],key='source-changed-1').status_code==409
    assert client.get('/api/unified-materials/1').json()['needs_revalidation']
    assert table_counts(client)['source_material_mappings']==2


def test_different_concurrent_decisions_share_one_group(client):
    seed(client)
    candidates=[pair(client,1,2)['id'],pair(client,2,3)['id']]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses=list(pool.map(lambda x:decide(client,x,key=f'concurrent-{x:08}'),candidates))
    assert all(r.status_code==200 for r in responses)
    assert table_counts(client)['unified_materials']==1
    assert table_counts(client)['source_material_mappings']==3


def test_excel_refuses_truncation_and_body_limit(client):
    seed(client)
    with database.connect(app.state.db_path) as conn:
        conn.execute('UPDATE materials SET description=? WHERE id=1',('X'*32768,))
    assert client.get('/api/export?dataset=materials&format=xlsx').status_code==413
    assert client.get('/api/export?dataset=materials&format=csv').status_code==200
    response=client.post('/api/approvals/1/decision',content=b' '*65537,headers={'Content-Type':'application/json'})
    assert response.status_code==413


def test_evidence_time_schema_and_scope_are_validated(client):
    seed(client)
    for bad in (proof(1,verified_at='2100-01-01T00:00:00Z'),proof(1,verified_at='2020-01-01'),proof(1,verified_by='')):
        assert decide(client,technical_evidence=[bad]).status_code==422
    assert decide(client,technical_evidence=[proof(3)]).status_code==422
    assert decide(client,technical_evidence=[proof(1),proof(1)]).status_code==422


def test_catalogue_revalidation_limit_blocks_approval_safely(client,monkeypatch):
    from backend.services import matching_service
    seed(client)
    candidate=pair(client)['id']
    monkeypatch.setattr(matching_service,'MAX_CATALOGUE_RECORDS',1)
    response=decide(client,candidate)
    assert response.status_code==409 and 'safe revalidation limits' in response.text
    assert table_counts(client)['approval_decisions']==0


@pytest.mark.parametrize('description,category,name,value',[
    ('PIPE SS304 SCH40','Pipes','nominal_size','2'),
    ('BALL VALVE SS304 DN25','Valves','pressure_class','150'),
])
def test_verified_numbers_without_designation_meaning_are_not_equivalence(client,description,category,name,value):
    seed(client,[description]*2,category)
    bundles=[proof(i,attributes={name:{'value':value,'source_quote':f'Synthetic specification {value}'}}) for i in (1,2)]
    response=decide(client,technical_evidence=bundles)
    assert response.status_code==409 and 'designation system and meaning' in response.text
    assert table_counts(client)['source_material_mappings']==0


def test_nontransitive_chain_reuses_verified_member_specs(client):
    motor='INDUCTION MOTOR 7.5 KW 415 V 50 HZ 1440 RPM 3 PH'
    seed(client,[motor,motor.replace(' 415 V',''),motor.replace('415','690')],'Motors')
    evidence=proof(2,source_quote='Synthetic verified motor voltage 415 V',attributes={
        'voltage':{'value':'415','unit':'V','source_quote':'verified motor voltage 415 V'}})
    result=decide(client,technical_evidence=[evidence])
    assert result.status_code==200,result.text
    # B/C share unknown voltage in the raw matching comparison. Group membership
    # already verified B as 415 V, so it cannot become a bridge to C's 690 V.
    bc=pair(client,2,3)
    assert bc['classification']=='REVIEW_REQUIRED'
    blocked=decide(client,bc['id'],key='nontransitive-chain')
    assert blocked.status_code==409 and 'conflict' in blocked.text.lower()
    assert table_counts(client)['source_material_mappings']==2


def test_analytics_counts_and_run_staleness_share_one_snapshot(client,monkeypatch):
    """An import between the old matching read and count read must be visible."""
    from contextlib import contextmanager
    from backend.services import governance_queries
    seed(client)
    @contextmanager
    def import_before_analytics_connection(path):
        database.insert_materials(path,[{'source_cpse':'EXTRA','source_material_code':'000005',
            'description':'Synthetic extra record','category':None,'uom':None}],
            'synthetic-concurrent-import.csv','2026-01-01T00:00:00Z')
        with database.connect(path) as connection:
            yield connection
    monkeypatch.setattr(governance_queries,'connect',import_before_analytics_connection)
    result=client.get('/api/analytics')
    assert result.status_code==200,result.text
    assert result.json()['total_imported_source_records']==5
    assert result.json()['matching']['run']['stale'] is True


@pytest.mark.parametrize('format',['csv','xlsx'])
def test_audited_import_through_restart_and_exports(client,format):
    frame=pd.DataFrame([{'source_cpse':source,'source_material_code':f'{i:06}',
        'description':BOLT if i<3 else BOLT.replace('304','316'),'category':'Bolts','uom':'PCS'}
        for i,source in enumerate(['SYNTHETIC-A','SYNTHETIC-B','SYNTHETIC-C'],1)])
    if format=='csv': content=frame.to_csv(index=False).encode()
    else:
        buffer=io.BytesIO();frame.to_excel(buffer,index=False,engine='openpyxl');content=buffer.getvalue()
    result=client.post('/api/import',files={'file':(f'synthetic-e2e.{format}',content)})
    assert result.status_code==201 and result.json()['imported_count']==3
    assert client.post('/api/normalize').json()['successful']==3
    attributes=client.get('/api/materials/1/attributes').json()['extracted_attributes']
    assert attributes['thread_pitch']['value']=='1.75'
    assert attributes['length']['value']=='50' and attributes['thread_diameter']['value']=='12'
    assert attributes['thread_pitch']['evidence'][0]['text'] in BOLT
    rerun(client)
    assert decide(client,pair(client,1,3)['id'],key='direct-conflict-block').status_code==409
    assert decide(client).status_code==200
    original=client.get('/api/materials').json()
    # Exercise a complete new FastAPI lifespan, preserving the same temporary DB.
    with TestClient(app,raise_server_exceptions=False) as restarted:
        assert restarted.get('/api/materials').json()==original
        assert restarted.get('/api/unified-materials/1').json()['unified_code']=='MAT-FST-000001'
        assert restarted.get('/api/audit-log').json()['total']==1
        analytics=restarted.get('/api/analytics').json()
        assert analytics['mapped_source_records']==2 and analytics['total_imported_source_records']==3
        assert analytics['matching']['candidate_count']==3 and analytics['decisions_current_run']['approved']==1
        for dataset in exports.DATASETS:
            for output in ('csv','xlsx'):
                downloaded=restarted.get('/api/export',params={'dataset':dataset,'format':output})
                assert downloaded.status_code==200
                exported=(pd.read_csv if output=='csv' else pd.read_excel)(io.BytesIO(downloaded.content),dtype=str,keep_default_na=False)
                assert len(exported)=={'materials':3,'normalized':3,'matches':3,'conflicts':2,'unified':1,'mappings':2,'audit':1}[dataset]
                if 'source_material_code' in exported:
                    assert exported.iloc[0]['source_material_code']=='000001'
