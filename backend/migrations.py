"""Add Day 2 columns without rebuilding, deleting or copying material rows."""

NORMALIZATION_COLUMNS = {
    "normalized_description": "TEXT",
    "normalized_category": "TEXT",
    "normalized_uom": "TEXT",
    "extracted_attributes": "TEXT",
    "normalization_status": "TEXT NOT NULL DEFAULT 'pending'",
    "normalization_warnings": "TEXT NOT NULL DEFAULT '[]'",
    "normalized_at": "TEXT",
    "normalization_version": "TEXT",
}


def migrate_normalization(connection) -> None:
    """Caller owns the transaction; column names/types are fixed code constants."""
    existing = {row[1] for row in connection.execute("PRAGMA table_info(materials)")}
    for name, definition in NORMALIZATION_COLUMNS.items():
        if name not in existing:
            connection.execute(f"ALTER TABLE materials ADD COLUMN {name} {definition}")


def migrate_matching(connection) -> None:
    """Add independent Day 3 tables; never rewrite original or normalized rows."""
    connection.execute("""CREATE TABLE IF NOT EXISTS matching_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        status TEXT NOT NULL CHECK(status IN ('running','completed','failed','interrupted')),
        source_fingerprint TEXT NOT NULL,
        algorithm_version TEXT NOT NULL, configuration TEXT NOT NULL,
        summary TEXT NOT NULL DEFAULT '{}', error TEXT,
        created_at TEXT NOT NULL, completed_at TEXT
    )""")
    connection.execute("""CREATE TABLE IF NOT EXISTS match_candidates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id INTEGER NOT NULL REFERENCES matching_runs(id),
        left_material_id INTEGER NOT NULL REFERENCES materials(id),
        right_material_id INTEGER NOT NULL REFERENCES materials(id),
        left_source TEXT NOT NULL, right_source TEXT NOT NULL,
        left_category TEXT, right_category TEXT,
        left_snapshot TEXT NOT NULL, right_snapshot TEXT NOT NULL,
        cosine_similarity REAL NOT NULL CHECK(cosine_similarity BETWEEN 0 AND 100),
        rapidfuzz_similarity REAL NOT NULL CHECK(rapidfuzz_similarity BETWEEN 0 AND 100),
        combined_score REAL NOT NULL CHECK(combined_score BETWEEN 0 AND 100),
        classification TEXT NOT NULL CHECK(classification IN
          ('POTENTIAL_DUPLICATE','REVIEW_REQUIRED','SPECIFICATION_CONFLICT','LOW_SIMILARITY')),
        matching_attributes TEXT NOT NULL, conflicting_attributes TEXT NOT NULL,
        missing_or_ambiguous_attributes TEXT NOT NULL, explanation TEXT NOT NULL,
        created_at TEXT NOT NULL,
        review_status TEXT NOT NULL DEFAULT 'pending' CHECK(review_status = 'pending'),
        CHECK(left_material_id < right_material_id),
        UNIQUE(run_id, left_material_id, right_material_id)
    )""")
    connection.execute("CREATE INDEX IF NOT EXISTS matching_run_classification ON match_candidates(run_id, classification, combined_score)")
    connection.execute("CREATE INDEX IF NOT EXISTS matching_sources ON match_candidates(left_source, right_source)")
    connection.execute("CREATE INDEX IF NOT EXISTS matching_run_score ON match_candidates(run_id, combined_score DESC, id)")
    connection.execute("CREATE INDEX IF NOT EXISTS matching_run_class_score ON match_candidates(run_id, classification, combined_score DESC, id)")


