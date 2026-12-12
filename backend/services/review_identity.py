"""Revision-scoped review status without rewriting Day 3's pending-only column."""

import hashlib
import json


def pair_revision(left_snapshot, right_snapshot, algorithm_version, normalization_version):
    payload = json.dumps([left_snapshot, right_snapshot, algorithm_version, normalization_version], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def register_revision(connection):
    connection.create_function("pair_revision", 4, pair_revision, deterministic=True)


def project_reviews(connection, items):
    """Apply durable decisions to matching API responses, retaining raw rows."""
    if not items:
        return items
    register_revision(connection)
    marks = ','.join('?' for _ in items)
    reviews = {row['candidate_id']: dict(row) for row in connection.execute(
        f"SELECT * FROM candidate_reviews WHERE candidate_id IN ({marks})", [item['id'] for item in items])}
    for item in items:
        review = reviews[item['id']]
        item['review_status'] = review['decision_status']
        if review['decision_id'] is not None:
            item['review_decision'] = {key: review[key] for key in ('decision_id','reviewer','reason','decision_at','unified_material_id')}
    return items
