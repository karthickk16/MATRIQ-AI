# Day 3: explainable hybrid matching

MATRIQ AI now has a working backend for duplicate candidates and specification
conflicts. It never merges records, approves recommendations or generates unified
codes. Day 1 imports and Day 2 normalization remain unchanged. The matching and
conflict pages are now functional; see [the frontend guide](DAY3_FRONTEND.md).
The Day 3 APIs also remain available through Swagger at <http://127.0.0.1:8000/docs>.

## Run and try it

No new dependency is needed: the existing requirements already include
scikit-learn, RapidFuzz, SciPy and the FastAPI/SQLite stack.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

In another PowerShell terminal, import synthetic records if needed, normalize
them, then run matching. These actions append/persist real data in the configured
application database; they are not read-only examples.

```powershell
curl.exe -F "file=@data/sample_materials.csv" http://127.0.0.1:8000/api/import
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/normalize
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/matching/run
Invoke-RestMethod http://127.0.0.1:8000/api/matching/stats
Invoke-RestMethod 'http://127.0.0.1:8000/api/matches?classification=POTENTIAL_DUPLICATE&limit=20'
Invoke-RestMethod 'http://127.0.0.1:8000/api/conflicts?category=Pipes&limit=20'
```

The default normalization call processes at most 1,000 pending rows. Repeat as
needed before matching larger catalogues. Matching reports remaining pending,
failed and otherwise excluded records; it never silently normalizes them.

## How text similarity works

TF-IDF turns descriptions into sparse lists of weighted tokens. A token appearing
in fewer catalogue records gets more influence than a common word. Cosine
similarity measures overlap between these weighted lists. The lists have unit
length, so their sparse dot product is their cosine similarity. Multiply by 100
to put it on the same scale as RapidFuzz.

RapidFuzz `token_sort_ratio` sorts the written tokens before comparing them, so
reordered descriptions can score the same. It helps retrieve variations that have
few exact TF-IDF tokens in common. No default text-cleaning processor removes
technical punctuation. TF-IDF uses a custom tokenizer retaining single digits,
decimal points, fractions, grades and model separators, for example
`3`, `1.75`, `1/2`, `SS304` and `AX-12.5/4`.

For each pair, component scores are clamped to 0–100 where necessary and rounded
to six decimal places. The exact persisted formula is:

```text
combined_score = round(cosine_weight * cosine_similarity
                     + rapidfuzz_weight * rapidfuzz_similarity, 6)
```

Defaults are 0.50 cosine + 0.50 RapidFuzz. This is **similarity**, not a probability,
AI confidence or engineering approval. Empty/tokenless descriptions receive zero
text similarity and are excluded from persisted runs. The pure engine also handles
empty vocabularies, no records and single-record input without crashing.

TF-IDF fits the eligible corpus for each run, so adding records can change IDF
weights and scores. Identical snapshots/configurations produce the same candidate
scores and classifications; IDs and operational timestamps differ between runs.

