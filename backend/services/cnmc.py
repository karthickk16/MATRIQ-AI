"""Day 3, flow-chart steps 10-13: human approval, CNMC generation, legacy code
mapping and the knowledge base (versioned master records with an audit trail).

CNMC format: CNMC-<FAMILY>-<6-digit serial>-<check digit>, e.g. CNMC-VLV-000012-4.
Each original CPSE record keeps its own code; it simply gains a cnmc_code link,
so the mapping is many-to-one and fully reversible.
"""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path

from backend.database import connect
from backend.services.matching import audit, comparable_attributes, label, now

FAMILY_CODES = {
    "Fasteners": "FST", "Bolts": "FST", "Nuts": "FST", "Pipes": "PIP", "Valves": "VLV", "Bearings": "BRG",
    "Motors": "MTR", "Pumps": "PMP", "Electrical components": "ELC",
}


class DecisionError(ValueError):
    pass


def _family(category: str | None) -> str:
    return FAMILY_CODES.get(category or "", "GEN")


def check_digit(body: str) -> int:
    return sum((i + 1) * ord(ch) for i, ch in enumerate(body)) % 10


def _next_code(connection, category: str | None) -> str:
    family = _family(category)
    row = connection.execute("SELECT code FROM cnmc_codes WHERE code LIKE ? ORDER BY code DESC LIMIT 1",
                             (f"CNMC-{family}-%",)).fetchone()
    serial = int(row["code"].split("-")[2]) + 1 if row else 1
    return f"CNMC-{family}-{serial:06d}-{check_digit(f'{family}{serial:06d}')}"


def _consensus(members: list[dict]) -> dict:
    """Most common stated value per attribute across the family (ties: first seen)."""
    values: dict[str, Counter] = {}
    for m in members:
        attrs, _ = comparable_attributes(json.loads(m["extracted_attributes"] or "{}"))
        for name, value in attrs.items():
            values.setdefault(name, Counter())[value] += 1
    return {name: counter.most_common(1)[0][0] for name, counter in sorted(values.items())}


def standard_description(category: str | None, attributes: dict, fallback: str) -> str:
    order = ("product_type", "component_type", "valve_type", "pump_type", "bearing_type", "model_number",
             "seal_suffix", "clearance_suffix", "nominal_size", "thread_diameter", "length", "thread_pitch",
             "dimensions", "schedule", "pressure_class", "material_grade", "material_standard",
             "strength_class", "power_rating", "voltage", "current", "frequency", "phase", "poles",
             "pole_count", "core_count", "conductor_area", "flow_rate", "head", "differential_pressure",
             "breaking_capacity", "trip_curve", "utilization_category", "efficiency_class", "mounting",
             "ingress_protection")
    suffix = {"poles": " POLE", "pole_count": "P", "phase": " PH", "core_count": "C"}
    prefix = {"thread_diameter": "M"}

    def show(name: str) -> str:
        value = attributes[name]
        if name in prefix:
            value = prefix[name] + value.replace(" mm", "")
        return value + suffix.get(name, "")

    parts = [show(name) for name in order if name in attributes]
    parts += [v for k, v in attributes.items() if k not in order and k != "material_type"]
    if not parts:
        return (fallback or "").upper()
    return ", ".join([(category or "MATERIAL").upper(), *parts])


def _refresh_master(connection, code: str) -> None:
    members = [dict(r) for r in connection.execute(
        "SELECT * FROM mapped_materials WHERE cnmc_code = ? ORDER BY id", (code,))]
    if not members:
        return
    attributes = _consensus(members)
    category = Counter(m["normalized_category"] for m in members).most_common(1)[0][0]
    connection.execute("""UPDATE cnmc_codes SET attributes = ?, standard_description = ?, category = ?,
                          version = version + 1, updated_at = ? WHERE code = ?""",
                       (json.dumps(attributes, ensure_ascii=False),
                        standard_description(category, attributes, members[0]["normalized_description"]),
                        category, now(), code))


