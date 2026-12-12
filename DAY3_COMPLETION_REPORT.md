# MATRIQ AI Day 3 completion report

Completed 26 November 2026, Asia/Calcutta. Algorithm version: **3.0.0**.

This is the backend implementation checkpoint. The matching/conflict frontend
was subsequently implemented; see [its current guide and verification](DAY3_FRONTEND.md).
Historical results below describe this checkpoint.

## Delivered behavior

The backend retrieves cross-CPSE material candidates using a union of bounded
sparse TF-IDF cosine and RapidFuzz token-sort neighbours. It computes real
0–100 component scores and a configurable weighted similarity, then validates
category-specific Day 2 attributes and original source evidence. Known technical
conflicts override text scores; unknown or ambiguous critical specifications
prevent duplicate recommendations. No score is presented as confidence.

Each completed run persists canonical unordered pairs, scores, classifications,
matching/conflicting/unknown attributes, explanations, immutable source snapshots,
pending review status, algorithm/configuration metadata and UTC timestamps.
Additive tables leave original and normalized material rows intact. OS locking,
atomic publication, durable failed/interrupted states and input fingerprints
handle overlap, crashes and stale results.

All five requested APIs are available: `POST /api/matching/run`,
`GET /api/matching/stats`, `GET /api/matches`, `GET /api/matches/{id}` and
`GET /api/conflicts`. Lists support pagination and applicable run, classification,
category and source filters. Detail provides the score breakdown and evidence.

The existing frontend was preserved. Its Day 3 screens remain planned UI pages;
the new backend can be exercised through Swagger. There are no approval actions,
automatic merges, material deletions or unified code generation.

## Actual executed checks

| Command/check | Actual result |
| --- | --- |
| Initial existing normalization API regression run | 24 passed in 3.96 s |
| First new matching unit/API suite | 69 passed in 6.24 s |
| Expanded matching suite after source-freshness and limit tests | 76 passed in 6.96 s |
| Matching suite after standard-qualification fix and authored-pair regression | 80 passed in 7.69 s |
| Intermediate complete suites | 277 passed in 32.74 s; then 281 passed in 44.49 s |
| Final `.venv/Scripts/python.exe -m pytest -v` | **283 passed in 44.54 s; 0 failed, 0 skipped; no warnings reported** |
| `python scripts/evaluate_matching.py` | Actual 100-record / 32-labelled-pair results below |
| `python scripts/evaluate_attributes.py --output test-results/day3/attribute-evaluation.json` | All 40 Day 2 fixtures passed, 112 expected attributes, 64 forbidden-guess checks, 170 evidence checks, 5 required warnings, 40 deterministic/idempotent outputs |
| `python -m pip check` | No broken requirements found |
| `python -m compileall -q backend tests scripts/evaluate_matching.py` | Passed |
| `git diff --check` | Passed; only Git LF/CRLF notices |

The final suite includes all **201 existing tests** with unchanged assertions
and **82 new matching tests**, including two real separate-process lock/exit
tests. Existing browser tests still cover the 13 Day 1 and 12 Day 2 checks.
All automated material/run/candidate writes use isolated temporary databases.
No new Day 3 browser workflow was claimed or added.

Full final pytest output is in ignored `test-results/day3/pytest-final.txt`.
The evaluator's actual JSON, including per-labelled-pair attribute evidence,
is in `test-results/day3/matching-evaluation.json`. These files are generated
verification artifacts and are intentionally not source-controlled.

## Measured synthetic evaluation

Input: the existing **100 synthetic records**, five fictional sources, all
successfully normalized with version 2.0.1 (7 records with 7 warnings). Matching
used the requested default weights 0.50/0.50, thresholds 85/65 and top-k 10.
All 100 were eligible; none was excluded. No attribute labels were inferred
from pair labels or supplied to the engine.

Actual stored result counts:

| Classification | Candidates |
| --- | ---: |
| POTENTIAL_DUPLICATE | 6 |
| REVIEW_REQUIRED | 56 |
| SPECIFICATION_CONFLICT | 438 |
| LOW_SIMILARITY | 5 |
| Total unique unordered pairs | **505** |

All **32 authored labelled pairs** were retrieved. Their measured breakdown:

| Authored label | Potential duplicate | Review required | Specification conflict | Low similarity | Not retrieved |
| --- | ---: | ---: | ---: | ---: | ---: |
| equivalent (16 pairs) | 3 | 12 | 0 | 1 | 0 |
| conflicting (16 pairs) | 0 | 0 | 16 | 0 | 0 |

The remaining 473 retrieved pairs have no authored pair labels and are not
counted as correct classifications. A known specification difference among
retrieved records does not establish that the two records were intended to
represent the same item. This is an authored synthetic regression measurement,
not a calibrated accuracy, confidence or industrial-validation result.

