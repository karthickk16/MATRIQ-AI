"""Transactional human decisions and non-transitive material grouping.

No source writes, automatic equivalence, group merges or authenticated identity.
"""

from copy import deepcopy
from decimal import InvalidOperation
import hashlib
import json

from backend.database import ORIGINAL_COLUMNS, connect
from backend.review_models import DecisionRequest
from backend.services.matching_config import MatchingLimitError
from backend.services.matching_service import describe_run, eligible_records, encode, read_snapshot, utc_now
from backend.services.normalization import NORMALIZATION_VERSION, category_family, normalize_category, normalize_uom
from backend.services.review_identity import pair_revision, register_revision
from backend.services.specification_validation import REQUIRED, OPTIONAL, canonical_value, valid_evidence, validate_specifications

PREFIXES = {'Fasteners':'FST','Pipes':'PIP','Valves':'VLV','Bearings':'BRG','Motors':'MTR','Pumps':'PMP','Electrical components':'ELC'}
MAX_GROUP_MEMBERS = 250
GOVERNANCE_VERSION = '4.0.0'


class GovernanceError(Exception):
    def __init__(self, message, status=409, **details):
        self.detail = {'message':message, **details}
        self.status = status
        super().__init__(message)


def source_fingerprint(record):
    return hashlib.sha256(encode({key:record[key] for key in ORIGINAL_COLUMNS}).encode('utf-8')).hexdigest()


def material_revision(record):
    return hashlib.sha256(encode({key:value for key,value in record.items() if not key.startswith('_')}).encode('utf-8')).hexdigest()


def current_material(connection, material_id):
    row = connection.execute('SELECT * FROM materials WHERE id=?',(material_id,)).fetchone()
    if row is None:
        raise GovernanceError('Source material not found.',404)
    eligible, excluded = eligible_records([dict(row)])
    if not eligible:
        raise GovernanceError('Source must have current, consistent successful normalization. Reprocess it and run matching again.', excluded=excluded['excluded_reasons'])
    return eligible[0]


def verified_evidence(attribute, record):
    if valid_evidence(attribute, record):
        return True
    entries = attribute.get('evidence',[])
    return bool(entries) and all(e.get('field')=='independent_verification' and e.get('material_id')==record['id']
        and e.get('reference') and e.get('verified_by') and e.get('verified_at') and e.get('text') for e in entries)


def effective_material(record, proof, reviewer=None):
    """Overlay user-supplied verified facts in memory; never change originals."""
    effective = deepcopy(record)
    effective['_critical_attributes'] = []
    if proof is None:
        return effective
    if proof['material_id'] != record['id']:
        raise GovernanceError('Evidence belongs to a different source record.',422)
    if reviewer and proof['verified_by'].strip().casefold()==reviewer.strip().casefold():
        raise GovernanceError('Independent verifier must differ from the decision reviewer.',422)
    metadata = {'field':'independent_verification','material_id':record['id'], 'reference':proof['reference'],
                'verified_by':proof['verified_by'],'verified_at':proof['verified_at']}
    if proof.get('normalized_category'):
        category = normalize_category(proof['normalized_category']) or proof['normalized_category']
        original = record.get('normalized_category')
        if original and normalize_category(original) and original != category:
            raise GovernanceError('Verified evidence cannot replace a known category with a different category.')
        effective['normalized_category'] = category
    if proof.get('normalized_uom'):
        uom = normalize_uom(proof['normalized_uom'])
        if not uom or record.get('normalized_uom') not in (None,uom):
            raise GovernanceError('Verified UOM must be supported and cannot override a different known UOM.')
        effective['normalized_uom'] = uom
    warnings = set(record.get('normalization_warnings',[]))
    resolved = set(proof.get('resolved_warnings',[]))
    if not resolved <= warnings:
        raise GovernanceError('Only existing warning codes may be explicitly resolved by verified evidence.',422)
    effective['normalization_warnings'] = sorted(warnings-resolved)
    family = category_family(effective.get('normalized_category'))
    permitted = set(REQUIRED.get(family,())) | set(OPTIONAL.get(family,())) | {'material_grade','material_type','material_standard','standard_grade'}
    for name, supplied in proof.get('attributes',{}).items():
        if family in REQUIRED and name not in permitted:
            raise GovernanceError('Attribute is outside the supported category schema.',422,attribute=name)
        value = supplied['value']
        # Require traceable literal support. This cannot authenticate a document;
        # the external verifier still attests its technical validity.
        quote = supplied['source_quote']
        if any(str(v).casefold() not in quote.casefold() for v in (value if isinstance(value,list) else [value])):
            raise GovernanceError('Every verified value must appear in its supplied source quote.',422,attribute=name)
        proposed = {key:supplied[key] for key in ('value','unit','system','meaning','order') if supplied.get(key) is not None}
        proposed.setdefault('unit',None)
        original = record['extracted_attributes'].get(name)
        if original and original.get('value') is not None and not original.get('ambiguous'):
            # Evidence may corroborate but may not erase a written known fact.
            try:
                equal = canonical_value(name,original)==canonical_value(name,proposed)
            except (ValueError,TypeError,InvalidOperation):
                equal = False
            if not equal or any(original.get(k)!=proposed.get(k) for k in ('system','meaning','order')):
                raise GovernanceError('Verified evidence cannot override an incompatible known specification.',attribute=name)
            continue
        proposed['evidence'] = [{**metadata,'text':quote}]
        proposed['ambiguous'] = False
        effective['extracted_attributes'][name] = proposed
    effective['_critical_attributes'] = proof.get('critical_attributes',[])
    return effective