Reference behavior: [scikit-learn TF-IDF documentation](https://scikit-learn.org/stable/modules/generated/sklearn.feature_extraction.text.TfidfVectorizer.html)
and [RapidFuzz token-sort documentation](https://rapidfuzz.github.io/RapidFuzz/Usage/fuzz.html#token-sort-ratio).

## Candidate retrieval and limits

By default, compare different CPSE sources. Source equality ignores surrounding
whitespace and case. `include_within_source=true` additionally permits same-source
pairs. No record is compared with itself, and unordered pairs are stored once per
run with the smaller material ID on the left.

Reliable normalized categories block candidates. Bolts and Nuts stay separate;
generic Fasteners may meet either but require review. A missing, unsupported or
contradictory category has a controlled fallback into other blocks, so unknown
category does not exclude every candidate. Such pairs cannot become duplicate
recommendations without reliable categories.

For every eligible record, retrieval takes up to `top_k` cosine neighbours and
`top_k` fuzzy neighbours after source/category restrictions, then unions the two
lists. Positive cosine neighbours use a single sparse row/corpus product. Fuzzy
retrieval also finds candidates with zero cosine overlap. Ties follow material-ID
order. Lists are combined across both directions, so a record can receive more
than `2 * top_k` incoming neighbours. This is a candidate search, not an exhaustive
all-pairs conflict audit.

There is no dense n-by-n similarity matrix. Sparse row storage is O(n), and
retrieved pair storage is bounded by approximately `2 * n * top_k` plus the hard
pair limit. Nevertheless, fuzzy scanning and common-token sparse products can
still take quadratic CPU time. No production-scale performance claim is made.

Hard bounds: 10,000 total catalogue rows, 64 MiB of material field bytes per
snapshot, 10,000 characters per matching description, 100,000 TF-IDF features,
64 MiB of serialized candidate publication data. The vocabulary cap can omit rare
TF-IDF features, while full text and extracted attributes remain available to
fuzzy/specification comparison. Each request also has configurable eligible-row
and pair caps below. Limits fail the run explicitly rather than silently truncate
eligible records or publish partial results. HTTP request bodies are capped at
64 KiB. Growing beyond these bounds needs a different indexing/job design.

## Technical validation and classifications

Only selected Day 2 attribute values with nonempty, exact original description
evidence are comparable. Missing values, ambiguous candidates, missing evidence,
unsupported units and different attribute meanings go into
`missing_or_ambiguous_attributes`. They are not treated as matches.

| Family | Required supported fields for a duplicate recommendation |
| --- | --- |
| Fasteners | product type, material grade, metric thread diameter, length, pitch; length is not required when both categories are Nuts |
| Pipes | material type, nominal size, material grade, schedule |
| Valves | valve type, nominal size, pressure class, material grade |
| Bearings | bearing type, model number, seal suffix, clearance suffix |
| Motors | power, voltage, frequency, RPM, phase |
| Pumps | pump type, flow, head, power |
| Electrical components | component type, voltage, current, power, model number |

These requirements are deliberately conservative. Not all critical fields apply
to every possible electrical subtype or manufacturer; incomplete dataset entries
therefore remain review cases. The rules do not guess applicability from a model.

Recognized additional fields are compared whenever either source has them:
fastener strength/material type; pipe product/standard/standard grade/physical OD;
valve material type/standards; explicit bearing dimension chains; motor poles,
efficiency, mounting, ingress protection and supply type; pump material and
differential pressure; electrical frequency, supply type, breaking capacity,
conductor area, core/pole counts, trip curve and utilization category. A value
present on one side and missing on the other requires review.

Physical quantities compare after explicit compatible conversion using Decimal
rules. There is no engineering tolerance: different explicit values conflict.
Nominal NPS/DN values only compare within the same designation system, never to
actual OD. Pressure classes are designations with null physical units, never bar
or psi. PN, ASME class and unqualified class are not automatically equated.
SS304/SS316, SCH40/SCH80, ASME Class 150/300 and distinct fully qualified standards
remain different. Unqualified `A106` versus `ASTM A106` is unknown qualification,
not established equivalence and not a proven different standard. Generic BOLT
versus HEX BOLT and CHECK VALVE versus SWING CHECK VALVE similarly require review
rather than asserting incompatible subtypes.

Model numbers use exact written canonical strings, including leading zeros and
suffixes; no manufacturer mapping is assumed. Bearing dimension lists retain
source order. Incompatible UOMs and all Day 2 warnings block duplicate suggestions.
Different categories or unknown categories also require review.

Classification order:

1. Any known comparable technical conflict → `SPECIFICATION_CONFLICT`, regardless
   of text similarity. This includes low-scoring retrieved pairs.
2. Otherwise, score below 65 → `LOW_SIMILARITY`.
3. Otherwise, score at least 85 with all required attributes known and matching,
   recognized equal categories/UOM and no warnings → `POTENTIAL_DUPLICATE`.
4. Other relevant candidates → `REVIEW_REQUIRED`.

Thresholds are configurable. Even potential duplicates have `review_status=pending`.
No approval action or automatic merge is provided. Conflict explanations retain
both actual attribute objects, values, units, source snippets/ranges and the
comparison values/unit. Missing data is still disclosed on low-similarity and
conflicting candidates.

## Persistence, concurrency and stale results

Startup creates `matching_runs` and `match_candidates` additively in the existing
schema transaction. Original and normalized material rows are never rewritten by
matching. SQLite foreign keys are enabled per connection. Candidate constraints
enforce left ID < right ID and uniqueness of `(run_id, left_id, right_id)`.

`matching_runs` stores ID, running/completed/failed/interrupted status, source
fingerprint, algorithm version `3.0.0`, complete request configuration, summary,
safe error text and UTC timestamps. Summaries include total/eligible/excluded
records and exclusion reasons, candidate and classification counts, normalization
version and whether the snapshot was already stale at completion.

`match_candidates` stores the run/material IDs; snapshot source/category filters;
immutable original/normalized snapshots; cosine, fuzzy and combined scores;
classification; JSON matching/conflicting/unknown attributes; JSON explanation;
creation timestamp and pending review status. Algorithm/configuration metadata is
joined from its parent run, rather than repeated for every pair.

A stable adjacent `.matching.lock` file uses the OS advisory lock (Windows
`msvcrt`, Unix `flock`). Only one matching worker for a database can own it;
overlap returns 409. OS process termination releases the lock automatically. A
free lock plus a persisted running row means that run was interrupted; startup,
statistics reads or the next run mark it interrupted. Active locked runs are not
incorrectly recovered. The lock file is intentionally retained and ignored by
Git. Use a local filesystem with reliable advisory locking.

The run row is committed before computation. Candidates and completed status
publish in one transaction, so a crash/error cannot expose half a completed run.
A failure records a safe message and publishes no new candidates; previous
completed runs remain available. Snapshot computation does not hold the SQLite
write lock, so imports/normalization can proceed and make that result stale.

A SHA-256 fingerprint covers all original and derived material fields. Results
retain their old snapshots and become `stale=true` if imports, source edits or
reprocessing change the corpus. The new run never overwrites an old run. Read
freshness is a point-in-time check; a later concurrent edit can naturally change
it again. The Day 2 schema has no source revision hash, so eligibility validates
stored derived fields against its current pure normalization function without
persisting changes. Externally edited or inconsistent normalized rows are excluded
until explicit Day 2 reprocessing. Outdated normalization versions are excluded.

The final audit also checks the runtime algorithm and normalization versions.
A completed run is stale when its material fingerprint differs **or** its stored
rule versions differ from current versions. `stale_reasons` identifies
`material_snapshot_changed`, `matching_algorithm_version_changed` and/or
`normalization_version_changed`. The UI warns about data or processing-rule
changes, and historical scores/evidence remain intact. Additive indexes
`matching_run_score` and `matching_run_class_score` support the default and
classification-filtered score-descending/ID-ascending list order without a
temporary sort in the audited SQLite query plans. This is not a production
performance guarantee; JSON search, facet extraction, corpus freshness hashing
and fuzzy candidate scans retain their documented costs.

## API contracts

### POST /api/matching/run

No body means defaults. Optional JSON fields:

| Field | Default | Validation |
| --- | --- | --- |
| `cosine_weight` | 0.50 | finite number 0–1 |
| `rapidfuzz_weight` | 0.50 | finite number 0–1; weights sum to 1 |
| `high_threshold` | 85 | 0–100, at least candidate threshold |
| `candidate_threshold` | 65 | 0–100 |
| `top_k` | 10 | strict integer 1–50 per retrieval method per query |
| `include_within_source` | false | strict boolean; adds same-source analysis |
| `max_records` | 2000 | strict integer 1–5000 eligible normalized rows |
| `max_pairs` | 20000 | strict integer 1–50000 unique retrieved pairs |

Unknown fields are rejected. The endpoint is synchronous and returns HTTP 200
with `{run, latest_run, candidate_count, classification_counts}` after committing
an actual completed run. The `run.summary` contains eligible/excluded counts,
including pending/failed records. Empty or single eligible record runs complete
with zero candidates. This is not a background job; a disconnected client does
not imply that processing was cancelled. Check statistics before retrying.

Errors: 409 active run; 413 request/resource limit; 422 invalid configuration;
500 safe processing/database error. A persisted processing failure's `detail`
contains `{message, run_id}`. Request-body limit errors use a string detail and
have no run ID because processing never started. A failed computation does not
replace the latest completed run.

### GET /api/matching/stats

Optional `run_id` selects a historical run. Returns actual SQLite grouped
classification counts and candidate total. `run` defaults to the latest completed
run; `latest_run` may instead be running, failed or interrupted. No completed run
means `run=null` and zero counts, not invented predictions. Each run exposes its
configuration, status, source fingerprint, stale flag, summary and timestamps.

### GET /api/matches and GET /api/conflicts

Both accept `run_id`, `category`, `source`, `limit` (1–1000, default 100) and
`offset` (default 0). Source matches either snapshot source, case-insensitively;
category matches either exact normalized snapshot category. `/api/matches` also
accepts one of the four `classification` values. `/api/conflicts` always restricts
to specification conflicts. Queries use SQL parameters and return
`{items,total,limit,offset,run}` ordered by score descending, then candidate ID.

Items contain pair/run IDs, snapshot source/category names, score breakdown,
classification, pending review status and creation time. Detail is loaded on
demand. No completed run means an empty list. An explicitly selected failed or
interrupted run also returns no published candidates with its actual status.
Unknown run IDs return 404, invalid query values 422.

The frontend adds backward-compatible list options: `include_materials=true`
includes lightweight `left_material`/`right_material` snapshot identity and
original/normalized descriptions, plus `conflicting_attributes`. It never joins
current material values into historical pairs. `search` (maximum 200 characters)
searches both snapshot codes, sources and original/normalized descriptions using
literal SQLite LIKE substring matching (ASCII case-insensitive; `%`, `_` and
backslash are escaped). `conflict_type` matches an extracted attribute key exactly.
`sort` is restricted to `score_desc` (default), `score_asc`, `newest`, `oldest`
or `classification`; invalid values return 422. Pagination/filtering/sorting
execute in SQLite. Statistics also return run-specific `facets` containing actual
source/category/technical-conflict keys for the filter menus. Existing default
list projections remain unchanged. SQLite JSON functions read persisted snapshot
fields; no new dependency is required.

### GET /api/matches/{id}

Returns a completed candidate, decoded original/normalized snapshots, matching,
conflicting and missing/ambiguous attributes, explanations and parent run metadata
including current staleness. Missing IDs return 404; invalid IDs return 422.

Day 1 `GET /api/stats` retains its existing contract, including legacy null AI
matching/conflict metrics. Actual Day 3 results are in `/api/matching/stats`.
The normalization and default material registry contracts are preserved.

## Files and beginner-friendly function guide

| File / function | Purpose |
| --- | --- |
| `matching_config.py`: `MatchingConfig`, `validate_scoring` | Validate and save weights, thresholds and safe processing bounds. `Classification` enumerates real result states. `MatchingLimitError` distinguishes safe explicit limits from internal exceptions. |
| `matching_engine.py`: `industrial_tokens` | Keep industrial punctuation and numbers when making TF-IDF tokens. |
| `allowed_pair` | Apply self/source/category restrictions before retrieval. |
| `retrieve_candidates` | Fit sparse TF-IDF, union bounded cosine/fuzzy neighbours, canonicalize unordered pairs and score each once. |
| `score_pair` | Compute the actual hybrid score, validate specifications, then classify with explanations. |
| `specification_validation.py`: `reliable_category` | Withhold category claims when Day 2 recorded contradictory source evidence. |
| `valid_evidence` | Check that selected attribute evidence points exactly into the original description. |
| `canonical_value` | Convert explicit compatible physical quantities; preserve nominal/designation/model meanings. |
| `validate_specifications` | Produce matching, conflicting and unknown attribute objects; require conservative human review. |
| `matching_lock.py`: `matching_lock`, `MatchingBusy` | Own/release the OS lock and signal an overlapping run. |
| `matching_service.py`: `read_snapshot`, `current_fingerprint` | Bound and load a coherent material snapshot and detect changed inputs. |
| `eligible_records` | Select successful current normalized rows; report exclusion reasons without modifying them. |
| `run_matching`, `insert_candidates` | Record a run, compute candidates, publish atomically and persist failures safely. |
| `recover_matching_runs` | Mark abandoned running rows interrupted only when no worker owns the lock. |
| `describe_run`, `get_run` | Decode metadata and select actual or historical runs. |
| `matching_stats`, `list_matches`, `match_details` | Read actual stored counts, filtered summaries and complete evidence. `encode` and `utc_now` standardize JSON/timestamps. |
| `matching_api.py` | Define the five HTTP endpoints and safe 404/409/413/422/500 responses; `lookup` translates missing rows into 404. |
| `migrations.py`: `migrate_matching` | Add the two new tables and indexes without altering material records. |
| `tests/test_matching.py`, `tests/test_matching_api.py` | Isolated engine/API tests, real fixtures, migration, concurrency, persistence, stale snapshots and failures. |
| `scripts/evaluate_matching.py` | Run a synthetic 100-record/32-pair evaluation against a temporary server/database and write actual measurements. |

## Tests, evaluation and limitations

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe scripts/evaluate_matching.py
.\.venv\Scripts\python.exe scripts/evaluate_attributes.py
.\.venv\Scripts\python.exe -m compileall -q backend tests scripts/evaluate_matching.py
.\.venv\Scripts\python.exe -m pip check
```

The evaluator uses the existing synthetic pair labels only for pair-level
evaluation. It never supplies attributes to the engine. Forty separate authored
attribute fixtures remain Day 2 regression checks. All automated database writes
use isolated temporary files. See [the Day 3 completion report](DAY3_COMPLETION_REPORT.md)
for actual executed counts, findings and limitations.

The extended evaluator now saves `DAY3_EVALUATION_REPORT.md` plus detailed JSON
under `test-results/day3-audit/`. It validates label integrity, preserves
unlabelled candidates as unknown, reports duplicate and conflict TP/FP/FN/TN,
precision/recall/F1, manual-review outcomes and measured wall times, and records
source/data hashes and runtime/configuration metadata. Equivalent positives
routed to review or not retrieved count as missed duplicate recommendations in
the explicitly defined end-to-end recall; review counts are also disclosed.

Eight connected labelled groups permit a deterministic 4-group/4-group split.
Each small split fits its own TF-IDF corpus, with no shared material identities.
These labels were already used during development, so the second partition is
**retrospective evaluation**, not a genuinely unseen holdout. Thresholds remain
85/65 with 0.50/0.50 weights; no threshold tuning was performed. The full
100-record regression uses all records, while the two 20-record split corpora
include only labelled-group members. No industrial accuracy is established.

These are controlled local rules, not a trained industrial model. Thresholds are
starting heuristics; scores are not calibrated. Candidate caps can miss pairs,
and unknown-category fallback can increase irrelevant candidates. Low-similarity
retrieved pairs can still expose explicit specification differences; a conflict
classification does not prove the pair was ever intended to describe one item.

The extraction vocabulary, required-attribute rules and exact standard/model
comparisons are limited. Missing specifications force review, and literal models
may need manufacturer-qualified mappings in future. No standard/grade equivalence,
nominal-diameter mapping, tolerances or RPM inference is invented. Author-labelled
equivalence can therefore result in review or low similarity. No accuracy or
industrial-validation claim is made. The app remains a local prototype without
authentication, job queues or retention controls. There are no
Day 4 approval actions or unified codes.
