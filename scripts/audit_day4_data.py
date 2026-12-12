"""Read-only live provenance audit and isolated matching-volume experiments.

No rows are merged or changed in the source. Exact-row collapse is a diagnostic
experiment, not an equivalence decision. No unlabeled pair is called a false positive.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from time import perf_counter

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from backend import database
from backend.services.importer import parse_materials
from backend.services.matching_config import MatchingConfig
from backend.services.matching_engine import retrieve_candidates
from backend.services.matching_service import eligible_records, encode, read_snapshot, run_matching
from backend.services.normalization_service import normalize_records
from backend.services.specification_validation import reliable_category

FIELDS=('source_cpse','source_material_code','description','category','uom')


def digest(rows):
    return hashlib.sha256(encode(rows).encode()).hexdigest()


def summarize_candidates(records, config, candidates):
    index={row['id']:row for row in records}
    classifications=Counter(); attributes=Counter(); category_pairs=Counter(); identity_pairs=set()
    low_conflicts=0; unknown_category_pairs=0; different_product_types=0; conflict_identities=set()
    for left_id,right_id,result in candidates:
        left,right=index[left_id],index[right_id]
        classifications[result['classification']]+=1
        identity=tuple(sorted(((left['source_cpse'],left['source_material_code']),(right['source_cpse'],right['source_material_code']))))
        identity_pairs.add(identity)
        if result['classification']!='SPECIFICATION_CONFLICT': continue
        conflict_identities.add(identity)
        low_conflicts+=result['combined_score']<config.candidate_threshold
        unknown_category_pairs+=reliable_category(left) is None or reliable_category(right) is None
        category_pairs[tuple(sorted((left.get('normalized_category') or 'Unknown',right.get('normalized_category') or 'Unknown')))]+=1
        attributes.update(item['attribute'] for item in result['conflicting_attributes'])
        for field in ('product_type','pump_type','valve_type','component_type','bearing_type'):
            a,b=left['extracted_attributes'].get(field),right['extracted_attributes'].get(field)
            if a and b and not a.get('ambiguous') and not b.get('ambiguous') and a.get('value')!=b.get('value'):
                different_product_types+=1; break
    return {'records':len(records),'candidate_pairs':len(candidates),'classification_counts':dict(sorted(classifications.items())),
            'distinct_source_identity_pairs':len(identity_pairs),'additional_row_pairs_for_repeated_identities':len(candidates)-len(identity_pairs),
            'distinct_conflicting_source_identity_pairs':len(conflict_identities),
            'conflicts_below_candidate_text_threshold':low_conflicts,'conflicts_with_unknown_or_unreliable_category':unknown_category_pairs,
            'conflicts_with_different_explicit_product_subtypes':different_product_types,
            'conflicting_attribute_occurrences':dict(sorted(attributes.items())),
            'conflict_category_pairs':[{'categories':list(key),'pairs':count} for key,count in sorted(category_pairs.items())]}


def experiment(rows, config):
    start=perf_counter()
    # Real import/normalization/matching persistence in a disposable SQLite file.
    with tempfile.TemporaryDirectory(prefix='matriq-day4-audit-') as temporary:
        db=Path(temporary)/'experiment.db';database.initialize(db)
        database.insert_materials(db,[{key:row[key] for key in FIELDS} for row in rows],
                                  'synthetic-audit-experiment.csv','2026-01-01T00:00:00+00:00')
        normalize_records(db,limit=1000)
        result=run_matching(db,config)
        with database.connect(db) as conn:
            raw,_=read_snapshot(conn);records,summary=eligible_records(raw)
            pairs=[(r['left_material_id'],r['right_material_id'],{'classification':r['classification'],
                'combined_score':r['combined_score'],'conflicting_attributes':json.loads(r['conflicting_attributes'])})
                for r in conn.execute('SELECT * FROM match_candidates WHERE run_id=?',(result['run']['id'],))]
        measured=summarize_candidates(records,config,pairs)
        measured.update(excluded_records=summary['excluded_records'],configuration=config.model_dump(),processing_seconds=perf_counter()-start)
        return measured


def audit(path):
    # SQLite itself enforces read-only access. Do not use lifespan/API helpers:
    # they initialize tables or recover run states, which would mutate the live DB.
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as conn:
        conn.row_factory=sqlite3.Row;conn.execute('PRAGMA query_only=ON');conn.execute('BEGIN')
        tables=[r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        table_rows={name:[dict(r) for r in conn.execute(f'SELECT * FROM "{name}" ORDER BY rowid')] for name in tables}
        rows=table_rows['materials'];before={name:digest(items) for name,items in table_rows.items()}
        integrity=conn.execute('PRAGMA integrity_check').fetchone()[0]
        fk=[list(row) for row in conn.execute('PRAGMA foreign_key_check')]
    batches=defaultdict(list);identities=defaultdict(list);payloads=defaultdict(list)
    for row in rows:
        batches[(row['source_filename'],row['imported_at'])].append(row)
        identities[(row['source_cpse'],row['source_material_code'])].append(row)
        payloads[tuple(row[key] for key in FIELDS)].append(row)
    sample=parse_materials((ROOT/'data/sample_materials.csv').read_bytes(),'sample.csv')
    excel=parse_materials((ROOT/'data/sample_materials.xlsx').read_bytes(),'sample.xlsx')
    small=parse_materials((ROOT/'data/test_materials.csv').read_bytes(),'test.csv')
    run=next((r for r in reversed(table_rows['matching_runs']) if r['status']=='completed'),None)
    config=MatchingConfig.model_validate_json(run['configuration']) if run else MatchingConfig()
    eligible,excluded=eligible_records(rows)
    stored=None
    if run:
        pairs=[(r['left_material_id'],r['right_material_id'],{'classification':r['classification'],
            'combined_score':r['combined_score'],'conflicting_attributes':json.loads(r['conflicting_attributes'])})
            for r in table_rows['match_candidates'] if r['run_id']==run['id']]
        # Stored summaries must be computed against the original run's snapshots.
        snapshots={}
        for pair in table_rows['match_candidates']:
            if pair['run_id']==run['id']:
                for side in ('left','right'): snapshots[pair[side+'_material_id']]=json.loads(pair[side+'_snapshot'])
        stored=summarize_candidates(list(snapshots.values()),config,pairs)
        stored.update(run_id=run['id'],algorithm_version=run['algorithm_version'],configuration=config.model_dump(),summary=json.loads(run['summary']))
    variants={}
    for name,records,options in [('sample_once',sample,config),('sample_twice',sample+excel,config),
        ('live_payloads_replayed',rows,config),('exact_payload_once_diagnostic',[group[0] for group in payloads.values()],config),
        ('sample_once_top_k_1_diagnostic',sample,config.model_copy(update={'top_k':1}))]:
        variants[name]=experiment(records,options)
    # Compare observed run snapshots and fresh engine result without writing live data.
    start=perf_counter()
    pure=[(a['id'],b['id'],value) for a,b,value in retrieve_candidates(eligible,config)]
    replay=summarize_candidates(eligible,config,pure);replay['processing_seconds']=perf_counter()-start
    with sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True) as conn:
        conn.row_factory=sqlite3.Row;conn.execute('PRAGMA query_only=ON');conn.execute('BEGIN')
        after={name:digest([dict(r) for r in conn.execute(f'SELECT * FROM "{name}" ORDER BY rowid')]) for name in tables}
    return {'synthetic':True,'scope':'Provenance and retrieval volume only; not industrial accuracy or independently labeled conflict precision.',
        'live_table_hashes_before':before,'live_table_hashes_after':after,'live_tables_unchanged':before==after,
        'live_table_row_counts':{name:len(items) for name,items in table_rows.items()},
        'sqlite_integrity':integrity,'foreign_key_violations':fk,'live_material_records':len(rows),
        'fixture_records':{'sample_csv':len(sample),'sample_xlsx':len(excel),'test_csv':len(small),'sample_csv_xlsx_equal':sample==excel},
        'import_batches':[{'source_filename':name,'imported_at':time,'records':len(batch),'first_id':min(r['id'] for r in batch),
            'last_id':max(r['id'] for r in batch),'matches_current_sample_fixture':Counter(tuple(r[k] for k in FIELDS) for r in batch)==Counter(tuple(r[k] for k in FIELDS) for r in sample),
            'matches_current_test_fixture':Counter(tuple(r[k] for k in FIELDS) for r in batch)==Counter(tuple(r[k] for k in FIELDS) for r in small)}
            for (name,time),batch in batches.items()],
        'distinct_source_identities':len(identities),'repeated_source_identity_groups':sum(len(g)>1 for g in identities.values()),
        'identities_with_different_payloads':[{'source_cpse':key[0],'source_material_code':key[1],'record_ids':[r['id'] for r in group]}
            for key,group in identities.items() if len({tuple(r[k] for k in FIELDS) for r in group})>1],
        'distinct_exact_source_payloads':len(payloads),'extra_identical_source_rows':len(rows)-len(payloads),
        'live_matching_eligibility':excluded,'latest_stored_run':stored,'pure_live_replay':replay,'experiments':variants,
        'limitations':['Exact-payload collapse is diagnostic only; no source record was deleted or silently merged.',
            'Top-k changes alter candidate competition and TF-IDF corpus weights; repeat-import effects are not a simple constant multiplier.',
            'Unknown/unlabeled pairs are not false positives. Written technical differences remain valid conflicts among retrieved candidates.',
            'The top-k=1 run is a sensitivity experiment, not a proposed production setting or a validated recall tradeoff.']}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db',type=Path,default=ROOT/'data/matriq.db')
    parser.add_argument('--output',type=Path,default=ROOT/'test-results/day4-audit/provenance-and-retrieval.json')
    args=parser.parse_args();result=audit(args.db)
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({key:result[key] for key in ('live_tables_unchanged','live_material_records','distinct_source_identities','extra_identical_source_rows')},indent=2))
    for name,case in result['experiments'].items():
        print(name,case['records'],case['candidate_pairs'],case['classification_counts'])
    return int(not result['live_tables_unchanged'] or result['sqlite_integrity']!='ok' or bool(result['foreign_key_violations']))


if __name__=='__main__':sys.exit(main())
