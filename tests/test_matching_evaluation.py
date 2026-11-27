"""Audit calculations, provenance, grouping, runtime freshness and query plans."""

from copy import deepcopy
import csv
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from backend import database
from backend.main import app
from backend.services import matching_service
from backend.services.matching_evaluation import grouped_partition, summarize_cases, validate_labels

ROOT = Path(__file__).resolve().parents[1]


def labels():
    with (ROOT / 'data/ground_truth_pairs.csv').open(encoding='utf-8', newline='') as stream:
        return list(csv.DictReader(stream))


def records():
    with (ROOT / 'data/sample_materials.csv').open(encoding='utf-8', newline='') as stream:
        return list(csv.DictReader(stream))


def test_metrics_hand_calculated_include_review_and_retrieval_misses():
    cases = [dict(pair_id='1',authored_label='equivalent',classification='POTENTIAL_DUPLICATE'),
             dict(pair_id='2',authored_label='conflicting',classification='POTENTIAL_DUPLICATE'),
             dict(pair_id='3',authored_label='equivalent',classification='NOT_RETRIEVED'),
             dict(pair_id='4',authored_label='conflicting',classification='REVIEW_REQUIRED')]
    metrics = summarize_cases(cases)
    assert metrics['duplicate_recommendations'] == dict(true_positives=1,false_positives=1,false_negatives=1,true_negatives=1,precision=0.5,recall=0.5,f1=0.5)
    assert metrics['retrieval']['labelled_pair_coverage'] == 0.75
    assert metrics['retrieval']['equivalent_pair_retrieval_recall'] == 0.5
    assert metrics['manual_review'] == {'equivalent':0, 'conflicting':1}


def test_zero_denominators_remain_undefined_not_perfect():
    empty = summarize_cases([])
    assert all(empty['duplicate_recommendations'][key] is None for key in ('precision','recall','f1'))
    result = summarize_cases([dict(pair_id='1',authored_label='equivalent',classification='REVIEW_REQUIRED')])
    assert result['duplicate_recommendations']['precision'] is None
    assert result['duplicate_recommendations']['recall'] == result['duplicate_recommendations']['f1'] == 0


@pytest.mark.parametrize('change', ['unknown_label', 'invalid_prediction', 'duplicate_id'])
def test_metric_schema_rejects_unverified_or_duplicate_inputs(change):
    cases = [dict(pair_id='1',authored_label='equivalent',classification='REVIEW_REQUIRED')]
    if change == 'unknown_label': cases[0]['authored_label'] = 'unlabelled'
    if change == 'invalid_prediction': cases[0]['classification'] = 'APPROVED'
    if change == 'duplicate_id': cases.append(cases[0].copy())
    with pytest.raises(ValueError): summarize_cases(cases)


def test_partition_is_deterministic_group_disjoint_and_not_claimed_blind():
    authored = labels()
    validate_labels(authored, records())
    before = deepcopy(authored)
    partition = grouped_partition(authored)
    assert partition == grouped_partition(authored)
    assert authored == before
    assert len(partition['groups']) == 8
    left, right = partition['threshold_development'], partition['retrospective_grouped_evaluation']
    assert len(left['members']) == len(right['members']) == 20
    assert len(left['pair_ids']) == len(right['pair_ids']) == 16
    assert not set(left['members']) & set(right['members'])
    assert set(left['pair_ids']) | set(right['pair_ids']) == {p['pair_id'] for p in authored}
    assert partition['genuinely_unseen_holdout'] is False


def test_insufficient_group_count_is_reported_without_inventing_split():
    partition = grouped_partition(labels()[:4])
    assert not partition['available'] and partition['genuinely_unseen_holdout'] is False
    assert 'threshold_development' not in partition


@pytest.mark.parametrize('change', ['bad_origin','missing_record','reverse_duplicate','self_pair'])
def test_authored_label_integrity_is_validated(change):
    authored = labels()
    if change == 'bad_origin': authored[0]['label_origin'] = 'engine_prediction'
    elif change == 'missing_record': authored[0]['left_source_cpse'] = 'UNKNOWN'
    elif change == 'reverse_duplicate':
        pair = authored[0].copy(); pair['pair_id'] = 'reverse'
        for suffix in ('source_cpse','source_material_code'):
            pair['left_'+suffix], pair['right_'+suffix] = pair['right_'+suffix], pair['left_'+suffix]
        authored.append(pair)
    else:
        for suffix in ('source_cpse','source_material_code'): authored[0]['right_'+suffix] = authored[0]['left_'+suffix]
    with pytest.raises(ValueError): validate_labels(authored, records())