def assign_cnmc(connection, material_ids: list[int], actor: str) -> str:
    """Link materials to one CNMC: reuse an existing one, merging families if two meet."""
    marks = ",".join("?" for _ in material_ids)
    rows = [dict(r) for r in connection.execute(f"SELECT * FROM mapped_materials WHERE id IN ({marks})", material_ids)]
    existing = sorted({r["cnmc_code"] for r in rows if r["cnmc_code"]})
    if existing:
        code = existing[0]
        for other in existing[1:]:
            connection.execute("UPDATE legacy_code_map SET cnmc_code = ?, mapped_by = ?, mapped_at = ? WHERE cnmc_code = ?",
                               (code, actor, now(), other))
            connection.execute("UPDATE cnmc_codes SET status = 'merged', merged_into = ?, updated_at = ? WHERE code = ?",
                               (code, now(), other))
            audit(connection, actor, "merge_cnmc", "cnmc", other, {"into": code})
    else:
        category = rows[0]["normalized_category"]
        code = _next_code(connection, category)
        connection.execute("""INSERT INTO cnmc_codes (code, category, standard_description, attributes, version,
                              created_at, updated_at) VALUES (?, ?, ?, '{}', 0, ?, ?)""",
                           (code, category, rows[0]["normalized_description"] or rows[0]["description"], now(), now()))
        audit(connection, actor, "create_cnmc", "cnmc", code, {"material_ids": material_ids})
    for material_id in material_ids:
        connection.execute("""INSERT INTO legacy_code_map (material_id, cnmc_code, mapped_by, mapped_at) VALUES (?,?,?,?)
                              ON CONFLICT (material_id) DO UPDATE SET cnmc_code = excluded.cnmc_code,
                              mapped_by = excluded.mapped_by, mapped_at = excluded.mapped_at""",
                           (material_id, code, actor, now()))
    _refresh_master(connection, code)
    return code