def generic_validation(left, right):
    """GEN requires an independently declared critical schema for both sources."""
    result = {'matching_attributes':[],'conflicting_attributes':[],'missing_or_ambiguous_attributes':[]}
    required = set(left['_critical_attributes']) | set(right['_critical_attributes'])
    if not required or not left['_critical_attributes'] or not right['_critical_attributes']:
        result['missing_or_ambiguous_attributes'].append({'attribute':'critical_schema','reason':'Both independent verifications must declare critical attributes.'})
    if not left.get('normalized_category') or left['normalized_category'] != right.get('normalized_category'):
        result['missing_or_ambiguous_attributes'].append({'attribute':'category','reason':'Independent categories must agree.'})
    if not left.get('normalized_uom') or left['normalized_uom'] != right.get('normalized_uom'):
        result['missing_or_ambiguous_attributes'].append({'attribute':'uom','reason':'Supported UOMs must agree.'})
    for name in sorted(required | set(left['extracted_attributes']) | set(right['extracted_attributes'])):
        a,b=left['extracted_attributes'].get(name),right['extracted_attributes'].get(name)
        entry={'attribute':name,'left':a,'right':b}
        if not a or not b or a.get('value') is None or b.get('value') is None or a.get('ambiguous') or b.get('ambiguous') or not verified_evidence(a,left) or not verified_evidence(b,right):
            result['missing_or_ambiguous_attributes'].append({**entry,'reason':'missing_or_unverified'}); continue
        try:
            av,bv=canonical_value(name,a),canonical_value(name,b)
            if any(a.get(k)!=b.get(k) for k in ('system','meaning','order')):
                raise ValueError('Incompatible meanings')
        except (ValueError,TypeError,InvalidOperation):
            result['missing_or_ambiguous_attributes'].append({**entry,'reason':'incompatible_units_or_meanings'}); continue
        result['matching_attributes' if av==bv else 'conflicting_attributes'].append(entry)
    if left.get('normalization_warnings') or right.get('normalization_warnings'):
        result['missing_or_ambiguous_attributes'].append({'attribute':'normalization_warnings','reason':'Unresolved source warnings.'})
    return result


def check_pair(raw_left, raw_right, left, right):
    written = validate_specifications(raw_left,raw_right)
    if written['conflicting_attributes']:
        raise GovernanceError('Known technical conflicts cannot be approved or overridden.',conflicting_attributes=written['conflicting_attributes'])
    # Equal bare numbers are insufficient for nominal and pressure designations.
    # A caller resolving warnings must still supply an explicit supported meaning.
    for record in (left,right):
        for name,systems,meaning in (
            ('nominal_size',{'NPS','DN'},'nominal_designation'),
            ('pressure_class',{'PN','ASME'},'rating_designation_not_measured_pressure'),
        ):
            attribute=record['extracted_attributes'].get(name)
            if attribute and attribute.get('value') is not None and (
                attribute.get('system') not in systems or attribute.get('meaning')!=meaning
            ):
                raise GovernanceError('A supported designation system and meaning must be independently verified.',attribute=name,material_id=record['id'])
    if category_family(left.get('normalized_category')) in REQUIRED:
        result=validate_specifications(left,right,evidence_validator=verified_evidence)
    else:
        result=generic_validation(left,right)
    if result['conflicting_attributes']:
        raise GovernanceError('Verified or group-member specifications conflict.',conflicting_attributes=result['conflicting_attributes'])
    if result['missing_or_ambiguous_attributes']:
        raise GovernanceError('Independent verified technical evidence is required. Reject or defer until all critical unknowns are resolved.',missing_or_ambiguous_attributes=result['missing_or_ambiguous_attributes'])
    return result


