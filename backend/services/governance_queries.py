"""Read models and record/pair metrics, with explicit snapshot scopes."""

import json

from backend.database import connect
from backend.services.governance import GOVERNANCE_VERSION, GovernanceError, material_revision
from backend.services.matching_service import JSON_FIELDS, matching_stats, matching_stats_snapshot, recover_matching_runs
from backend.services.normalization import NORMALIZATION_VERSION
from backend.services.review_identity import project_reviews, register_revision


def list_approvals(db_path, *, run_id=None, status=None, classification=None, category=None, source=None, search=None, sort='score_desc', limit=100, offset=0):
    stats=matching_stats(db_path,run_id)
    run=stats['run']
    if not run or run['status']!='completed':
        return {'items':[],'total':0,'limit':limit,'offset':offset,'run':run}
    with connect(db_path) as connection:
        register_revision(connection)
        clauses,args=['c.run_id=?'],[run['id']]
        if status:
            clauses.append('v.decision_status=?'); args.append(status)
        if classification:
            clauses.append('c.classification=?'); args.append(classification)
        if category:
            clauses.append('(c.left_category=? OR c.right_category=?)'); args.extend([category,category])
        if source:
            clauses.append('(c.left_source=? COLLATE NOCASE OR c.right_source=? COLLATE NOCASE)'); args.extend([source,source])
        if search:
            fields=[f"json_extract(c.{side}_snapshot,'$.{field}')" for side in ('left','right') for field in ('source_cpse','source_material_code','description','normalized_description')]
            clauses.append('('+' OR '.join(f'instr(lower(COALESCE({field},\'\')),lower(?))>0' for field in fields)+')'); args.extend([search]*len(fields))
        where=' AND '.join(clauses)
        join=' FROM match_candidates c JOIN candidate_reviews v ON v.candidate_id=c.id WHERE '+where
        total=connection.execute('SELECT COUNT(*)'+join,args).fetchone()[0]
        ordering={'score_desc':'c.combined_score DESC,c.id','score_asc':'c.combined_score,c.id','newest':'c.id DESC','oldest':'c.id','status':'v.decision_status,c.id'}[sort]
        items=[dict(row) for row in connection.execute('SELECT c.*'+join+' ORDER BY '+ordering+' LIMIT ? OFFSET ?',[*args,limit,offset])]
        for item in items:
            for field in JSON_FIELDS: item[field]=json.loads(item[field])
        project_reviews(connection,items)
        decision_ids=[item['review_decision']['decision_id'] for item in items if item.get('review_decision')]
        if decision_ids:
            marks=','.join('?' for _ in decision_ids)
            decisions={row['id']:dict(row) for row in connection.execute(f'SELECT * FROM approval_decisions WHERE id IN ({marks})',decision_ids)}
            for item in items:
                if item.get('review_decision'):
                    detail=decisions[item['review_decision']['decision_id']]
                    detail['technical_evidence']=json.loads(detail['technical_evidence'])
                    detail['validation_snapshot']=json.loads(detail['validation_snapshot'])
                    item['review_decision']=detail
        return {'items':items,'total':total,'limit':limit,'offset':offset,'run':run}


def decode_group(row):
    value=dict(row)
    for key in ('canonical_specifications','canonical_provenance'):
        value[key]=json.loads(value[key])
    return value


