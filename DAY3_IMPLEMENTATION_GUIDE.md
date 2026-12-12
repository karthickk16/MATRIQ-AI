# MATRIQ AI Day 3 implementation guide

Latest repeat verification: **303 tests passed in 52.08 seconds**, with 38 browser
workflow checks and 40 passing authored attribute cases. Matching inputs/code,
group split and metrics match the earlier audit. No additional implementation
change was necessary. See [the current audit notes](DAY3_AUDIT_REPORT.md) for the
rerun artifacts and limitations; this remains synthetic regression evaluation.

Audited 27 November 2026, Asia/Calcutta. This is a local prototype evaluated on
synthetic authored data. It does not establish real-world industrial accuracy.

## Architecture in simple English

FastAPI serves the HTML/CSS/vanilla-JavaScript website and the APIs. Day 1 checks
and imports CSV/XLSX into SQLite, preserving original codes, descriptions and
provenance. Day 2 adds canonical text and source-backed technical attributes in
separate columns. Day 3 reads those normalized records, finds candidate pairs,
compares their specifications and saves explanations in independent matching
tables. It never changes the source or normalization fields, merges duplicates,
approves suggestions or generates unified codes.

The browser asks for stored run statistics and paginated candidate snapshots.
Full explanations/evidence load only when a user opens the comparison drawer.
Dashboard counts belong to a specific completed run; historical/stale results
are labelled rather than presented as current registry facts.

| Module | Responsibility |
| --- | --- |
| `matching_config.py` | Validated weights, thresholds, retrieval limits and classification names. |
| `matching_engine.py` | Industrial tokens, sparse TF-IDF/fuzzy top-k candidate retrieval and similarity scores. |
| `specification_validation.py` | Category requirements, compatible units/meanings, source evidence, conflicts and unknowns. |
| `matching_service.py` | Bounded snapshots, source fingerprints, original preservation, atomic publication, actual queries and stale-run checks. |
| `matching_lock.py` | Cross-process OS lock; exclusive runs and safe crash recovery. |
| `migrations.py` | Additive/idempotent matching tables and supporting indexes. |
| `matching_api.py` | Run/stats/list/detail/conflict HTTP routes and validation. |
| `frontend/matching.js`, `frontend/matching.css` | Real run controls, metrics, filtering, comparisons, responsive layouts and safe text rendering. |
| `matching_evaluation.py` | Pure label-conditional metric calculations and group-disjoint partitioning. |
| `scripts/evaluate_matching.py` | Reproducible actual API/SQLite evaluation, provenance/configuration hashes, timings and measured reports. |

See [the full API/rule reference](DAY3_MATCHING.md) and
[frontend guide](DAY3_FRONTEND.md) for individual functions, fields and routes.

## Mathematical methods

For token `t` in description `d`, term frequency is its count `tf(t,d)`.
The installed vectorizer uses smoothed inverse document frequency:

```text
idf(t) = log((1 + number_of_descriptions) / (1 + descriptions_containing_t)) + 1
raw_weight(t,d) = tf(t,d) * idf(t)
vector(d) = raw_weights(d) / L2_norm(raw_weights(d))
cosine_similarity = 100 * dot(vector(left), vector(right))
```

The corpus is fitted separately per matching run. Tokenization retains single
digits, grades, decimals, fractions and model separators. No stop-word filter
removes engineering terms. The sparse vocabulary has a 100,000-feature cap.

RapidFuzz token-sort similarity sorts whitespace-delimited tokens and compares
the joined strings using its normalized Indel similarity, on a 0–100 scale.
Descriptions are already normalized by Day 2; no additional default processor
strips technical punctuation. Reordering can therefore score highly, but text
similarity alone cannot establish technical equivalence.

Both component scores are rounded to six decimals before the persisted formula:

```text
combined = round(cosine_weight * cosine_similarity
               + rapidfuzz_weight * rapidfuzz_similarity, 6)
```

Defaults are 0.50/0.50, high threshold 85 and general threshold 65. These are
configurable starting heuristics, not calibrated probabilities/confidence.

## Retrieval and technical safeguards

Only successful, current, consistent normalized records are eligible. Pending,
failed, outdated, malformed, empty or oversized rows are explicitly counted as
excluded. Different CPSEs are compared by default. Reliable categories block
candidates; unknown categories use a controlled fallback and require review.
Per-record sparse cosine top-k and fuzzy top-k lists are unioned. There are no
self matches or repeated unordered pairs within a run. Retrieval is bounded,
not exhaustive, and fuzzy/common-token work can still take quadratic CPU time.

