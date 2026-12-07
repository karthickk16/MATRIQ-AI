"""Small SQLite helpers; each operation owns and closes its connection."""

import os
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from backend.migrations import migrate_normalization
from backend.services.day3_schema import migrate_day3

# Keep the Day 1 JSON contract stable, even when the table acquires new columns.
ORIGINAL_COLUMNS = ("id", "source_cpse", "source_material_code", "description", "category", "uom",
                    "source_filename", "imported_at", "status")


def get_db_path() -> Path:
    """Read configuration at startup, so tests can use a temporary database."""
    return Path(os.environ.get("MATRIQ_DB_PATH", "data/matriq.db")).expanduser().resolve()


@contextmanager
def connect(db_path: Path):
    connection = sqlite3.connect(db_path, timeout=10)
    connection.row_factory = sqlite3.Row
    try:
        # This context commits on success and rolls back on any exception.
        with connection:
            yield connection
    finally:
        connection.close()


def initialize(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with connect(db_path) as connection:
        # Serialize schema changes; SQLite DDL participates in this transaction.
        connection.execute("BEGIN IMMEDIATE")
        connection.execute("""
            CREATE TABLE IF NOT EXISTS materials (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source_cpse TEXT NOT NULL CHECK (length(trim(source_cpse)) > 0),
                source_material_code TEXT NOT NULL CHECK (length(trim(source_material_code)) > 0),
                description TEXT NOT NULL CHECK (length(trim(description)) > 0),
                category TEXT,
                uom TEXT,
                source_filename TEXT NOT NULL,
                imported_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'imported'
            )
        """)
        migrate_normalization(connection)
        migrate_day3(connection)


def insert_materials(db_path: Path, records: list[dict], filename: str, timestamp: str) -> None:
    # No UNIQUE constraint: duplicate rows are useful for future analysis.
    with connect(db_path) as connection:
        connection.executemany("""
            INSERT INTO materials
                (source_cpse, source_material_code, description, category, uom,
                 source_filename, imported_at, status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, [
            (row["source_cpse"], row["source_material_code"], row["description"],
             row["category"], row["uom"], filename, timestamp, "imported")
            for row in records
        ])


def list_materials(db_path: Path, limit: int, offset: int, include_normalization: bool = False) -> list[dict]:
    columns = list(ORIGINAL_COLUMNS)
    if include_normalization:
        columns += ["normalized_description", "normalized_category", "normalized_uom", "normalization_status",
                    "normalization_warnings", "normalized_at", "normalization_version"]
    with connect(db_path) as connection:
        records = [dict(row) for row in connection.execute(
            f"SELECT {', '.join(columns)} FROM materials ORDER BY id LIMIT ? OFFSET ?", (limit, offset)
        )]
    if include_normalization:
        for row in records:
            row["normalization_warnings"] = json.loads(row["normalization_warnings"])
    return records


def get_stats(db_path: Path) -> dict:
    with connect(db_path) as connection:
        totals = connection.execute("""
            SELECT COUNT(*) AS total_materials,
                   COUNT(DISTINCT source_cpse) AS total_cpses
            FROM materials
        """).fetchone()
        candidates = connection.execute(
            "SELECT COUNT(*) AS n, SUM(status = 'blocked') AS blocked FROM match_candidates").fetchone()
        categories = connection.execute("""
            SELECT category, COUNT(*) AS count FROM materials
            GROUP BY category ORDER BY category
        """).fetchall()
    return {
        **dict(totals),
        "by_category": [dict(row) for row in categories],
        # null until matching has actually run; never an estimate.
        "ai_matches": candidates["n"] or None,
        "conflicts": candidates["blocked"] if candidates["n"] else None,
    }