The first evaluation exposed one false conflict on authored equivalent
PAIR-013: `ASTM A106` versus unqualified `A106`. The comparison now records
unknown standard qualification and requires review, without asserting a verified
equivalence or different standard. Its current score is 89.203705 and status
REVIEW_REQUIRED. Tests cover that case and generic/subtype uncertainty.

PAIR-005 remains LOW_SIMILARITY at **61.812658**, below the default 65 threshold,
despite authored equivalence and matching available specifications. Written
`PITCH 1.75 MM` versus `P1.75` reduces token overlap. Thresholds were not silently
tuned to force a duplicate result, and the existing normalization was not changed
to make this benchmark appear better. The pair remains visible in candidate
history and its technical evidence can be inspected. Twelve equivalent pairs
also appropriately require review under the strict available-attribute rules.

## Verified safety and compatibility

- Source/normalized rows, leading-zero codes, descriptions, IDs, timestamps and
  provenance remain unchanged by matching; tests compare complete SQLite rows.
- A populated Day 2 temporary database with no matching tables receives the
  additive migration twice, preserving records and a custom index. Constraints
  reject duplicate unordered pairs within a run. Repeat runs retain history and
  stable score/classification results with distinct run IDs.
- Source/category blocking happens before top-k retrieval. Unknown categories
  have a fallback rather than losing every neighbour. There are no self pairs;
  same-source pairs require the explicit option.
- SS304/SS316, SCH40/SCH80, Class 150/300, dimensional/pitch differences, bearing
  models/suffixes, motor ratings, pump type/flow/head/power and electrical
  ratings/models produce source-backed technical conflicts in tests.
- Nominal NPS/DN are never converted to physical OD. Incompatible systems/units,
  unknown evidence and incomplete specifications require review. Explicit
  compatible physical unit conversion is tested without tolerance or invented
  standard mappings.
- Empty/single-record datasets and empty vocabulary are safe. A dense-matrix
  prohibition test passes. Top-k, pair, snapshot, eligible-record, output and
  request-body limits are explicit rather than partial silent success.
- Mid-publication fault injection rolls back all candidates and persists a safe
  failed run without exposing internal exception text. Previous completed runs
  remain queryable.
- A real second Python process cannot acquire an owned matching lock. A real
  process exits without releasing its Python context; the OS releases the lock
  and the orphaned running row is correctly marked interrupted. A live locked
  run is never falsely recovered by statistics reads.
- Import, normalization, source edits and changes during computation make
  historical results stale. Explanations preserve the old snapshots. New runs
  exclude source/derived inconsistencies until explicit normalization.
- Existing frontend, dependency requirements, datasets and all pre-existing
  tests have no source changes. Day 1 `/api/stats` retains its legacy null AI
  fields; actual Day 3 counts are available from `/api/matching/stats`.

Read-only inspection found the application database had zero material records,
the materials and new matching tables, and `PRAGMA quick_check` returned `ok`.
Populated-preservation claims therefore come from the isolated migration/API
tests, not invented live records. Sixteen existing data files captured after
implementation remained byte-identical through verification. Schema creation is
an intended additive change on application startup; no sample rows or evaluation
matches were seeded into the application database.

## Files

Created:

- `backend/services/matching_config.py`
- `backend/services/matching_engine.py`
- `backend/services/specification_validation.py`
- `backend/services/matching_service.py`
- `backend/matching_lock.py`
- `backend/matching_api.py`
- `tests/test_matching.py`
- `tests/test_matching_api.py`
- `scripts/evaluate_matching.py`
- `DAY3_MATCHING.md`
- `DAY3_COMPLETION_REPORT.md`

Modified: `backend/migrations.py`, `backend/database.py`, `backend/main.py`,
`.gitignore` and `README.md`. No packages were added. Lock files, databases,
caches and generated verification artifacts remain ignored. Nothing was staged,
committed or published by this work.

## Remaining limitations

No failing tests remain in the executed suite. One authored equivalent pair is
below the default text threshold, and twelve remain manual-review candidates.
The fixtures are authored demonstration data, not a blind external benchmark.

Retrieval is bounded and not exhaustive. Fuzzy scanning and common-token sparse
similarity can still take quadratic CPU time. Hard row/text/vocabulary/memory
bounds and synchronous processing suit a local prototype, not large industrial
catalogues. Supporting larger corpora requires indexing/background jobs and
performance measurements.

Required attributes are conservative and not a complete manufacturer-specific
ontology. Exact model/standard comparisons can require additional verified
qualification; generic unit conversions cannot replace engineering review.
There is no calibrated confidence, verified standard equivalence, inferred
missing rating or external procurement validation.

The existing local application has no authentication or production job/retention
system. The frontend still needs a separately scoped Day 3 interface; none of
its planned screens pretends to show these new results. No Day 4 approval or
unified-code functionality was implemented.
