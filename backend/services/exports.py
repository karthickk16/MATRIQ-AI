"""Actual bounded snapshot exports; preserve identifiers and neutralize formulas."""

import csv
from datetime import datetime, timezone
import io
import json
import re

import pandas as pd
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

from backend.database import ORIGINAL_COLUMNS, connect
from backend.services.governance import GovernanceError
from backend.services.matching_service import encode, utc_now
from backend.services.review_identity import project_reviews

DATASETS=('materials','normalized','matches','conflicts','unified','mappings','audit')
MAX_EXPORT_ROWS=10000
MAX_EXPORT_BYTES=64*1024*1024
FORMULA_START=re.compile(r'^[\s\ufeff\u200b-\u200d]*[=+@-]')
ILLEGAL_XML=re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f]')


def export_rows(connection,dataset,run_id):
    metadata={'dataset':dataset,'exported_at':utc_now(),'prototype':'Demo attribution; no authenticated identity or official CPSE coding standard'}
    if dataset in ('materials','normalized'):
        columns=list(ORIGINAL_COLUMNS) if dataset=='materials' else [r[1] for r in connection.execute('PRAGMA table_info(materials)')]
        rows=[dict(row) for row in connection.execute('SELECT '+','.join(columns)+' FROM materials ORDER BY id LIMIT ?',(MAX_EXPORT_ROWS+1,))]
    elif dataset in ('matches','conflicts'):
        run=connection.execute('SELECT * FROM matching_runs WHERE id=?',(run_id,)).fetchone() if run_id is not None else connection.execute("SELECT * FROM matching_runs WHERE status='completed' ORDER BY id DESC LIMIT 1").fetchone()
        if run_id is not None and run is None: raise GovernanceError('Matching run not found.',404)
        columns=['candidate_id','run_id','left_material_id','left_source_cpse','left_source_material_code','left_description','left_normalized_description',
                 'left_source_filename','left_imported_at',
                 'right_material_id','right_source_cpse','right_source_material_code','right_description','right_normalized_description','right_source_filename','right_imported_at',
                 'cosine_similarity','rapidfuzz_similarity','combined_score','classification','review_status','matching_attributes','conflicting_attributes',
                 'missing_or_ambiguous_attributes','explanation','algorithm_version','normalization_version','run_created_at','run_configuration','created_at']
        rows=[]
        if run:
            if run['status']!='completed': raise GovernanceError('Only completed matching results can be exported.')
            metadata.update(run_id=run['id'],algorithm_version=run['algorithm_version'],normalization_version=json.loads(run['summary']).get('normalization_version'))
            clause=" AND classification='SPECIFICATION_CONFLICT'" if dataset=='conflicts' else ''
            candidates=[dict(r) for r in connection.execute('SELECT * FROM match_candidates WHERE run_id=?'+clause+' ORDER BY id LIMIT ?',(run['id'],MAX_EXPORT_ROWS+1))]
            project_reviews(connection,candidates)
            for c in candidates:
                row={key:c[key] for key in ('run_id','cosine_similarity','rapidfuzz_similarity','combined_score','classification','review_status','matching_attributes','conflicting_attributes','missing_or_ambiguous_attributes','explanation','created_at')}
                row.update(candidate_id=c['id'],algorithm_version=run['algorithm_version'],normalization_version=metadata['normalization_version'],run_created_at=run['created_at'],run_configuration=run['configuration'])
                for side in ('left','right'):
                    snapshot=json.loads(c[side+'_snapshot'])
                    for key in ('source_cpse','source_material_code','description','normalized_description','source_filename','imported_at'):
                        row[side+'_'+key]=snapshot.get(key)
                    row[side+'_material_id']=c[side+'_material_id']
                rows.append(row)
    else:
        queries={
            'unified':'SELECT * FROM unified_materials ORDER BY id LIMIT ?',
            'mappings':'''SELECT m.*,u.unified_code,s.source_cpse,s.source_material_code,s.description,s.source_filename,s.imported_at
                FROM source_material_mappings m JOIN unified_materials u ON u.id=m.unified_material_id JOIN materials s ON s.id=m.material_id ORDER BY m.material_id LIMIT ?''',
            'audit':'''SELECT a.*,d.revision_key,d.technical_evidence,d.validation_snapshot,d.unified_material_id,r.algorithm_version,r.configuration AS matching_configuration
                FROM audit_events a JOIN approval_decisions d ON d.id=a.decision_id JOIN match_candidates c ON c.id=a.candidate_id
                JOIN matching_runs r ON r.id=c.run_id ORDER BY a.id LIMIT ?''',
        }
        cursor=connection.execute(queries[dataset],(MAX_EXPORT_ROWS+1,))
        columns=[c[0] for c in cursor.description]; rows=[dict(row) for row in cursor]
    if len(rows)>MAX_EXPORT_ROWS: raise GovernanceError('Export exceeds the 10,000-row prototype limit; no partial file was generated.',413)
    if sum(len(encode(row).encode('utf-8')) for row in rows)>MAX_EXPORT_BYTES:
        raise GovernanceError('Export exceeds the 64 MiB prototype limit.',413)
    metadata['exported_rows']=len(rows)
    return pd.DataFrame(rows,columns=columns),metadata