def allocate_group(connection, seed, reviewer, algorithm_version):
    prefix=PREFIXES.get(category_family(seed['normalized_category']),'GEN')
    connection.execute('INSERT OR IGNORE INTO code_sequences(category_code,next_value) VALUES (?,1)',(prefix,))
    sequence=connection.execute('SELECT next_value FROM code_sequences WHERE category_code=?',(prefix,)).fetchone()[0]
    if sequence>999999:
        raise GovernanceError('Category code sequence is exhausted.')
    connection.execute('UPDATE code_sequences SET next_value=next_value+1 WHERE category_code=?',(prefix,))
    code=f'MAT-{prefix}-{sequence:06d}'
    provenance={key:seed[key] for key in ORIGINAL_COLUMNS}
    provenance['normalized_at']=seed['normalized_at']
    group_id=connection.execute('''INSERT INTO unified_materials
        (unified_code,category_code,normalized_category,canonical_description,canonical_specifications,canonical_provenance,
         seed_material_id,algorithm_version,normalization_version,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)''',
        (code,prefix,seed['normalized_category'],seed['normalized_description'],encode(seed['extracted_attributes']),encode(provenance),
         seed['id'],algorithm_version,NORMALIZATION_VERSION,reviewer,utc_now())).lastrowid
    return group_id


def insert_mappings(connection, group_id, decision_id, members):
    """Separate helper makes all-or-nothing publication easy to fault-test."""
    for raw,effective,proof in members:
        connection.execute('''INSERT INTO source_material_mappings
            (material_id,unified_material_id,approval_decision_id,source_fingerprint,member_snapshot,technical_evidence,created_at)
            VALUES (?,?,?,?,?,?,?)''',(raw['id'],group_id,decision_id,source_fingerprint(raw),encode({'source':raw,'approved':effective}),encode(proof) if proof else None,utc_now()))


def decision_view(row):
    result=dict(row)
    for key in ('technical_evidence','validation_snapshot'):
        result[key]=json.loads(result[key])
    return result