The technical validator compares source-evidenced attributes in the supported
fastener, pipe, valve, bearing, motor, pump and electrical families. Physical
quantities can convert only within compatible dimensions. Nominal pipe sizes
retain NPS/DN meanings and are not actual diameters. Pressure classes retain
designation systems and are not pressure measurements. Grades, schedules,
models/suffixes, dimensions and fully qualified standards remain distinct.
No verified equivalence is invented for an unspecified standard or generic model.

Classification order is important: a known comparable critical conflict always
wins, then low text similarity, then a potential duplicate only when every
required supported specification is known/equal and warnings/unknowns are absent.
Other relevant pairs require manual review. Unknown does not mean equal.

SQLite enforces left ID < right ID and unique unordered pairs per run. Results
publish in one transaction. OS locks prevent overlap; failed/interrupted runs
remain explicit. Stored snapshots protect historical evidence. Changes to source
data **or runtime algorithm/normalization versions** mark results stale without
rewriting them. All recommendations remain pending human review.

## Evaluation protocol and actual interpretation

Run the actual engine on disposable databases:

```powershell
.\.venv\Scripts\python.exe scripts/evaluate_matching.py
.\.venv\Scripts\python.exe scripts/evaluate_attributes.py
.\.venv\Scripts\python.exe -m pytest -v
```

The evaluator reads the 100-record matching CSV/XLSX catalogue and 32 independently
authored synthetic pair labels (16 equivalent, 16 conflicting). It validates
label identities/provenance/contradictions, never generates ground truth from the
engine, and leaves every unlabelled pair unknown. Forty separate attribute
fixtures are regression checks, not duplicate-pair attribute labels.

Full-catalogue labelled retrieval coverage and equivalent-pair retrieval recall
were 32/32 and 16/16. Final duplicate recommendation results were **TP=3, FP=0,
FN=13, TN=16**, precision 1.0 from just three labelled recommendations, recall
0.1875 and F1 0.315789. Twelve authored equivalents required manual review; one
was below the text threshold. All 16 authored conflicts were detected with no
equivalent labelled pair marked conflicting. Three additional potential-duplicate
recommendations have no authored label, so overall recommendation precision is
unknown; the apparent labelled precision must not be generalized.

Metric formulas are precision `TP/(TP+FP)`, recall `TP/(TP+FN)` and F1
`2TP/(2TP+FP+FN)`. Positive equivalents routed to review, low similarity or
not-retrieved count as missed **duplicate recommendations**; the separate review
breakdown makes those conservative abstentions visible. Undefined denominators
are null. Retrieval coverage is not the same metric as final duplicate recall.

Eight connected labelled groups are split deterministically (seed 26099) into
four development and four retrospective evaluation groups. All equivalent items
and conflict variants stay in their group; each side has 20 distinct records and
16 pair labels. TF-IDF is fitted separately on each corpus. Thresholds were not
tuned. Because these labels were previously inspected during implementation,
this is not a blind held-out set. The small groups also have different category
coverage; their results are neither a robust cross-validation estimate nor an
industrial benchmark. The 60 unlabelled records outside those groups appear in
the full-catalogue run, not the split corpora.

See [the generated measured evaluation](DAY3_EVALUATION_REPORT.md) for each
partition's exact counts, configuration, actual processing times and provenance.
See [the audit report](DAY3_AUDIT_REPORT.md) for tests, fixes, Git hygiene and
query-plan findings. Repeated measurements preserve source hashes/splits/metrics;
operational timestamps, fingerprints and timings naturally vary.

## Limits and next validation needs

These labels are deliberately authored examples, not a random industrial sample.
Negative labels cover specification conflicts rather than all kinds of unrelated
materials. Records are shared among pairs, groups are few and prior exposure
limits independence. Unlabelled recommendations need external review before
overall precision can be estimated. Low measured recommendation recall is
visible; thresholds were not lowered just to improve this fixture's scores.

Dictionary/regex coverage, conservative required fields and exact model/standard
comparisons remain limited. Broader manufacturer/engineering applicability,
tolerances and standard mappings require independently verified rules/data.
Full-catalogue freshness hashing and JSON filtering remain scan costs despite
indexes removing avoidable list sorts. Local timing samples are not performance
guarantees. Authentication, production job/indexing infrastructure and external
industrial validation remain future work. No Day 4 actions were introduced.