def safe_csv(value):
    if isinstance(value,str) and (FORMULA_START.match(value) or value.startswith(('\t','\r','\n'))):
        return "'"+value
    return value


def build_export(db_path,dataset,format,run_id=None):
    if dataset not in DATASETS or format not in ('csv','xlsx'): raise GovernanceError('Unsupported export dataset or format.',422)
    if run_id is not None and dataset not in ('matches','conflicts'):
        raise GovernanceError('run_id applies only to matching or conflict exports.',422)
    with connect(db_path) as connection:
        connection.execute('BEGIN')
        frame,metadata=export_rows(connection,dataset,run_id)
    frame['exported_at']=metadata['exported_at']
    if format=='csv':
        safe=frame.map(safe_csv)
        content=safe.to_csv(index=False,quoting=csv.QUOTE_ALL,lineterminator='\r\n').encode('utf-8-sig')
        media='text/csv; charset=utf-8'
    else:
        # Reject unrepresentable text instead of silently truncating or stripping.
        for row in frame.itertuples(index=False,name=None):
            for value in row:
                if isinstance(value,str):
                    if len(value.encode('utf-16-le'))//2>32767:
                        raise GovernanceError('A value exceeds the Excel cell limit. Use CSV; XLSX would lose source data.',413)
                    if ILLEGAL_XML.search(value): raise GovernanceError('A source value contains unsupported Excel control characters. Use CSV.',422)
        buffer=io.BytesIO()
        with pd.ExcelWriter(buffer,engine='openpyxl') as writer:
            frame.to_excel(writer,index=False,sheet_name='Records')
            pd.DataFrame([{'field':key,'value':value} for key,value in metadata.items()]).to_excel(writer,index=False,sheet_name='Metadata')
            for sheet in writer.book:
                sheet.freeze_panes='A2'; sheet.auto_filter.ref=sheet.dimensions
                for cell in sheet[1]:
                    cell.fill=PatternFill('solid',fgColor='0F172A'); cell.font=Font(name='Calibri',bold=True,color='FFFFFF')
                for row in sheet.iter_rows(min_row=2):
                    for cell in row:
                        if isinstance(cell.value,str):
                            # Force literal strings, even if they begin with '='.
                            cell.data_type='s'; cell.number_format='@'; cell.hyperlink=None
                        cell.alignment=Alignment(vertical='top',wrap_text=True)
                for col in range(1,sheet.max_column+1):
                    sheet.column_dimensions[get_column_letter(col)].width=min(55,max(16,len(str(sheet.cell(1,col).value))+2))
        content=buffer.getvalue(); media='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    if len(content)>MAX_EXPORT_BYTES: raise GovernanceError('Generated export exceeds the supported size limit.',413)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    return content,media,f'matriq-{dataset}-{stamp}.{format}'