def decide(db_path, candidate_id, request: DecisionRequest):
    payload=request.model_dump(mode='json')
    request_hash=hashlib.sha256(encode({'candidate_id':candidate_id,**payload}).encode()).hexdigest()
    with connect(db_path) as connection:
        connection.execute('BEGIN IMMEDIATE')
        register_revision(connection)
        previous=connection.execute('SELECT * FROM approval_decisions WHERE idempotency_key=?',(request.idempotency_key,)).fetchone()
        if previous:
            if previous['request_hash'] != request_hash:
                raise GovernanceError('Idempotency key was already used for a different request.')
            return {'decision':decision_view(previous),'idempotent_replay':True}
        candidate=connection.execute('SELECT * FROM match_candidates WHERE id=?',(candidate_id,)).fetchone()
        if candidate is None:
            raise GovernanceError('Matching candidate not found.',404)
        run=connection.execute('SELECT * FROM matching_runs WHERE id=?',(candidate['run_id'],)).fetchone()
        if run['status']!='completed':
            raise GovernanceError('Only completed matching candidates can be reviewed.')
        revision=pair_revision(candidate['left_snapshot'],candidate['right_snapshot'],run['algorithm_version'],json.loads(run['summary']).get('normalization_version'))
        latest=connection.execute('SELECT * FROM approval_decisions WHERE left_material_id=? AND right_material_id=? AND revision_key=? ORDER BY id DESC LIMIT 1',
            (candidate['left_material_id'],candidate['right_material_id'],revision)).fetchone()
        if latest and latest['action']=='approved' and request.action!='approved':
            raise GovernanceError('An approved mapping cannot be revoked by another decision. A separate unmapping workflow is not implemented.')
        group_id=None; created_group=False; new_members=[]; validation={}
        if request.action=='approved':
            try:
                fingerprint=read_snapshot(connection)[1]
            except MatchingLimitError as exc:
                raise GovernanceError('Current catalogue exceeds safe revalidation limits; approval is blocked.') from exc
            if describe_run(run,fingerprint)['stale']:
                raise GovernanceError('Stale matching results cannot be approved. Normalize and run matching again.')
            current_run=connection.execute("SELECT MAX(id) FROM matching_runs WHERE status='completed'").fetchone()[0]
            if run['id']!=current_run:
                raise GovernanceError('Approve the latest completed run; this candidate belongs to historical results.')
            if candidate['classification']=='SPECIFICATION_CONFLICT':
                raise GovernanceError('Known specification-conflict candidates cannot be approved.')
            ids=[candidate['left_material_id'],candidate['right_material_id']]
            raw={key:current_material(connection,key) for key in ids}
            proofs={p['material_id']:p for p in payload['technical_evidence']}
            if set(proofs)-set(ids):
                raise GovernanceError('Evidence may refer only to this candidate pair.',422)
            mappings={row['material_id']:dict(row) for row in connection.execute('SELECT * FROM source_material_mappings WHERE material_id IN (?,?)',ids)}
            groups={m['unified_material_id'] for m in mappings.values()}
            if len(groups)>1:
                raise GovernanceError('Two existing unified groups require a separate explicit merge review. Automatic merging is blocked.')
            group_id=next(iter(groups),request.target_unified_id)
            if request.target_unified_id is not None and group_id!=request.target_unified_id:
                raise GovernanceError('Target group differs from the record existing mapping.')
            existing=[]
            if group_id:
                if connection.execute('SELECT id FROM unified_materials WHERE id=?',(group_id,)).fetchone() is None:
                    raise GovernanceError('Target unified material not found.',404)
                existing=[dict(row) for row in connection.execute('SELECT * FROM source_material_mappings WHERE unified_material_id=? ORDER BY material_id',(group_id,))]
            if len(existing)+sum(key not in mappings for key in ids)>MAX_GROUP_MEMBERS:
                raise GovernanceError('Unified group exceeds the prototype member limit.')
            effective={}
            for member in existing:
                key=member['material_id']; current=raw.setdefault(key,current_material(connection,key))
                if source_fingerprint(current)!=member['source_fingerprint']:
                    raise GovernanceError('An existing group member source changed. Independent group revalidation is required.',material_id=key)
                stored=json.loads(member['technical_evidence']) if member['technical_evidence'] else None
                if key in proofs and proofs[key]!=stored:
                    raise GovernanceError('Existing member evidence is immutable; a separate reverification workflow is required.')
                effective[key]=effective_material(current,stored)
            for key in ids:
                if key not in effective:
                    effective[key]=effective_material(raw[key],proofs.get(key),request.reviewer)
                    new_members.append((raw[key],effective[key],proofs.get(key)))
            # Check every unordered pair, not a transitive chain or only the seed.
            keys=sorted(effective)
            for i,key in enumerate(keys):
                for other in keys[i+1:]:
                    compared=check_pair(raw[key],raw[other],effective[key],effective[other])
                    if {key,other}==set(ids): validation=compared
            validation={'governance_version':GOVERNANCE_VERSION,'pair_validation':validation,
                        'member_revisions':{str(key):material_revision(raw[key]) for key in keys}}
            if group_id is None:
                group_id=allocate_group(connection,effective[ids[0]],request.reviewer,run['algorithm_version'])
                created_group=True
        elif request.technical_evidence or request.target_unified_id is not None:
            raise GovernanceError('Technical evidence and target groups apply only to approval requests.',422)
        timestamp=utc_now()
        decision_id=connection.execute('''INSERT INTO approval_decisions
            (candidate_id,left_material_id,right_material_id,revision_key,action,reviewer,reason,idempotency_key,request_hash,
             technical_evidence,validation_snapshot,unified_material_id,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (candidate_id,candidate['left_material_id'],candidate['right_material_id'],revision,request.action,request.reviewer,request.reason,
             request.idempotency_key,request_hash,encode(payload['technical_evidence']),encode(validation),group_id,timestamp)).lastrowid
        if request.action=='approved': insert_mappings(connection,group_id,decision_id,new_members)
        audit={'run_id':run['id'],'revision_key':revision,'unified_material_id':group_id,'created_group':created_group,
               'newly_mapped_material_ids':[member[0]['id'] for member in new_members]}
        connection.execute('''INSERT INTO audit_events
            (decision_id,candidate_id,left_material_id,right_material_id,reviewer,action,reason,payload,created_at) VALUES (?,?,?,?,?,?,?,?,?)''',
            (decision_id,candidate_id,candidate['left_material_id'],candidate['right_material_id'],request.reviewer,request.action,request.reason,encode(audit),timestamp))
        row=connection.execute('SELECT * FROM approval_decisions WHERE id=?',(decision_id,)).fetchone()
        return {'decision':decision_view(row),'idempotent_replay':False,'created_group':created_group,
                'newly_mapped_material_ids':audit['newly_mapped_material_ids']}