def migrate_governance(connection):
    """Day 4 is additive. Keep all Day 1-3 tables/constraints and source data."""
    connection.execute("""CREATE TABLE IF NOT EXISTS code_sequences (
        category_code TEXT PRIMARY KEY CHECK(category_code IN ('FST','PIP','VLV','BRG','MTR','PMP','ELC','GEN')),
        next_value INTEGER NOT NULL CHECK(next_value BETWEEN 1 AND 1000000))""")
    connection.execute("""CREATE TABLE IF NOT EXISTS unified_materials (
        id INTEGER PRIMARY KEY AUTOINCREMENT, unified_code TEXT NOT NULL UNIQUE,
        category_code TEXT NOT NULL REFERENCES code_sequences(category_code),
        normalized_category TEXT NOT NULL, canonical_description TEXT NOT NULL,
        canonical_specifications TEXT NOT NULL, canonical_provenance TEXT NOT NULL,
        seed_material_id INTEGER NOT NULL REFERENCES materials(id),
        algorithm_version TEXT NOT NULL, normalization_version TEXT NOT NULL,
        created_by TEXT NOT NULL, created_at TEXT NOT NULL)""")
    connection.execute("""CREATE TABLE IF NOT EXISTS approval_decisions (
        id INTEGER PRIMARY KEY AUTOINCREMENT, candidate_id INTEGER NOT NULL REFERENCES match_candidates(id),
        left_material_id INTEGER NOT NULL REFERENCES materials(id), right_material_id INTEGER NOT NULL REFERENCES materials(id),
        revision_key TEXT NOT NULL, action TEXT NOT NULL CHECK(action IN ('approved','rejected','deferred')),
        reviewer TEXT NOT NULL CHECK(length(trim(reviewer))>0), reason TEXT NOT NULL CHECK(length(trim(reason))>0),
        idempotency_key TEXT NOT NULL UNIQUE, request_hash TEXT NOT NULL, technical_evidence TEXT NOT NULL,
        validation_snapshot TEXT NOT NULL, unified_material_id INTEGER REFERENCES unified_materials(id),
        created_at TEXT NOT NULL, CHECK(left_material_id < right_material_id),
        CHECK((action='approved' AND unified_material_id IS NOT NULL) OR (action!='approved' AND unified_material_id IS NULL)))""")
    connection.execute("""CREATE TABLE IF NOT EXISTS source_material_mappings (
        material_id INTEGER PRIMARY KEY REFERENCES materials(id),
        unified_material_id INTEGER NOT NULL REFERENCES unified_materials(id),
        approval_decision_id INTEGER NOT NULL REFERENCES approval_decisions(id),
        source_fingerprint TEXT NOT NULL, member_snapshot TEXT NOT NULL, technical_evidence TEXT,
        created_at TEXT NOT NULL)""")
    connection.execute("""CREATE TABLE IF NOT EXISTS audit_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT, decision_id INTEGER NOT NULL UNIQUE REFERENCES approval_decisions(id),
        candidate_id INTEGER NOT NULL REFERENCES match_candidates(id),
        left_material_id INTEGER NOT NULL REFERENCES materials(id), right_material_id INTEGER NOT NULL REFERENCES materials(id),
        reviewer TEXT NOT NULL, action TEXT NOT NULL, reason TEXT NOT NULL,
        payload TEXT NOT NULL, created_at TEXT NOT NULL)""")
    connection.execute("CREATE INDEX IF NOT EXISTS approval_pair_revision ON approval_decisions(left_material_id,right_material_id,revision_key,id DESC)")
    connection.execute("CREATE INDEX IF NOT EXISTS approval_group_history ON approval_decisions(unified_material_id,id DESC)")
    connection.execute("CREATE INDEX IF NOT EXISTS mappings_group ON source_material_mappings(unified_material_id,material_id)")
    # Immutable committed history. Direct DB administrators can remove triggers;
    # this is not an authenticated or tamper-proof enterprise ledger.
    for table in ('approval_decisions','audit_events','source_material_mappings','unified_materials'):
        for action in ('UPDATE','DELETE'):
            connection.execute(f"""CREATE TRIGGER IF NOT EXISTS immutable_{table}_{action.lower()}
                BEFORE {action} ON {table} BEGIN SELECT RAISE(ABORT,'Committed governance history is append-only'); END""")
    connection.execute("""CREATE VIEW IF NOT EXISTS candidate_reviews AS
        SELECT c.id AS candidate_id,c.run_id,c.left_material_id,c.right_material_id,
          pair_revision(c.left_snapshot,c.right_snapshot,r.algorithm_version,json_extract(r.summary,'$.normalization_version')) AS revision_key,
          COALESCE(d.action,'pending') AS decision_status,d.id AS decision_id,d.reviewer,d.reason,
          d.created_at AS decision_at,d.unified_material_id
        FROM match_candidates c JOIN matching_runs r ON r.id=c.run_id
        LEFT JOIN approval_decisions d ON d.id=(SELECT x.id FROM approval_decisions x
          WHERE x.left_material_id=c.left_material_id AND x.right_material_id=c.right_material_id
            AND x.revision_key=pair_revision(c.left_snapshot,c.right_snapshot,r.algorithm_version,json_extract(r.summary,'$.normalization_version'))
          ORDER BY x.id DESC LIMIT 1)""")
