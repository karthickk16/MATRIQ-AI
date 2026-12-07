"""Day 3, flow-chart step 14: procurement intelligence on top of the CNMC master.

Needs an inventory snapshot (price, stock, annual demand, last issue date) per
CPSE material code, uploaded separately from the material master, the way ERP
stock reports usually arrive. Without one, every figure here is reported as
null rather than estimated.
"""

from __future__ import annotations

import csv
from datetime import date, datetime, timezone
import io
from pathlib import Path

from backend.database import connect
from backend.services.importer import ImportValidationError, MAX_ROWS, MAX_UPLOAD_BYTES

DEAD_STOCK_DAYS = 365
INVENTORY_COLUMNS = ("source_cpse", "source_material_code", "plant", "unit_price", "stock_qty",
                     "annual_demand", "last_issue_date")
NUMERIC = ("unit_price", "stock_qty", "annual_demand")


def parse_inventory(content: bytes) -> list[dict]:
    if len(content) > MAX_UPLOAD_BYTES:
        raise ImportValidationError("Upload exceeds 5 MB.", 413)
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ImportValidationError("CSV files must use UTF-8 encoding.") from exc
    reader = csv.DictReader(io.StringIO(text, newline=""))
    missing = {"source_cpse", "source_material_code"} - set(reader.fieldnames or [])
    if missing:
        raise ImportValidationError("Missing required columns: " + ", ".join(sorted(missing)))
    records, errors = [], []
    for number, row in enumerate(reader, start=2):
        if number > MAX_ROWS + 1:
            raise ImportValidationError("Files may contain at most 10,000 data rows.", 413)
        record = {k: (row.get(k) or "").strip() or None for k in INVENTORY_COLUMNS}
        if not record["source_cpse"] or not record["source_material_code"]:
            errors.append(f"Row {number}: source_cpse and source_material_code are required.")
            continue
        try:
            for k in NUMERIC:
                if record[k] is not None:
                    record[k] = float(record[k])
                    if record[k] < 0:
                        raise ValueError
            if record["last_issue_date"]:
                date.fromisoformat(record["last_issue_date"])
        except ValueError:
            errors.append(f"Row {number}: prices/quantities must be non-negative numbers and dates YYYY-MM-DD.")
            continue
        records.append(record)
    if errors:
        raise ImportValidationError("Validation failed (first 20 errors): " + " ".join(errors[:20]))
    return records


def import_inventory(db_path: Path, records: list[dict], filename: str) -> dict:
    timestamp = datetime.now(timezone.utc).isoformat()
    with connect(db_path) as connection:
        for r in records:
            connection.execute("""
                INSERT INTO inventory (source_cpse, source_material_code, plant, unit_price, stock_qty, annual_demand,
                                       last_issue_date, source_filename, imported_at)
                VALUES (?,?,?,?,?,?,?,?,?)
                ON CONFLICT (source_cpse, source_material_code, plant) DO UPDATE SET
                    unit_price = excluded.unit_price, stock_qty = excluded.stock_qty,
                    annual_demand = excluded.annual_demand, last_issue_date = excluded.last_issue_date,
                    source_filename = excluded.source_filename, imported_at = excluded.imported_at""",
                (*[r[k] for k in INVENTORY_COLUMNS], filename, timestamp))
    return {"imported_count": len(records), "source_filename": filename, "imported_at": timestamp}


def _days_since(value: str | None, today: date) -> int | None:
    try:
        return (today - date.fromisoformat(value[:10])).days if value else None
    except ValueError:
        return None