def list_unified(db_path, *, category=None, source=None, search=None, limit=100, offset=0):
    with connect(db_path) as connection:
        clauses,args=[],[]
        if category:
            clauses.append('u.normalized_category=?'); args.append(category)
        if source:
            clauses.append('EXISTS(SELECT 1 FROM source_material_mappings x JOIN materials s ON s.id=x.material_id WHERE x.unified_material_id=u.id AND s.source_cpse=? COLLATE NOCASE)'); args.append(source)
        if search:
            clauses.append("(instr(lower(u.unified_code),lower(?))>0 OR instr(lower(u.canonical_description),lower(?))>0 OR EXISTS(SELECT 1 FROM source_material_mappings x JOIN materials s ON s.id=x.material_id WHERE x.unified_material_id=u.id AND (instr(lower(s.source_material_code),lower(?))>0 OR instr(lower(s.description),lower(?))>0)))")
            args.extend([search]*4)
        where=' WHERE '+' AND '.join(clauses) if clauses else ''
        total=connection.execute('SELECT COUNT(*) FROM unified_materials u'+where,args).fetchone()[0]
        rows=connection.execute('''SELECT u.*,COUNT(m.material_id) AS mapped_source_records,
            COUNT(DISTINCT s.source_cpse) AS distinct_cpse_sources FROM unified_materials u
            LEFT JOIN source_material_mappings m ON m.unified_material_id=u.id LEFT JOIN materials s ON s.id=m.material_id'''+where+
            ' GROUP BY u.id ORDER BY u.id LIMIT ? OFFSET ?',[*args,limit,offset]).fetchall()
        return {'items':[decode_group(row) for row in rows],'total':total,'limit':limit,'offset':offset}


def unified_detail(db_path, group_id):
    with connect(db_path) as connection:
        connection.execute('BEGIN')
        row=connection.execute('SELECT * FROM unified_materials WHERE id=?',(group_id,)).fetchone()
        if row is None: raise GovernanceError('Unified material not found.',404)
        group=decode_group(row); members=[]
        latest=connection.execute("SELECT validation_snapshot,created_at FROM approval_decisions WHERE unified_material_id=? AND action='approved' ORDER BY id DESC LIMIT 1",(group_id,)).fetchone()
        verification=json.loads(latest['validation_snapshot']) if latest else {}
        group['last_verified_at']=latest['created_at'] if latest else None
        sources=set()
        for mapping in connection.execute('SELECT * FROM source_material_mappings WHERE unified_material_id=? ORDER BY material_id',(group_id,)):
            member=dict(mapping)
            member['member_snapshot']=json.loads(member['member_snapshot'])
            member['technical_evidence']=json.loads(member['technical_evidence']) if member['technical_evidence'] else None
            current=dict(connection.execute('SELECT * FROM materials WHERE id=?',(member['material_id'],)).fetchone())
            for field in ('extracted_attributes','normalization_warnings'):
                try: current[field]=json.loads(current[field]) if current[field] is not None else None
                except (ValueError,TypeError):
                    current[field]=None
            member['needs_revalidation']=(verification.get('governance_version')!=GOVERNANCE_VERSION or
                verification.get('member_revisions',{}).get(str(current['id']))!=material_revision(current) or
                current['normalization_version']!=NORMALIZATION_VERSION)
            member['current_material']=current
            sources.add(current['source_cpse']); members.append(member)
        group.update(members=members,mapped_source_records=len(members),distinct_cpse_sources=len(sources),
                     needs_revalidation=any(m['needs_revalidation'] for m in members))
        return group


def audit_log(db_path, *, reviewer=None, action=None, candidate_id=None, unified_id=None, limit=100, offset=0):
    clauses,args=[],[]
    for name,value in [('reviewer',reviewer),('action',action),('candidate_id',candidate_id)]:
        if value is not None: clauses.append('a.'+name+'=?'); args.append(value)
    if unified_id is not None: clauses.append('d.unified_material_id=?'); args.append(unified_id)
    where=' WHERE '+' AND '.join(clauses) if clauses else ''
    with connect(db_path) as connection:
        joins=' FROM audit_events a JOIN approval_decisions d ON d.id=a.decision_id LEFT JOIN unified_materials u ON u.id=d.unified_material_id'
        total=connection.execute('SELECT COUNT(*)'+joins+where,args).fetchone()[0]
        items=[dict(row) for row in connection.execute('SELECT a.*,d.unified_material_id,u.unified_code'+joins+where+' ORDER BY a.id DESC LIMIT ? OFFSET ?',[*args,limit,offset])]
    for item in items: item['payload']=json.loads(item['payload'])
    return {'items':items,'total':total,'limit':limit,'offset':offset}


