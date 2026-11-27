"""Bounded sparse TF-IDF retrieval plus token-sort fuzzy retrieval and validation."""

import heapq
import re

from rapidfuzz import fuzz, process
from scipy.sparse import csr_matrix
from sklearn.feature_extraction.text import TfidfVectorizer

from backend.services.matching_config import Classification, MatchingLimitError
from backend.services.normalization import category_family
from backend.services.specification_validation import reliable_category, validate_specifications


def industrial_tokens(text):
    # Keep single digits, decimals, fractions, model hyphens and slash notation.
    return re.findall(r"[^\W_]+(?:[./-][^\W_]+)*", text, flags=re.UNICODE)


def allowed_pair(left, right, config):
    if left["id"] == right["id"]:
        return False
    if not config.include_within_source and left["source_cpse"].strip().casefold() == right["source_cpse"].strip().casefold():
        return False
    lc, rc = reliable_category(left), reliable_category(right)
    # Unknown categories have a controlled fallback into every block. Generic
    # Fasteners can meet Bolts/Nuts, but the validator then requires review.
    return lc is None or rc is None or lc == rc or (
        category_family(lc) == category_family(rc) == "Fasteners" and "Fasteners" in (lc, rc))


def score_pair(left, right, cosine, config):
    cosine = min(100.0, max(0.0, cosine))
    if industrial_tokens(left["normalized_description"]) and industrial_tokens(right["normalized_description"]):
        fuzzy = fuzz.token_sort_ratio(left["normalized_description"], right["normalized_description"], processor=None)
    else:
        cosine, fuzzy = 0.0, 0.0
    cosine, fuzzy = round(cosine, 6), round(fuzzy, 6)
    combined = round(config.cosine_weight * cosine + config.rapidfuzz_weight * fuzzy, 6)
    validation = validate_specifications(left, right)
    if validation["conflicting_attributes"]:
        classification = Classification.SPECIFICATION_CONFLICT.value
        reason = "Known conflicting technical specifications override text similarity."
    elif combined < config.candidate_threshold:
        classification = Classification.LOW_SIMILARITY.value
        reason = "Retrieved candidate is below the configured general text threshold."
    elif combined >= config.high_threshold and not validation["missing_or_ambiguous_attributes"]:
        classification = Classification.POTENTIAL_DUPLICATE.value
        reason = "High text similarity and all required supported specifications agree; manual review is still required."
    else:
        classification = Classification.REVIEW_REQUIRED.value
        reason = "Text is relevant, but similarity or incomplete/ambiguous specifications require manual review."
    return {"cosine_similarity": round(cosine, 6), "rapidfuzz_similarity": round(fuzzy, 6), "combined_score": combined,
            "classification": classification, **validation,
            "explanation": {"summary": reason, "score_meaning": "similarity_not_probability",
                            "formula": "cosine_weight * cosine_similarity + rapidfuzz_weight * rapidfuzz_similarity",
                            "conflict_count": len(validation["conflicting_attributes"]),
                            "unknown_count": len(validation["missing_or_ambiguous_attributes"])}}


def retrieve_candidates(records, config):
    """At most two top-k lists per row; never allocate a dense n-by-n matrix.

    Fuzzy scanning can still take quadratic CPU time. Hard catalogue/record/pair
    caps in the service make this deliberately a bounded local prototype.
    """
    if len(records) < 2:
        return
    texts = [r["normalized_description"] for r in records]
    if any(industrial_tokens(text) for text in texts):
        matrix = TfidfVectorizer(tokenizer=industrial_tokens, token_pattern=None, lowercase=False,
                                 norm="l2", max_features=100000).fit_transform(texts)
    else:
        matrix = csr_matrix((len(records), 0))
    seen = set()
    for i, left in enumerate(records):
        choices = {j: texts[j] for j, right in enumerate(records) if allowed_pair(left, right, config)}
        if not choices:
            continue
        # This product is only one sparse row against the corpus, O(n) storage.
        row = (matrix[i] @ matrix.T).tocsr()
        similarities = dict(zip(row.indices.tolist(), row.data.tolist()))
        best_cosine = heapq.nsmallest(config.top_k, (j for j in choices if similarities.get(j, 0) > 0),
                                     key=lambda j: (-similarities[j], records[j]["id"]))
        best_fuzzy = [j for _, _, j in process.extract(texts[i], choices, scorer=fuzz.token_sort_ratio,
                                                       processor=None, limit=config.top_k)]
        for j in sorted(set(best_cosine + best_fuzzy), key=lambda j: records[j]["id"]):
            pair = tuple(sorted((left["id"], records[j]["id"])))
            if pair in seen:
                continue
            seen.add(pair)
            if len(seen) > config.max_pairs:
                raise MatchingLimitError("Retrieved pair limit exceeded; narrow the catalogue or increase max_pairs within supported limits.")
            a, b = (left, records[j]) if left["id"] < records[j]["id"] else (records[j], left)
            yield a, b, score_pair(a, b, similarities.get(j, 0.0) * 100, config)