def test_contradictory_authored_equivalence_chain_is_rejected():
    authored = labels()
    # A~B and A~C already exist. A conflicting B-C claim would contradict them.
    pair = authored[0].copy()
    pair.update(pair_id='contradiction', left_source_cpse='CPSE-B', right_source_cpse='CPSE-C', authored_label='conflicting')
    with pytest.raises(ValueError, match='closure'): validate_labels(authored+[pair], records())


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path/'audit.db'
    monkeypatch.setenv('MATRIQ_DB_PATH',str(path))
    with TestClient(app) as connection:
        text = 'source_cpse,source_material_code,description,category,uom\nA,000001,HEX BOLT M12 X 1.75 X 50 MM SS304,Bolts,PCS\nB,000002,HEX BOLT M12 X 1.75 X 50 MM SS304,Bolts,PCS\n'
        assert connection.post('/api/import',files={'file':('synthetic.csv',text)}).status_code == 201
        assert connection.post('/api/normalize').status_code == 200
        assert connection.post('/api/matching/run').status_code == 200
        yield connection


@pytest.mark.parametrize('constant,reason', [('ALGORITHM_VERSION','matching_algorithm_version_changed'), ('NORMALIZATION_VERSION','normalization_version_changed')])
def test_changed_runtime_rules_mark_history_stale_without_altering_scores(client, monkeypatch, constant, reason):
    before = client.get('/api/matches/1').json()
    assert not before['run']['stale']
    monkeypatch.setattr(matching_service,constant,'future-rule-version')
    stats = client.get('/api/matching/stats').json()
    assert stats['run']['stale'] and reason in stats['run']['stale_reasons']
    after = client.get('/api/matches/1').json()
    assert after['left_snapshot'] == before['left_snapshot']
    assert after['combined_score'] == before['combined_score']
    assert reason in after['run']['stale_reasons']


def test_default_and_classified_query_plans_do_not_sort_all_pairs(client):
    with database.connect(app.state.db_path) as connection:
        for clause in ('run_id=1',"run_id=1 AND classification='POTENTIAL_DUPLICATE'"):
            plan = [row[3] for row in connection.execute('EXPLAIN QUERY PLAN SELECT id,combined_score FROM match_candidates WHERE '+clause+' ORDER BY combined_score DESC,id LIMIT 20')]
            assert not any('TEMP B-TREE' in item for item in plan), plan


def test_reproducible_cli_uses_temporary_databases_and_reports_actual_label_conditional_counts(tmp_path, monkeypatch):
    protected = tmp_path/'application.db'
    database.initialize(protected)
    original = hashlib.sha256(protected.read_bytes()).hexdigest()
    monkeypatch.setenv('MATRIQ_DB_PATH',str(protected))
    output, report = tmp_path/'evaluation.json', tmp_path/'report.md'
    result = subprocess.run([sys.executable,str(ROOT/'scripts/evaluate_matching.py'),'--output',str(output),'--report',str(report)],
                            cwd=ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=90)
    assert result.returncode == 0, result.stdout+result.stderr
    measured = json.loads(output.read_text(encoding='utf-8'))
    full = measured['cases'][0]
    assert measured['dataset']['csv_xlsx_equal'] and measured['dataset']['catalogue_records'] == 100
    assert full['metrics']['labelled_pairs'] == len(full['results']) == 32
    assert full['candidate_count'] == full['unlabelled_candidates']+full['metrics']['retrieval']['retrieved_labelled_pairs']
    assert full['all_candidate_precision'] is None and full['unlabelled_status'] == 'unknown_not_negative'
    # Independently check the reported TP/FN against actual per-pair outputs.
    tp = sum(r['authored_label']=='equivalent' and r['classification']=='POTENTIAL_DUPLICATE' for r in full['results'])
    positives = sum(r['authored_label']=='equivalent' for r in full['results'])
    assert full['metrics']['duplicate_recommendations']['true_positives'] == tp
    assert full['metrics']['duplicate_recommendations']['false_negatives'] == positives-tp
    assert all(case['timings']['matching_endpoint_seconds'] > 0 for case in measured['cases'])
    for case in measured['cases']:
        # Unknown negatives do not affect precision if every predicted positive
        # is labelled; unknown predicted positives do make it unidentifiable.
        precision = case['overall_duplicate_recommendation_precision']
        if case['unlabelled_classification_counts'].get('POTENTIAL_DUPLICATE', 0):
            assert precision is None
        else:
            assert precision == case['metrics']['duplicate_recommendations']['precision']
        assert case['overall_duplicate_recall'] is None
    assert len(measured['cases']) == 3 and not measured['split']['genuinely_unseen_holdout']
    assert 'not blind validation' in report.read_text(encoding='utf-8')
    assert hashlib.sha256(protected.read_bytes()).hexdigest() == original
