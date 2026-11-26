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