def insights(db_path: Path, today: date | None = None) -> dict:
    today = today or date.today()
    with connect(db_path) as connection:
        inventory_rows = connection.execute("SELECT COUNT(*) FROM inventory").fetchone()[0]
        rows = [dict(r) for r in connection.execute("""
            SELECT m.cnmc_code, c.standard_description, c.category, m.source_cpse, m.source_material_code,
                   i.plant, i.unit_price, i.stock_qty, i.annual_demand, i.last_issue_date
            FROM mapped_materials m
            JOIN cnmc_codes c ON c.code = m.cnmc_code AND c.status = 'active'
            JOIN inventory i ON i.source_cpse = m.source_cpse AND i.source_material_code = m.source_material_code
            ORDER BY m.cnmc_code""")]
    if not inventory_rows:
        return {"inventory_loaded": False, "joint_procurement": [], "stock_transfers": [],
                "totals": {"potential_savings": None, "dead_stock_value": None, "transfer_value": None,
                           "shared_cnmcs": None}}
    families: dict[str, list[dict]] = {}
    for r in rows:
        families.setdefault(r["cnmc_code"], []).append(r)

    joint, transfers = [], []
    savings_total = dead_total = 0.0
    for code, members in families.items():
        cpses = sorted({m["source_cpse"] for m in members})
        priced = [m for m in members if m["unit_price"] is not None]
        best = min((m["unit_price"] for m in priced), default=None)
        worst = max((m["unit_price"] for m in priced), default=None)
        savings = sum((m["unit_price"] - best) * (m["annual_demand"] or 0) for m in priced) if priced else 0.0
        idle = [m for m in members if (m["stock_qty"] or 0) > 0 and not m["annual_demand"]
                and (_days_since(m["last_issue_date"], today) or 0) >= DEAD_STOCK_DAYS]
        needing = [m for m in members if (m["annual_demand"] or 0) > 0]
        for d in idle:
            dead_total += (d["stock_qty"] or 0) * (d["unit_price"] or 0)
            for n in needing:
                if n["source_cpse"] == d["source_cpse"] and n["plant"] == d["plant"]:
                    continue
                qty = min(d["stock_qty"], n["annual_demand"])
                transfers.append({
                    "cnmc_code": code, "standard_description": d["standard_description"],
                    "from_cpse": d["source_cpse"], "from_code": d["source_material_code"], "from_plant": d["plant"],
                    "idle_days": _days_since(d["last_issue_date"], today),
                    "to_cpse": n["source_cpse"], "to_code": n["source_material_code"], "to_plant": n["plant"],
                    "qty": qty, "value": round(qty * (n["unit_price"] or d["unit_price"] or 0), 2)})
        if len(cpses) >= 2:
            savings_total += savings
            joint.append({
                "cnmc_code": code, "standard_description": members[0]["standard_description"],
                "category": members[0]["category"], "cpses": cpses, "records": len(members),
                "annual_demand": sum(m["annual_demand"] or 0 for m in members),
                "best_price": best, "worst_price": worst,
                "price_spread_pct": round((worst - best) / best * 100, 1) if best else None,
                "savings": round(savings, 2),
                "prices": [{"cpse": m["source_cpse"], "code": m["source_material_code"], "plant": m["plant"],
                            "price": m["unit_price"], "demand": m["annual_demand"], "stock": m["stock_qty"]}
                           for m in members]})
    joint.sort(key=lambda o: o["savings"], reverse=True)
    transfers.sort(key=lambda t: t["value"], reverse=True)
    return {"inventory_loaded": True, "joint_procurement": joint, "stock_transfers": transfers,
            "totals": {"potential_savings": round(savings_total, 2), "dead_stock_value": round(dead_total, 2),
                       "transfer_value": round(sum(t["value"] for t in transfers), 2), "shared_cnmcs": len(joint)}}


def overview(db_path: Path) -> dict:
    """Day 3 counts for the dashboard, read straight from SQLite."""
    with connect(db_path) as connection:
        one = lambda sql: connection.execute(sql).fetchone()[0]  # noqa: E731
        statuses = {r[0]: r[1] for r in connection.execute(
            "SELECT status, COUNT(*) FROM match_candidates GROUP BY status")}
        routes = {r[0]: r[1] for r in connection.execute(
            "SELECT route, COUNT(*) FROM match_candidates WHERE status = 'pending' GROUP BY route")}
        mapped = one("SELECT COUNT(*) FROM legacy_code_map")
        cnmcs = one("SELECT COUNT(*) FROM cnmc_codes WHERE status = 'active'")
        shared = one("""SELECT COUNT(*) FROM (SELECT cnmc_code FROM mapped_materials WHERE cnmc_code IS NOT NULL
                        GROUP BY cnmc_code HAVING COUNT(DISTINCT source_cpse) > 1)""")
    return {
        "candidates_by_status": statuses,
        "review_queue": {"manual": routes.get("manual", 0), "expert": routes.get("expert", 0)},
        "blocked_conflicts": statuses.get("blocked", 0),
        "auto_approved": statuses.get("auto_approved", 0),
        "materials_mapped": mapped,
        "active_cnmcs": cnmcs,
        "cross_cpse_cnmcs": shared,
        "records_per_cnmc": round(mapped / cnmcs, 2) if cnmcs else None,
    }