def analytics(db_path):
    recover_matching_runs(db_path)
    with connect(db_path) as connection:
        connection.execute('BEGIN')
        matching=matching_stats_snapshot(connection)
        register_revision(connection)
        total,cpse=connection.execute('SELECT COUNT(*),COUNT(DISTINCT source_cpse) FROM materials').fetchone()
        normalized=connection.execute("SELECT COUNT(*) FROM materials WHERE normalization_status='successful'").fetchone()[0]
        current=connection.execute("SELECT COUNT(*) FROM materials WHERE normalization_status='successful' AND normalization_version=?",(NORMALIZATION_VERSION,)).fetchone()[0]
        mapped=connection.execute('SELECT COUNT(*) FROM source_material_mappings').fetchone()[0]
        groups=connection.execute('SELECT COUNT(*) FROM unified_materials').fetchone()[0]
        current_decisions={key:0 for key in ('pending','approved','rejected','deferred')}
        if matching['run']:
            current_decisions.update({row[0]:row[1] for row in connection.execute('SELECT decision_status,COUNT(*) FROM candidate_reviews WHERE run_id=? GROUP BY decision_status',(matching['run']['id'],))})
        historical={key:0 for key in ('approved','rejected','deferred')}
        historical.update({row[0]:row[1] for row in connection.execute('SELECT action,COUNT(*) FROM approval_decisions GROUP BY action')})
        categories=[dict(row) for row in connection.execute('SELECT category,COUNT(*) AS source_records FROM materials GROUP BY category ORDER BY category')]
        sources=[dict(row) for row in connection.execute('SELECT source_cpse,COUNT(*) AS source_records FROM materials GROUP BY source_cpse ORDER BY source_cpse')]
        unified_categories=[dict(row) for row in connection.execute('SELECT normalized_category,COUNT(*) AS unified_groups FROM unified_materials GROUP BY normalized_category ORDER BY normalized_category')]
        distribution=[]
        if matching['run']:
            distribution=[dict(row) for row in connection.execute("""SELECT json_extract(j.value,'$.attribute') AS attribute,
                COUNT(*) AS conflicting_attribute_occurrences FROM match_candidates c,json_each(c.conflicting_attributes) j
                WHERE c.run_id=? AND c.classification='SPECIFICATION_CONFLICT' GROUP BY attribute ORDER BY attribute""",(matching['run']['id'],))]
        group_sources=[dict(row) for row in connection.execute('''SELECT u.id,u.unified_code,COUNT(m.material_id) AS mapped_source_records,
            COUNT(DISTINCT s.source_cpse) AS distinct_cpse_sources FROM unified_materials u
            LEFT JOIN source_material_mappings m ON m.unified_material_id=u.id LEFT JOIN materials s ON s.id=m.material_id
            GROUP BY u.id ORDER BY u.id''')]
    return {'total_imported_source_records':total,'distinct_cpse_sources':cpse,'normalized_source_records':normalized,
            'current_rule_normalized_source_records':current,'matching':matching,'decisions_current_run':current_decisions,
            'historical_decision_events':historical,'unified_material_groups':groups,'mapped_source_records':mapped,
            'harmonization_coverage_pct':mapped/total*100 if total else None,'consolidated_group_reduction':mapped-groups,
            'group_cpse_representation':group_sources,'material_category_distribution':categories,'cpse_source_distribution':sources,'unified_category_distribution':unified_categories,'conflict_attribute_distribution':distribution,
            'metric_scope':'Record-level prototype coverage and consolidation; candidate/decision counts are pair-level and run-scoped. No savings or industrial efficiency is inferred.'}
