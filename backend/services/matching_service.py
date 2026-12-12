"""Own matching snapshots, transactions, durable run states and read APIs."""

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import logging

from backend.database import ORIGINAL_COLUMNS, connect
from backend.migrations import NORMALIZATION_COLUMNS
from backend.matching_lock import MatchingBusy, matching_lock
from backend.services.matching_config import ALGORITHM_VERSION, Classification, MatchingLimitError
from backend.services.matching_engine import industrial_tokens, retrieve_candidates
from backend.services.normalization import NORMALIZATION_VERSION
from backend.services.normalization_service import normalize_material
from backend.services.review_identity import project_reviews

MAX_CATALOGUE_RECORDS = 10000
MAX_SNAPSHOT_BYTES = 64 * 1024 * 1024
MAX_RESULT_BYTES = 64 * 1024 * 1024
MAX_TEXT_LENGTH = 10000
JSON_FIELDS = ("left_snapshot", "right_snapshot", "matching_attributes", "conflicting_attributes",
               "missing_or_ambiguous_attributes", "explanation")


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


class MatchingRunError(Exception):
    def __init__(self, message, run_id=None, status_code=500):
        super().__init__(message)
        self.run_id, self.status_code = run_id, status_code


def read_snapshot(connection):
    """Snapshot only materials, never matching tables. Bound data before fetching."""
    # Fixed schema constants, never user-supplied SQL identifiers. Include all
    # fields: a long filename/category/UOM must not bypass the memory bound.
    sizes = " + ".join(f"COALESCE(length(CAST({name} AS BLOB)),0)" for name in (*ORIGINAL_COLUMNS, *NORMALIZATION_COLUMNS))
    volume = connection.execute("SELECT COUNT(*),COALESCE(SUM(" + sizes + "),0) FROM materials").fetchone()
    if volume[0] > MAX_CATALOGUE_RECORDS or volume[1] > MAX_SNAPSHOT_BYTES:
        raise MatchingLimitError("Catalogue exceeds the supported 10,000-row or 64 MiB snapshot limit.")
    rows = [dict(row) for row in connection.execute("SELECT * FROM materials ORDER BY id")]
    digest = hashlib.sha256()
    for row in rows:
        digest.update(encode(row).encode("utf-8"))
        digest.update(b"\n")
    return rows, digest.hexdigest()


def current_fingerprint(db_path):
    try:
        with connect(db_path) as connection:
            connection.execute("BEGIN")
            return read_snapshot(connection)[1]
    except ValueError:
        # A catalogue that outgrew the retrieval bounds cannot validate an old run.
        return None


def eligible_records(rows):
    eligible, excluded = [], Counter()
    for source in rows:
        reason = None
        status = source["normalization_status"]
        if status != "successful":
            reason = status if status in ("pending", "failed") else "invalid_normalization_status"
        elif source["normalization_version"] != NORMALIZATION_VERSION:
            reason = "outdated_normalization"
        elif not isinstance(source["normalized_description"], str) or not source["normalized_description"].strip():
            reason = "empty_normalized_description"
        elif len(source["normalized_description"]) > MAX_TEXT_LENGTH:
            reason = "description_too_long"
        elif not industrial_tokens(source["normalized_description"]):
            reason = "empty_vocabulary"
        if reason:
            excluded[reason] += 1
            continue
        row = source.copy()
        try:
            row["extracted_attributes"] = json.loads(row["extracted_attributes"])
            row["normalization_warnings"] = json.loads(row["normalization_warnings"])
            if not isinstance(row["extracted_attributes"], dict) or any(not isinstance(v, dict) for v in row["extracted_attributes"].values()):
                raise ValueError("Invalid attributes")
            if not isinstance(row["normalization_warnings"], list) or any(not isinstance(v, str) for v in row["normalization_warnings"]):
                raise ValueError("Invalid warnings")
        except (ValueError, TypeError):
            excluded["invalid_normalization_json"] += 1
            continue
        # Day 2 predates source revision hashes. Recompute its pure transform
        # only to validate the stored interpretation, never to write new values.
        # This prevents a new run recommending a row externally edited since
        # normalization, even if its status/version still says 'successful'.
        try:
            expected = normalize_material(row)
        except ValueError:
            excluded["invalid_normalization_output"] += 1
            continue
        if any(row.get(key) != value for key, value in expected.items()):
            excluded["normalization_source_changed"] += 1
            continue
        eligible.append(row)
    return eligible, {"total_records": len(rows), "eligible_records": len(eligible),
                      "excluded_records": sum(excluded.values()), "excluded_reasons": dict(excluded),
                      "normalization_version": NORMALIZATION_VERSION}


def recover_matching_runs(db_path):
    """A free OS lock proves no cooperating worker owns a 'running' row."""
    try:
        with matching_lock(db_path):
            with connect(db_path) as connection:
                connection.execute("""UPDATE matching_runs SET status='interrupted', completed_at=?,
                    error='Worker stopped before publishing results; start a new run.' WHERE status='running'""", (utc_now(),))
    except MatchingBusy:
        pass  # A live run must never be marked interrupted by another worker.