def decide(db_path: Path, candidate_id: int, action: str, reviewer: str, comment: str | None = None,
           *, automatic: bool = False) -> dict:
    """Approve or reject one candidate. Approving a blocked (critical conflict) pair needs a written reason."""
    if action not in ("approve", "reject"):
        raise DecisionError("action must be 'approve' or 'reject'")
    with connect(db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT * FROM match_candidates WHERE id = ?", (candidate_id,)).fetchone()
        if row is None:
            raise LookupError("Candidate not found.")
        if row["status"] not in ("pending", "blocked"):
            raise DecisionError(f"Candidate is already {row['status']}.")
        if action == "approve" and row["status"] == "blocked" and not (comment or "").strip():
            raise DecisionError("This pair has a critical specification conflict. Approving it needs a written justification.")
        status = "auto_approved" if automatic else ("approved" if action == "approve" else "rejected")
        connection.execute("UPDATE match_candidates SET status = ?, reviewer = ?, comment = ?, decided_at = ? WHERE id = ?",
                           (status, reviewer, comment, now(), candidate_id))
        code = assign_cnmc(connection, [row["left_id"], row["right_id"]], reviewer) if action == "approve" else None
        audit(connection, reviewer, status, "match_candidate", candidate_id,
              {"cnmc_code": code, "comment": comment, "final_score": row["final_score"]})
    return {"candidate_id": candidate_id, "status": status, "cnmc_code": code}


def auto_approve(db_path: Path) -> int:
    with connect(db_path) as connection:
        ids = [r[0] for r in connection.execute(
            "SELECT id FROM match_candidates WHERE route = 'auto' AND status = 'pending' ORDER BY final_score DESC")]
    for candidate_id in ids:
        decide(db_path, candidate_id, "approve", "matriq-auto", "Auto-mapped: score >= 97% and no open attributes",
               automatic=True)
    return len(ids)


def finalize_unique(db_path: Path, actor: str = "matriq-engine") -> int:
    """Materials with no open candidate and no CNMC are unique: give each its own code."""
    with connect(db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        ids = [r[0] for r in connection.execute("""
            SELECT m.id FROM mapped_materials m WHERE m.cnmc_code IS NULL AND m.normalization_status = 'successful'
              AND NOT EXISTS (SELECT 1 FROM match_candidates c WHERE c.status = 'pending'
                              AND (c.left_id = m.id OR c.right_id = m.id))""")]
        for material_id in ids:
            assign_cnmc(connection, [material_id], actor)
    return len(ids)


# ---------------------------------------------------------------- reads

def _material_brief(connection, material_id: int) -> dict:
    r = connection.execute("""SELECT id, source_cpse, source_material_code, description, normalized_description,
                              normalized_category, normalized_uom, cnmc_code FROM mapped_materials WHERE id = ?""",
                           (material_id,)).fetchone()
    return dict(r) if r else {}


def _candidate(connection, row) -> dict:
    d = dict(row)
    for key in ("supporting", "conflicts", "missing"):
        d[key] = json.loads(d[key])
    d["left"] = _material_brief(connection, d["left_id"])
    d["right"] = _material_brief(connection, d["right_id"])
    return d


def list_candidates(db_path: Path, status: str | None, route: str | None, limit: int, offset: int) -> dict:
    where, params = [], []
    if status:
        where.append("status = ?")
        params.append(status)
    if route:
        where.append("route = ?")
        params.append(route)
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    with connect(db_path) as connection:
        total = connection.execute("SELECT COUNT(*) FROM match_candidates" + clause, params).fetchone()[0]
        rows = connection.execute("SELECT * FROM match_candidates" + clause +
                                  " ORDER BY final_score DESC, id LIMIT ? OFFSET ?", [*params, limit, offset]).fetchall()
        return {"total": total, "items": [_candidate(connection, r) for r in rows]}


def get_candidate(db_path: Path, candidate_id: int) -> dict | None:
    with connect(db_path) as connection:
        row = connection.execute("SELECT * FROM match_candidates WHERE id = ?", (candidate_id,)).fetchone()
        return _candidate(connection, row) if row else None


def list_cnmc(db_path: Path, query: str | None, limit: int, offset: int) -> dict:
    where, params = "WHERE c.status = 'active'", []
    if query:
        where += " AND (c.code LIKE ? OR c.standard_description LIKE ?)"
        params += [f"%{query}%"] * 2
    with connect(db_path) as connection:
        total = connection.execute(f"SELECT COUNT(*) FROM cnmc_codes c {where}", params).fetchone()[0]
        rows = connection.execute(f"""
            SELECT c.*, COUNT(m.id) AS member_count, COUNT(DISTINCT m.source_cpse) AS cpse_count
            FROM cnmc_codes c LEFT JOIN mapped_materials m ON m.cnmc_code = c.code {where}
            GROUP BY c.code ORDER BY member_count DESC, c.code LIMIT ? OFFSET ?""", [*params, limit, offset]).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["attributes"] = {label(k): v for k, v in json.loads(d["attributes"]).items()}
        items.append(d)
    return {"total": total, "items": items}


def get_cnmc(db_path: Path, code: str) -> dict | None:
    with connect(db_path) as connection:
        row = connection.execute("SELECT * FROM cnmc_codes WHERE code = ?", (code,)).fetchone()
        if row is None:
            return None
        d = dict(row)
        d["attributes"] = {label(k): v for k, v in json.loads(d["attributes"]).items()}
        d["members"] = [dict(r) for r in connection.execute(
            """SELECT id, source_cpse, source_material_code, description, normalized_uom FROM mapped_materials
               WHERE cnmc_code = ? ORDER BY source_cpse, source_material_code""", (code,))]
        d["history"] = [dict(r) | {"details": json.loads(r["details"])} for r in connection.execute(
            "SELECT * FROM audit_log WHERE entity_id = ? OR details LIKE ? ORDER BY id", (code, f'%"{code}"%'))]
    return d


def legacy_map(db_path: Path, limit: int, offset: int) -> list[dict]:
    with connect(db_path) as connection:
        return [dict(r) for r in connection.execute("""
            SELECT m.cnmc_code, c.standard_description, m.source_cpse, m.source_material_code, m.description, m.id
            FROM mapped_materials m JOIN cnmc_codes c ON c.code = m.cnmc_code
            ORDER BY m.cnmc_code, m.source_cpse, m.source_material_code LIMIT ? OFFSET ?""", (limit, offset))]


def lookup(db_path: Path, source_cpse: str, source_material_code: str) -> dict | None:
    """ERP integration: one CPSE's legacy code -> CNMC -> the equivalent code in every other CPSE."""
    with connect(db_path) as connection:
        row = connection.execute("""SELECT id, source_cpse, source_material_code, description, cnmc_code
                                    FROM mapped_materials WHERE source_cpse = ? AND source_material_code = ?
                                    ORDER BY id LIMIT 1""", (source_cpse, source_material_code)).fetchone()
        if row is None:
            return None
        equivalents = [] if not row["cnmc_code"] else [dict(r) for r in connection.execute(
            """SELECT source_cpse, source_material_code, description FROM mapped_materials
               WHERE cnmc_code = ? AND id != ? ORDER BY source_cpse""", (row["cnmc_code"], row["id"]))]
    return {"material": dict(row), "cnmc_code": row["cnmc_code"], "equivalents": equivalents}


def recent_audit(db_path: Path, limit: int) -> list[dict]:
    with connect(db_path) as connection:
        return [dict(r) | {"details": json.loads(r["details"])}
                for r in connection.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))]
