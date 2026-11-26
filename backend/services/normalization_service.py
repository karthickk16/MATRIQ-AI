"""Orchestrate deterministic normalization and persist only derived columns."""

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import sqlite3

from backend.database import connect
from backend.services.attributes import extract_attributes
from backend.services.normalization import (
    NORMALIZATION_VERSION, normalize_description, normalize_uom, resolve_category,
)


def normalize_material(record: dict) -> dict:
    """Pure transformation: original fields and the caller's dict are untouched."""
    if len(record["description"]) > 100_000:
        raise ValueError("Description exceeds the 100,000-character normalization processing limit")
    category, warnings = resolve_category(record["description"], record.get("category"))
    uom = normalize_uom(record.get("uom"))
    if record.get("uom") and uom is None:
        warnings.append("unrecognized_uom")
    extraction = extract_attributes(record["description"], record.get("category"))
    warnings = sorted(set(warnings + extraction["warnings"]))
    return {
        "normalized_description": normalize_description(record["description"], category),
        "normalized_category": category,
        "normalized_uom": uom,
        "extracted_attributes": extraction["attributes"],
        "normalization_status": "successful",
        "normalization_warnings": warnings,
        "normalization_version": NORMALIZATION_VERSION,
    }


def normalize_records(db_path: Path, *, reprocess: bool = False, material_ids: list[int] | None = None, limit: int = 1000) -> dict:
    """Process one bounded batch. SQL failures abort the whole batch transaction.

    A record's parsing failure is saved as 'failed', isolated from other rows.
    BEGIN IMMEDIATE prevents concurrent normalize requests selecting the same
    pending rows. A failed transaction never reports uncommitted success counts.
    """
    with connect(db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        conditions, parameters = [], []
        if not reprocess:
            conditions.append("normalization_status = 'pending'")
        if material_ids is not None:
            marks = ",".join("?" for _ in material_ids)
            conditions.append(f"id IN ({marks})")
            parameters.extend(material_ids)
            found = {row[0] for row in connection.execute(f"SELECT id FROM materials WHERE id IN ({marks})", material_ids)}
            if found != set(material_ids):
                raise LookupError("One or more material IDs do not exist.")
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        rows = connection.execute("SELECT * FROM materials" + where + " ORDER BY id LIMIT ?", [*parameters, limit]).fetchall()
        counts = {"processed": 0, "successful": 0, "failed": 0, "warning_count": 0, "records_with_warnings": 0}
        for row in rows:
            timestamp = datetime.now(timezone.utc).isoformat()
            try:
                result = normalize_material(dict(row))
            except sqlite3.Error:
                raise
            except Exception:
                # Never place Python tracebacks or source descriptions into an API error.
                logging.getLogger(__name__).exception("Normalization failed for material id %s", row["id"])
                result = {"normalized_description": None, "normalized_category": None, "normalized_uom": None,
                          "extracted_attributes": {}, "normalization_status": "failed",
                          "normalization_warnings": ["record_processing_failed"], "normalization_version": NORMALIZATION_VERSION}
            connection.execute("""
                UPDATE materials SET normalized_description = ?, normalized_category = ?, normalized_uom = ?,
                    extracted_attributes = ?, normalization_status = ?, normalization_warnings = ?,
                    normalized_at = ?, normalization_version = ? WHERE id = ?
            """, (result["normalized_description"], result["normalized_category"], result["normalized_uom"],
                  json.dumps(result["extracted_attributes"], ensure_ascii=False, sort_keys=True, allow_nan=False),
                  result["normalization_status"], json.dumps(result["normalization_warnings"], ensure_ascii=False),
                  timestamp, result["normalization_version"], row["id"]))
            counts["processed"] += 1
            counts[result["normalization_status"]] += 1
            counts["warning_count"] += len(result["normalization_warnings"])
            counts["records_with_warnings"] += bool(result["normalization_warnings"])
    return {**counts, "normalization_version": NORMALIZATION_VERSION}


def normalization_stats(db_path: Path) -> dict:
    """Read persisted states, including all versions; no synthetic metrics."""
    with connect(db_path) as connection:
        rows = connection.execute("SELECT normalization_status, normalization_warnings, normalization_version FROM materials").fetchall()
    counts = {"total": len(rows), "pending": 0, "successful": 0, "failed": 0, "warning_count": 0, "records_with_warnings": 0, "outdated": 0}
    for row in rows:
        counts[row["normalization_status"]] += 1
        warnings = json.loads(row["normalization_warnings"])
        counts["warning_count"] += len(warnings)
        counts["records_with_warnings"] += bool(warnings)
        counts["outdated"] += row["normalization_version"] is not None and row["normalization_version"] != NORMALIZATION_VERSION
    return {**counts, "normalization_version": NORMALIZATION_VERSION}


def material_attributes(db_path: Path, material_id: int) -> dict | None:
    """Return raw and derived views side by side; JSON fields become objects."""
    with connect(db_path) as connection:
        row = connection.execute("SELECT * FROM materials WHERE id = ?", (material_id,)).fetchone()
    if row is None:
        return None
    result = dict(row)
    result["extracted_attributes"] = json.loads(result["extracted_attributes"]) if result["extracted_attributes"] else None
    result["normalization_warnings"] = json.loads(result["normalization_warnings"])
    return result