def insert_candidates(connection, run_id, rows):
    """One transaction publishes every result or none; no partial visible runs."""
    for left, right, result in rows:
        connection.execute("""INSERT INTO match_candidates (
            run_id,left_material_id,right_material_id,left_source,right_source,left_category,right_category,
            left_snapshot,right_snapshot,cosine_similarity,rapidfuzz_similarity,combined_score,classification,
            matching_attributes,conflicting_attributes,missing_or_ambiguous_attributes,explanation,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (
                run_id, left["id"], right["id"], left["source_cpse"], right["source_cpse"],
                left["normalized_category"], right["normalized_category"], encode(left), encode(right),
                result["cosine_similarity"], result["rapidfuzz_similarity"], result["combined_score"], result["classification"],
                encode(result["matching_attributes"]), encode(result["conflicting_attributes"]),
                encode(result["missing_or_ambiguous_attributes"]), encode(result["explanation"]), utc_now()))


def run_matching(db_path, config):
    with matching_lock(db_path):
        # Recover a crashed predecessor while the lock proves exclusive ownership.
        with connect(db_path) as connection:
            connection.execute("""UPDATE matching_runs SET status='interrupted',completed_at=?,
                error='Worker stopped before publishing results; start a new run.' WHERE status='running'""", (utc_now(),))
            run_id = connection.execute("""INSERT INTO matching_runs
                (status,source_fingerprint,algorithm_version,configuration,created_at)
                VALUES ('running','',?,?,?)""", (ALGORITHM_VERSION, encode(config.model_dump()), utc_now())).lastrowid
        try:
            with connect(db_path) as connection:
                connection.execute("BEGIN")
                sources, fingerprint = read_snapshot(connection)
            records, summary = eligible_records(sources)
            with connect(db_path) as connection:
                connection.execute("UPDATE matching_runs SET source_fingerprint=?,summary=? WHERE id=?", (fingerprint, encode(summary), run_id))
            if len(records) > config.max_records:
                raise MatchingLimitError("Eligible record limit exceeded; max_records may be configured up to 5,000.")
            candidates, result_bytes = [], 0
            for left, right, result in retrieve_candidates(records, config):
                result_bytes += len(encode([left, right, result]).encode("utf-8"))
                if result_bytes > MAX_RESULT_BYTES:
                    raise MatchingLimitError("Candidate output exceeds the 64 MiB publication limit; reduce top_k.")
                candidates.append((left, right, result))
            summary["candidate_count"] = len(candidates)
            summary["classification_counts"] = dict(Counter(result["classification"] for _, _, result in candidates))
            # Material writes during computation are allowed. They make this
            # historical snapshot stale, never silently rewrite its explanations.
            with connect(db_path) as connection:
                connection.execute("BEGIN IMMEDIATE")
                try:
                    summary["stale_at_completion"] = read_snapshot(connection)[1] != fingerprint
                except ValueError:
                    summary["stale_at_completion"] = True
                insert_candidates(connection, run_id, candidates)
                connection.execute("UPDATE matching_runs SET status='completed',summary=?,completed_at=? WHERE id=?",
                                   (encode(summary), utc_now(), run_id))
        except Exception as exc:
            logging.getLogger(__name__).exception("Matching run %s failed", run_id)
            message = str(exc) if isinstance(exc, MatchingLimitError) else "Matching failed; no partial results were published."
            with connect(db_path) as connection:
                connection.execute("UPDATE matching_runs SET status='failed',error=?,completed_at=? WHERE id=?", (message, utc_now(), run_id))
            raise MatchingRunError(message, run_id, 413 if isinstance(exc, MatchingLimitError) else 500) from exc
    return matching_stats(db_path, run_id)


def describe_run(row, fingerprint):
    if row is None:
        return None
    run = dict(row)
    run["configuration"] = json.loads(run["configuration"])
    run["summary"] = json.loads(run["summary"])
    reasons = []
    if run["source_fingerprint"] != fingerprint:
        reasons.append("material_snapshot_changed")
    if run["status"] == "completed":
        if run["algorithm_version"] != ALGORITHM_VERSION:
            reasons.append("matching_algorithm_version_changed")
        if run["summary"].get("normalization_version") != NORMALIZATION_VERSION:
            reasons.append("normalization_version_changed")
    run["stale_reasons"] = reasons
    run["stale"] = bool(reasons)
    return run


def get_run(connection, run_id):
    if run_id is None:
        return connection.execute("SELECT * FROM matching_runs WHERE status='completed' ORDER BY id DESC LIMIT 1").fetchone()
    run = connection.execute("SELECT * FROM matching_runs WHERE id=?", (run_id,)).fetchone()
    if run is None:
        raise LookupError("Matching run not found.")
    return run


def matching_stats(db_path, run_id=None):
    recover_matching_runs(db_path)
    with connect(db_path) as connection:
        connection.execute('BEGIN')
        return matching_stats_snapshot(connection, run_id)


def matching_stats_snapshot(connection, run_id=None):
    """Caller owns one read transaction: counts and stale flags share a snapshot."""
    try:
        fingerprint = read_snapshot(connection)[1]
    except MatchingLimitError:
        fingerprint = None
    run = get_run(connection, run_id)
    latest = connection.execute("SELECT * FROM matching_runs ORDER BY id DESC LIMIT 1").fetchone()
    counts = {kind.value: 0 for kind in Classification}
    if run:
        counts.update({row[0]: row[1] for row in connection.execute(
            "SELECT classification,COUNT(*) FROM match_candidates WHERE run_id=? GROUP BY classification", (run["id"],))})
    facets = {"sources": [], "categories": [], "conflict_types": []}
    if run:
        for key, left, right in (("sources", "left_source", "right_source"), ("categories", "left_category", "right_category")):
            facets[key] = [row[0] for row in connection.execute(
                f"SELECT {left} AS value FROM match_candidates WHERE run_id=? UNION SELECT {right} FROM match_candidates WHERE run_id=? ORDER BY value",
                (run["id"], run["id"])) if row[0] is not None]
        facets["conflict_types"] = [row[0] for row in connection.execute("""SELECT DISTINCT json_extract(j.value,'$.attribute') AS attribute
            FROM match_candidates c, json_each(c.conflicting_attributes) j WHERE c.run_id=? ORDER BY attribute""", (run["id"],))]
    return {"run": describe_run(run, fingerprint), "latest_run": describe_run(latest, fingerprint),
            "candidate_count": sum(counts.values()), "classification_counts": counts, "facets": facets}


def list_matches(db_path, *, run_id=None, classification=None, category=None, source=None, limit=100, offset=0,
                 search=None, conflict_type=None, sort="score_desc", include_materials=False):
    fingerprint = current_fingerprint(db_path)
    with connect(db_path) as connection:
        run = get_run(connection, run_id)
        if not run or run["status"] != "completed":
            return {"items": [], "total": 0, "limit": limit, "offset": offset, "run": describe_run(run, fingerprint)}
        conditions, args = ["run_id=?"], [run["id"]]
        if classification:
            conditions.append("classification=?")
            args.append(classification)
        if category:
            conditions.append("(left_category=? OR right_category=?)")
            args.extend([category, category])
        if source:
            conditions.append("(left_source=? COLLATE NOCASE OR right_source=? COLLATE NOCASE)")
            args.extend([source, source])
        if search:
            term = "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            expressions = ["left_source", "right_source"] + [
                f"json_extract({side}_snapshot,'$.{field}')" for side in ("left", "right")
                for field in ("source_material_code", "description", "normalized_description")]
            conditions.append("(" + " OR ".join(expression + " LIKE ? ESCAPE '\\'" for expression in expressions) + ")")
            args.extend([term] * len(expressions))
        if conflict_type:
            conditions.append("EXISTS (SELECT 1 FROM json_each(match_candidates.conflicting_attributes) j WHERE json_extract(j.value,'$.attribute')=?)")
            args.append(conflict_type)
        where = " AND ".join(conditions)
        total = connection.execute("SELECT COUNT(*) FROM match_candidates WHERE " + where, args).fetchone()[0]
        extra = ""
        if include_materials:
            # Keep large attribute maps out of list rows. Source identities and
            # descriptions come from immutable run snapshots, never the live registry.
            for side in ("left", "right"):
                extra += ",json_object(" + ",".join(
                    f"'{field}',json_extract({side}_snapshot,'$.{field}')" for field in
                    ("source_material_code", "source_cpse", "description", "normalized_description")) + f") AS {side}_material"
            extra += ",conflicting_attributes"
        order = {"score_desc": "combined_score DESC,id", "score_asc": "combined_score ASC,id",
                 "newest": "id DESC", "oldest": "id ASC", "classification": "classification,combined_score DESC,id"}[sort]
        rows = connection.execute("""SELECT id,run_id,left_material_id,right_material_id,left_source,right_source,
            left_category,right_category,cosine_similarity,rapidfuzz_similarity,combined_score,classification,
            review_status,created_at""" + extra + " FROM match_candidates WHERE " + where + " ORDER BY " + order + " LIMIT ? OFFSET ?", [*args, limit, offset]).fetchall()
        items = [dict(row) for row in rows]
        if include_materials:
            for item in items:
                for field in ("left_material", "right_material", "conflicting_attributes"):
                    item[field] = json.loads(item[field])
        project_reviews(connection,items)
        return {"items": items, "total": total, "limit": limit, "offset": offset,
                "run": describe_run(run, fingerprint)}


def match_details(db_path, match_id):
    fingerprint = current_fingerprint(db_path)
    with connect(db_path) as connection:
        row = connection.execute("""SELECT c.* FROM match_candidates c JOIN matching_runs r ON r.id=c.run_id
            WHERE c.id=? AND r.status='completed'""", (match_id,)).fetchone()
        if row is None:
            raise LookupError("Match candidate not found.")
        result = dict(row)
        for field in JSON_FIELDS:
            result[field] = json.loads(result[field])
        result["run"] = describe_run(get_run(connection, result["run_id"]), fingerprint)
        project_reviews(connection,[result])
        return result
