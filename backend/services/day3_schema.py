"""Day 3 tables, created additively. Existing material rows, columns and IDs are untouched.

- match_candidates : scored candidate pairs and their review state
- cnmc_codes       : Common National Material Codes (the national master)
- legacy_code_map  : link from each original CPSE record to its CNMC (many-to-one, reversible)
- inventory        : optional price / stock / demand snapshot per CPSE record
- audit_log        : every automated or human decision
"""

DAY3_TABLES = """
CREATE TABLE IF NOT EXISTS match_candidates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    left_id INTEGER NOT NULL REFERENCES materials(id),
    right_id INTEGER NOT NULL REFERENCES materials(id),
    semantic_score REAL NOT NULL,
    attribute_score REAL NOT NULL,
    evidence_score REAL NOT NULL,
    final_score REAL NOT NULL,
    route TEXT NOT NULL,          -- auto | manual | expert
    relation TEXT NOT NULL,       -- duplicate | equivalent | similar | conflict
    supporting TEXT NOT NULL DEFAULT '[]',
    conflicts TEXT NOT NULL DEFAULT '[]',
    missing TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'pending',  -- pending | blocked | approved | auto_approved | rejected
    reviewer TEXT,
    comment TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT,
    matching_version TEXT NOT NULL,
    UNIQUE (left_id, right_id)
);
CREATE INDEX IF NOT EXISTS ix_match_status ON match_candidates(status, route);

CREATE TABLE IF NOT EXISTS cnmc_codes (
    code TEXT PRIMARY KEY,
    category TEXT,
    standard_description TEXT NOT NULL,
    attributes TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'active',   -- active | merged
    merged_into TEXT,
    version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS legacy_code_map (
    material_id INTEGER PRIMARY KEY REFERENCES materials(id),
    cnmc_code TEXT NOT NULL REFERENCES cnmc_codes(code),
    mapped_by TEXT NOT NULL,
    mapped_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_legacy_cnmc ON legacy_code_map(cnmc_code);

CREATE TABLE IF NOT EXISTS inventory (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_cpse TEXT NOT NULL,
    source_material_code TEXT NOT NULL,
    plant TEXT,
    unit_price REAL,
    stock_qty REAL,
    annual_demand REAL,
    last_issue_date TEXT,
    source_filename TEXT,
    imported_at TEXT NOT NULL,
    UNIQUE (source_cpse, source_material_code, plant)
);

CREATE VIEW IF NOT EXISTS mapped_materials AS
    SELECT m.*, l.cnmc_code AS cnmc_code FROM materials m LEFT JOIN legacy_code_map l ON l.material_id = m.id;

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    entity TEXT NOT NULL,
    entity_id TEXT,
    details TEXT NOT NULL DEFAULT '{}'
);
"""


def migrate_day3(connection) -> None:
    """Caller owns the transaction (see database.initialize)."""
    for statement in DAY3_TABLES.split(";"):
        if statement.strip():
            connection.execute(statement)
