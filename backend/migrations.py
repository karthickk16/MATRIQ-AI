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
