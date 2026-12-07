"""Day 3, flow-chart steps 4-9: semantic embedding, top-K vector search,
compatibility check, conflict detection, match scoring and confidence routing.

Inputs are the Day 2 results already stored on each material
(normalized_description, normalized_category, extracted_attributes); the
original records are never modified here.

    final = 0.30 * semantic + 0.50 * attribute + 0.20 * evidence

semantic  : cosine similarity of the description embeddings (wording)
attribute : share of the attributes both records state that agree
evidence  : how much both records actually state (coverage), UOM agreement,
            and model number agreement

Routing (flow chart step 9):
    >= 0.97                -> auto mapping (still audited and reversible)
    0.90 - 0.97            -> manual review (engineering review)
    < 0.90                 -> expert review (needs attention)
    any critical conflict  -> blocked, shown to experts, never auto-merged
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re

import numpy as np
from scipy.sparse import hstack
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize as l2_normalize

from backend.database import connect

MATCHING_VERSION = "3.0.0"
W_SEMANTIC, W_ATTRIBUTE, W_EVIDENCE = 0.30, 0.50, 0.20
AUTO_THRESHOLD = 0.97
MANUAL_THRESHOLD = 0.90
CONFLICT_CAP = 0.89          # a pair with a critical conflict can never reach review/auto bands
MIN_KEEP_SCORE = 0.60        # below this, a conflict-free pair is noise, not a candidate
MIN_CONFLICT_AGREEMENT = 0.5  # look-alike = most specs agree but at least one critical differs
TOP_K = 8

# Attributes that describe an item but do not change what it *is*. Everything
# else that Day 2 extracts (grade, size, pressure class, seal, clearance,
# voltage, poles, ...) is treated as critical: a mismatch blocks harmonization.
NON_CRITICAL: set[str] = set()
# material_type ("STAINLESS STEEL") is only redundant when both records also state
# material_grade ("SS304"); then the grade decides. Otherwise it is critical.
REDUNDANT_WITH = {"material_type": "material_grade"}

ATTRIBUTE_LABELS = {
    "material_grade": "Material grade", "material_type": "Material type", "product_type": "Product type",
    "nominal_size": "Nominal size", "thread_diameter": "Thread diameter", "voltage": "Voltage",
    "material_standard": "Material standard", "schedule": "Schedule", "valve_type": "Valve type",
    "pressure_class": "Pressure class", "component_type": "Component type", "frequency": "Frequency",
    "length": "Length", "thread_pitch": "Thread pitch", "bearing_type": "Bearing type",
    "model_number": "Model / designation", "seal_suffix": "Seal", "clearance_suffix": "Internal clearance",
    "dimensions": "Dimensions", "pump_type": "Pump type", "flow_rate": "Flow rate",
    "power_rating": "Power rating", "phase": "Phase", "poles": "Poles",
    "efficiency_class": "Efficiency class", "mounting": "Mounting", "ingress_protection": "IP rating",
    "supply_type": "Supply type", "current": "Current", "pole_count": "Pole count",
    "strength_class": "Strength class", "standard_grade": "Standard grade", "head": "Head",
    "differential_pressure": "Differential pressure", "conductor_area": "Conductor area",
    "breaking_capacity": "Breaking capacity", "trip_curve": "Trip curve",
    "utilization_category": "Utilization category", "core_count": "Core count",
    "unspecified_size": "Size (role unclear)", "pressure_rating": "Pressure rating",
    "conductor": "Conductor", "insulation": "Insulation", "armouring": "Armouring",
    "pipe_construction": "Pipe construction", "end_connection": "End connection", "flange_face": "Flange face",
    "plating": "Finish / plating",
}


# Safety net independent of the extractor: mutually exclusive spec words. If each
# description states exactly one word of a group and they differ, that is a
# critical conflict even when no structured attribute captured it.
EXCLUSIVE_TERMS = {
    "conductor": ("COPPER", "ALUMINIUM"),
    "insulation": ("XLPE", "PVC"),
    "armouring": ("ARMOURED", "UNARMOURED"),
    "pipe_construction": ("SEAMLESS", "ERW"),
    "end_connection": ("FLANGED", "THREADED", "BUTT WELD", "SOCKET WELD"),
    "flange_face": ("RAISED FACE", "FLAT FACE"),
    "plating": ("ZINC PLATED", "HOT DIP GALVANIZED", "BLACK"),
}


def term_conflicts(left_text: str, right_text: str) -> list[dict]:
    found = []
    for group, terms in EXCLUSIVE_TERMS.items():
        def present(text: str) -> set[str]:
            upper = f" {(text or '').upper().replace('-', ' ')} "
            return {t for t in terms if re.search(rf"(?<![A-Z]){re.escape(t)}(?![A-Z])", upper)}
        lt, rt = present(left_text), present(right_text)
        if len(lt) == 1 and len(rt) == 1 and lt != rt:
            found.append({"attribute": group, "label": label(group), "left": lt.pop(), "right": rt.pop(),
                          "critical": True, "source": "description terms"})
    return found


def label(name: str) -> str:
    return ATTRIBUTE_LABELS.get(name, name.replace("_", " ").capitalize())


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------------------------------------------------------------- attributes

def _display_value(value) -> str:
    if isinstance(value, (list, tuple)):
        return " X ".join(_display_value(v) for v in value)
    text = re.sub(r"\s+", " ", str(value).upper().strip())
    return format(float(text), "g") if re.fullmatch(r"\d+(\.\d+)?", text) else text


def comparison_key(display: str) -> str:
    """Compare designations, not formatting: 'ASTM A106' == 'A106', '6205-2RS' == '6205 2RS'."""
    text = re.sub(r"^(ASTM|ASME|ANSI|IS|DIN|ISO)\s+", "", display)
    return re.sub(r"[\s\-_/]+", "", text)


def comparable_attributes(extracted: dict | None) -> tuple[dict, list[str]]:
    """Day 2 attributes -> {name: 'VALUE UNIT'}. Ambiguous or unselected values
    are reported separately so they can never silently count as agreement."""
    values, ambiguous = {}, []
    for name, item in (extracted or {}).items():
        if not isinstance(item, dict):
            continue
        if item.get("ambiguous") or item.get("value") in (None, ""):
            ambiguous.append(name)
            continue
        unit = (item.get("unit") or "").strip()
        # Keep the designation system: DN 50 is not NPS 50, PN 16 is not CLASS 150.
        system = (item.get("system") or "").strip().upper()
        if "UNSPECIFIED" in system or system in ("ASME", "ANSI"):
            system = "CLASS"  # "CL150" names the same pressure class as "ASME Class 150"
        values[name] = " ".join(x for x in (system, _display_value(item["value"]), unit) if x)
    return values, ambiguous


# ---------------------------------------------------------------- embeddings

class Embedder:
    """Local TF-IDF (word + character n-grams) by default: offline, free, deterministic.
    Set MATRIQ_EMBEDDINGS=openai with OPENAI_API_KEY to use OpenAI embeddings; the
    rest of the pipeline is unchanged because both return L2-normalised vectors."""

    def __init__(self) -> None:
        self.backend = os.environ.get("MATRIQ_EMBEDDINGS", "tfidf").lower()

    def encode(self, texts: list[str]) -> np.ndarray:
        if self.backend == "openai":  # pragma: no cover - requires network and a key
            return self._openai(texts)
        word = TfidfVectorizer(analyzer="word", token_pattern=r"[^\s;,/]+", sublinear_tf=True)
        char = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)
        matrix = hstack([word.fit_transform(texts) * 0.6, char.fit_transform(texts) * 0.4]).tocsr()
        return l2_normalize(matrix).toarray().astype(np.float32)

    @staticmethod
    def _openai(texts: list[str]) -> np.ndarray:  # pragma: no cover
        import httpx

        model = os.environ.get("MATRIQ_OPENAI_MODEL", "text-embedding-3-small")
        vectors: list[list[float]] = []
        for start in range(0, len(texts), 256):
            response = httpx.post("https://api.openai.com/v1/embeddings",
                                  headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"},
                                  json={"model": model, "input": texts[start:start + 256]}, timeout=60)
            response.raise_for_status()
            vectors.extend(item["embedding"] for item in response.json()["data"])
        array = np.asarray(vectors, dtype=np.float32)
        return array / np.linalg.norm(array, axis=1, keepdims=True)


def embedding_text(material: dict) -> str:
    """Normalized wording plus the extracted spec, so equal specs written differently land close."""
    values, _ = comparable_attributes(material.get("attributes"))
    spec = " ".join(f"{k}={v}" for k, v in sorted(values.items()))
    return f"{(material.get('normalized_description') or material['description']).lower()} | {spec.lower()}"


def top_k_pairs(vectors: np.ndarray, groups: list[str | None], k: int = TOP_K,
                min_similarity: float = 0.30) -> list[tuple[int, int, float]]:
    """Top-K neighbours per row inside the same category block (a bearing is never compared
    with a cable). Returns unique (i, j, cosine) with i < j."""
    sims = vectors @ vectors.T
    np.fill_diagonal(sims, -1.0)
    g = np.asarray([x or "" for x in groups], dtype=object)
    same_block = (g[:, None] == g[None, :]) | (g[:, None] == "") | (g[None, :] == "")
    sims = np.where(same_block, sims, -1.0)
    k = max(1, min(k, len(vectors) - 1))
    pairs: dict[tuple[int, int], float] = {}
    for i in range(len(vectors)):
        for j in np.argpartition(-sims[i], k - 1)[:k]:
            score = float(sims[i, j])
            if j != i and score >= min_similarity:
                pairs[(min(i, int(j)), max(i, int(j)))] = score
    return [(a, b, s) for (a, b), s in pairs.items()]


# ---------------------------------------------------------------- scoring

@dataclass
class MatchResult:
    semantic: float
    attribute: float
    evidence: float
    final: float
    route: str
    relation: str
    supporting: list[dict]
    conflicts: list[dict]
    missing: list[dict]

    def to_dict(self) -> dict:
        return asdict(self)


def score_pair(left: dict, right: dict, semantic: float) -> MatchResult:
    """left/right: dicts with category, attributes (Day 2 format), uom."""
    la, l_amb = comparable_attributes(left.get("attributes"))
    ra, r_amb = comparable_attributes(right.get("attributes"))
    supporting, conflicts, missing = [], [], []

    if left.get("category") and right.get("category") and left["category"] != right["category"]:
        conflicts.append({"attribute": "category", "label": "Category", "left": left["category"],
                          "right": right["category"], "critical": True})

    names = sorted(set(la) | set(ra) | set(l_amb) | set(r_amb))

    def is_critical(name: str) -> bool:
        stronger = REDUNDANT_WITH.get(name)
        return name not in NON_CRITICAL and not (stronger and stronger in la and stronger in ra)

    compared = agreed = 0
    for name in names:
        lv, rv = la.get(name), ra.get(name)
        if lv is None or rv is None:
            reason = "ambiguous" if name in l_amb or name in r_amb else "stated on one side only"
            missing.append({"attribute": name, "label": label(name), "left": lv, "right": rv, "reason": reason})
            continue
        compared += 1
        if comparison_key(lv) == comparison_key(rv):
            agreed += 1
            supporting.append({"attribute": name, "label": label(name), "value": lv, "critical": is_critical(name)})
        else:
            conflicts.append({"attribute": name, "label": label(name), "left": lv, "right": rv,
                              "critical": is_critical(name)})

    stated = {c["attribute"] for c in conflicts}
    for extra in term_conflicts(left.get("normalized_description") or left.get("description", ""),
                                right.get("normalized_description") or right.get("description", "")):
        if extra["attribute"] not in stated:
            conflicts.append(extra)
            compared += 1

    attribute = agreed / compared if compared else 0.0
    coverage = compared / len(names) if names else 0.0
    evidence = 0.70 * coverage
    lu, ru = (left.get("uom") or "").lower(), (right.get("uom") or "").lower()
    evidence += (0.15 if lu == ru else 0.0) if lu and ru else 0.075
    lm, rm = la.get("model_number"), ra.get("model_number")
    evidence += (0.15 if comparison_key(lm) == comparison_key(rm) else 0.0) if lm and rm else 0.075
    evidence = min(1.0, evidence)

    final = W_SEMANTIC * semantic + W_ATTRIBUTE * attribute + W_EVIDENCE * evidence
    critical = any(c["critical"] for c in conflicts)
    # A critical spec stated on one side only cannot be confirmed by an engineer from these
    # two records alone, so it goes to expert review rather than routine manual approval.
    incomplete = any(is_critical(m["attribute"]) for m in missing)
    if critical:
        final = min(final, CONFLICT_CAP)
        route, relation = "expert", "conflict"
    elif final >= AUTO_THRESHOLD and not missing:
        route, relation = "auto", "duplicate"
    elif final >= MANUAL_THRESHOLD and not incomplete:
        route, relation = "manual", "equivalent"
    else:
        route, relation = "expert", "similar"
    return MatchResult(round(semantic, 4), round(attribute, 4), round(evidence, 4), round(final, 4),
                       route, relation, supporting, conflicts, missing)


def keep_candidate(result: MatchResult) -> bool:
    """Drop clearly different items; keep duplicates, uncertain pairs and dangerous look-alikes."""
    if result.relation == "conflict":
        return result.attribute >= MIN_CONFLICT_AGREEMENT
    return result.final >= MIN_KEEP_SCORE


# ---------------------------------------------------------------- persistence

def load_materials(connection) -> list[dict]:
    rows = connection.execute("""
        SELECT id, source_cpse, source_material_code, description, normalized_description,
               normalized_category, normalized_uom, extracted_attributes
        FROM materials WHERE normalization_status = 'successful' ORDER BY id""").fetchall()
    return [{"id": r["id"], "source_cpse": r["source_cpse"], "source_material_code": r["source_material_code"],
             "description": r["description"], "normalized_description": r["normalized_description"],
             "category": r["normalized_category"], "uom": r["normalized_uom"],
             "attributes": json.loads(r["extracted_attributes"]) if r["extracted_attributes"] else {}}
            for r in rows]


def audit(connection, actor: str, action: str, entity: str, entity_id, details: dict | None = None) -> None:
    connection.execute("INSERT INTO audit_log (ts, actor, action, entity, entity_id, details) VALUES (?,?,?,?,?,?)",
                       (now(), actor, action, entity, None if entity_id is None else str(entity_id),
                        json.dumps(details or {}, ensure_ascii=False)))


def run_matching(db_path: Path, *, k: int = TOP_K, actor: str = "matriq-engine") -> dict:
    """Score every normalized material against its nearest neighbours. Pairs that a human
    already decided are kept as they are; open pairs are recomputed from scratch."""
    with connect(db_path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        materials = load_materials(connection)
        counts = {"materials": len(materials), "candidates": 0, "auto": 0, "manual": 0, "expert": 0,
                  "blocked_conflicts": 0, "matching_version": MATCHING_VERSION}
        if len(materials) < 2:
            return counts
        vectors = Embedder().encode([embedding_text(m) for m in materials])
        pairs = top_k_pairs(vectors, [m["category"] for m in materials], k=k)
        decided = {(r[0], r[1]) for r in connection.execute(
            "SELECT left_id, right_id FROM match_candidates WHERE status NOT IN ('pending', 'blocked')")}
        connection.execute("DELETE FROM match_candidates WHERE status IN ('pending', 'blocked')")
        timestamp = now()
        for i, j, similarity in pairs:
            left, right = materials[i], materials[j]
            if (left["id"], right["id"]) in decided:
                continue
            result = score_pair(left, right, similarity)
            if not keep_candidate(result):
                continue
            status = "blocked" if result.relation == "conflict" else "pending"
            connection.execute("""
                INSERT INTO match_candidates (left_id, right_id, semantic_score, attribute_score, evidence_score,
                    final_score, route, relation, supporting, conflicts, missing, status, created_at, matching_version)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (left["id"], right["id"], result.semantic, result.attribute, result.evidence, result.final,
                 result.route, result.relation, json.dumps(result.supporting, ensure_ascii=False),
                 json.dumps(result.conflicts, ensure_ascii=False), json.dumps(result.missing, ensure_ascii=False),
                 status, timestamp, MATCHING_VERSION))
            counts["candidates"] += 1
            counts["blocked_conflicts" if status == "blocked" else result.route] += 1
        audit(connection, actor, "run_matching", "match_candidates", None, counts)
    return counts
