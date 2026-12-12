# MATRIQ AI complete Day 3 audit

Completed 27 November 2026, Asia/Calcutta. Matching algorithm 3.0.0;
normalization rules 2.0.1. **All evaluation data is synthetic. These measurements
do not establish real-world industrial accuracy.** No Day 4 features were added.

## Outcome

Latest repeat verification (27 November 2026): **303 passed in 52.08 seconds**,
0 failed, 0 skipped, with no pytest warnings. All 38 browser workflow checks
passed without uncaught JavaScript errors, and all 40 authored attribute cases
passed. The evaluator reproduced the prior input/code hashes, grouped split and
all metric dictionaries. Sixteen existing data files, including the application
database, remained byte-identical during this rerun. Staging is empty. No new
implementation defect was found; only verification documentation was updated.

Latest full-catalogue matching endpoint wall time was **0.399853 seconds**
(100 records, 505 retrieved pairs). Configuration and classification results
are unchanged from the detailed audit below. Current outputs are saved in ignored
`test-results/day3-recheck/`: `pytest.txt`, `matching-evaluation.json`,
`evaluation-report.md`, `attributes.json`, `reproducibility-check.json`,
`data-preservation.json` and browser results/screenshots. The earlier canonical
evaluation report and original remediation/timing history below are retained as
the previous measured checkpoint; neither timing sample is a performance guarantee.

The actual matching engine, database migration, APIs, frontend and existing
datasets were inspected. The evaluator now distinguishes candidate retrieval
from final duplicate recommendations and specification-conflict classifications.
Unknown labels remain unknown; no ground truth was generated from predictions.

Two application issues were fixed: completed runs now become stale after
runtime matching/normalization rule-version changes, and additive ordered indexes
remove temporary sorts from the audited default/classified list query plans.
The scoring formula, thresholds, source records and authored labels were retained.

The [generated measured evaluation](DAY3_EVALUATION_REPORT.md) contains exact
per-pair outcomes, configuration, timings, split protocol and input hashes.
The [implementation guide](DAY3_IMPLEMENTATION_GUIDE.md) explains the architecture,
math, safety rules and limitations in plain English.

## Actual evaluation results

The CSV and XLSX contain the same **100** original records from **5** fictional
CPSEs. There are **32 independently authored pair labels**: 16 equivalent and
16 conflicting, across **8 connected material groups**. Forty separately authored
attribute cases provide 112 expected-attribute checks and 64 forbidden-guess
checks; pair labels are not reused as attribute ground truth.

The full catalogue run retrieved **505 unique pairs** out of **520** pairs allowed
by the actual source/category blocking rules. All 32 labelled pairs were
retrieved. The 473 unlabelled retrieved pairs are unknown, not assumed negatives.

| Full-catalogue labelled task | TP | FP | FN | TN | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Potential-duplicate recommendation | 3 | 0 | 13 | 16 | 1.0 | 0.1875 | 0.315789 |
| Specification conflict | 16 | 0 | 0 | 16 | 1.0 | 1.0 | 1.0 |

These are **label-conditional** results. Precision 1.0 for duplicates is based
on only three labelled positive recommendations. The engine also recommended
three unlabelled pairs, so overall duplicate-recommendation precision is unknown.
The 16 labelled negatives are authored technical conflicts, not a representative
sample of every possible non-duplicate.

Equivalent-positive retrieval recall is **16/16**, while final duplicate
recommendation recall is **3/16**. Twelve equivalents went to REVIEW_REQUIRED;
one was LOW_SIMILARITY. They count as missed duplicate recommendations in the
explicit end-to-end metric, with conservative review abstentions separately
reported. All recommendations retain pending human review status. No actual
approval/merge performance is claimed.

Actual full-run classifications were 6 potential duplicates, 56 review required,
438 specification conflicts and 5 low similarity. Unlabelled portions were
respectively 3, 44, 422 and 4; those outcomes have not been independently verified.
In particular, a retrieved pair having different written specifications does not
prove that it was intended to describe the same procurement item.

### Group separation and uncertainty

All labelled edges, including conflict variants, are grouped before splitting.
Seed **26099** selects 4 development and 4 retrospective evaluation groups.
Each partition has 20 records and 16 labels (8 equivalent, 8 conflicting).
No material identity overlaps, and TF-IDF is fitted separately on each corpus.
The other 60 unlabelled catalogue records are excluded from the two split corpora
and retained in the full-catalogue regression run. No threshold tuning occurred.

| Partition | Duplicate TP / FP / FN / TN | Duplicate precision / recall / F1 | Equivalent manual review | Conflict TP / FP / FN |
| --- | --- | --- | ---: | --- |
| Development | 2 / 0 / 6 / 8 | 1.0 / 0.25 / 0.4 | 6 | 8 / 0 / 0 |
| Retrospective grouped evaluation | 1 / 0 / 7 / 8 | 1.0 / 0.125 / 0.222222 | 6 | 8 / 0 / 0 |

Both partitions retrieved all 16 labelled pairs. Unlike the full corpus, these
small partitions have no unlabelled *positive duplicate recommendations*, so
precision among their two/one actual recommendations is identifiable. Other
unlabelled pairs still prevent overall recall or retrieval-precision estimates.

These labels were previously inspected and used during implementation fixes;
the second partition is **not a genuinely unseen holdout**. There are only eight
correlated groups, with differing category coverage between partitions. A random
pair-level split would leak equivalent/near-identical material variants. The
retrospective grouped procedure avoids that identity overlap but cannot undo
prior label exposure. A prospectively isolated, independently reviewed industrial
dataset is needed for stronger validation. No calibrated confidence interval or
real-world accuracy claim is made.

### Configuration, processing time and reproducibility

Actual configuration: cosine/RapidFuzz weights **0.50/0.50**, high/general
thresholds **85/65**, **top-k 10** per method, cross-source-only analysis,
eligible-record cap **2,000**, unique-pair cap **20,000**. Algorithm version 3.0.0.

The saved canonical run measured matching endpoint time **0.498257 s** for the
100-record/505-candidate full corpus; case total including setup/import,
normalization and evidence reads was **1.121843 s**. Development and grouped
evaluation matching endpoints took **0.087924 s** and **0.199873 s**, respectively.
Refer to the generated report/JSON for full precision and timing components.
Timings are local single samples, exclude interpreter startup, and vary with
machine load; they are not a production scalability benchmark.

The final evaluator was executed twice. Input hashes, code hashes, group split
and all case metric dictionaries matched exactly. Operational timestamps, run
fingerprints and processing times naturally varied. The report saves Python,
SQLite, scikit-learn, RapidFuzz, NumPy and FastAPI versions; all backend Python
sources and the evaluator are hashed. JSON evidence is in ignored
`test-results/day3-audit/matching-evaluation.json`; the independent repeat is
`repeat-evaluation.json`, with the comparison in `reproducibility-check.json`.

## Actual automated verification

| Executed check | Actual result |
| --- | --- |
| Baseline existing full suite | 287 passed in 39.69 s |
| Initial targeted audit + matching API checks | 43 passed in 7.43 s |
| Preliminary full suite before final reporting refinements | 303 passed in 42.92 s |
| Intermediate evaluator refinement test | 15 passed, 1 failed in 14.19 s; new Markdown string-joining bug detected and fixed without changing assertions |
| Final `.venv/Scripts/python.exe -m pytest -v` | **303 passed in 83.94 s; 0 failed, 0 skipped; no warnings reported** |
| Actual pair evaluator after correction | Passed twice; matching hashes/splits/metrics |
| Actual authored-attribute evaluator | 40 cases passed; 112 expected attributes, 64 forbidden guesses, 170 source-evidence checks, 5 required warnings; 40 deterministic and 40 idempotent repeats |
| `python -m pip check` | No broken requirements found |
| `python -m compileall -q backend tests scripts/evaluate_matching.py` | Passed |
| `git diff --check` | Passed; only Git line-ending notices |

All 287 pre-existing tests remain, with their assertions retained. Sixteen audit
tests cover metric arithmetic/undefined denominators, provenance and contradictory
labels, group leakage, resource isolation, actual CLI reports, version freshness
and query-plan sorting. All automated database writes use temporary files.
Browser checks passed: 13 Day 1, 12 Day 2 and 13 Day 3 (38 workflow checks total),
with no uncaught JavaScript errors. Import, registry, normalization, matching,
conflict details, filters, explanations, keyboard and mobile cases remain covered.

Final pytest output: ignored `test-results/day3-audit/pytest-final.txt`.
The initial ad hoc query probe collected its plans but had a Windows temporary
cleanup error from a probe-owned open connection. The corrected probe uses the
application's closing connection helper and completed successfully. Its original
temporary directory was safely removed. This was an audit-harness mistake,
not an unresolved application connection leak.

## Critical safety checks

| Requirement | Verified evidence |
| --- | --- |
| SS304 vs SS316 | Category-specific matching unit tests and real authored pairs classify known grade differences as conflicts, never duplicates. |
| SCH40 vs SCH80 | Pipe schedule conflict tests, authored pairs and browser comparison/evidence checks pass. |
| Class 150 vs Class 300 | Valve designation tests retain systems/values and block duplicate recommendations; class is never converted to physical pressure. |
| Different dimensions | Fastener diameter/length/pitch, nominal pipe size and explicit unit-conversion comparisons pass. NPS/DN are not equated with physical OD. |
| Unknown attributes | Missing/ambiguous/invalid-evidence fields remain unknown and prevent high-score duplicate suggestions. Review outcomes are not counted as confirmed matches. |
| Bearing suffixes | Seal/clearance/model differences remain visible and conflict tests pass; no manufacturer mapping is invented. |
| Incompatible units/meanings | Unsupported physical dimensions and designation systems require review rather than incorrect conversion/comparison. |
| High similarity | Known comparable critical conflicts override text scores, including forced high-cosine unit cases and high-scoring actual labelled pairs. |
| Database preservation | Populated legacy migration, full original-row snapshots, leading zeros/provenance, repeated initialization, IDs/indexes, repeat runs and unique unordered pair constraints pass. |
| Failed/interrupted work | Transaction fault injection rolls back partial candidate publication; OS lock, real process exit and orphan-recovery tests pass. |
| APIs/frontend | Real pagination/filter/sort/query extensions, missing IDs, validation, safe errors, snapshot rendering, stale imports, source evidence and conflict details pass. |

## Code review and fixes

### Runtime freshness

Previously, freshness only compared stored material bytes. A new normalization
or matching algorithm version could leave unchanged historical rows marked
current. `describe_run` now also compares stored algorithm and normalization
versions with runtime versions and returns explicit `stale_reasons`. Historical
snapshots/scores stay intact, and frontend warnings include processing-rule
changes. Both drift cases have API regression tests. No scores or thresholds
were changed to improve the measured benchmark.

### Query performance

On an actual 505-candidate temporary database, EXPLAIN QUERY PLAN previously
showed temporary B-tree sorts for default and classification-filtered
score-descending/ID-ascending lists. Two new additive indexes remove those sorts:
`matching_run_score` and `matching_run_class_score`. Existing indexes are retained;
schema initialization remains idempotent and preserves material data.

A separate 50-query local probe measured default-list totals of **0.011232 s
before** and **0.062977 s after**, and classified-list totals of **0.005636 s
before** and **0.007930 s after**. These tiny noisy measurements did **not**
demonstrate a latency speedup. The established result is removal of sorting from
the query plans, not an invented performance gain. Larger representative runs,
controlled warm-up and repeated distributions are still needed. The raw probe
is saved as `test-results/day3-audit/query-performance.json`.

Sparse retrieval avoids dense all-pairs storage but can still have quadratic
CPU cost. The 10,000-total-row, 5,000-maximum-eligible-row, text/vocabulary,
snapshot and publication bounds remain explicit. LIKE/JSON filtering, facets
and whole-catalogue freshness hashing still have scan costs; detail-page hashing
is not an indexed constant-time lookup. Synchronous processing and client-side
loading of the material registry remain prototype limitations.

### Transactions, validation and rendering

SQL data parameters are bound, and sort/column choices come from fixed code
allowlists. LIKE metacharacters are escaped for literal search. Configuration
uses strict finite bounds; weights/thresholds and request sizes are checked.
Imports retain CSV/XLSX/archive safety limits and atomic rejection. Source-backed
evidence and selected compatible units are checked before technical comparison.
SQLite foreign keys, unique unordered-pair constraints and transaction ownership
are retained. API errors do not expose database paths/tracebacks. Imported source
text and explanations use safe DOM text nodes, not HTML insertion. No approval,
merge or code-generation write API exists.

## Data preservation and Git hygiene

All shipped catalogue/label/metadata files and attribute fixtures were retained.
Fifteen of sixteen pre-audit data-file hashes stayed identical. `data/matriq.db`
changed at the byte level; the two authorized additive indexes are now present.
No claim is made that its database bytes were unchanged. Read-only inspection
found 0 material records, 1 run-history row, 0 candidate rows and
`PRAGMA quick_check = ok`. Existing empty-run history was not deleted. Evaluator
samples/results were not seeded into this application database; populated-row
preservation is established by isolated regression tests rather than invented
live records.

Git staging was inspected and is empty, so no unstage action was needed. No
tracked conventional database/credential/cache/test-output paths were found.
Ignore checks covered environments, node_modules, SQLite files/sidecars, lock
files, `.env`, secrets, screenshots and generated test output. Existing ignore
rules were sufficient. Requested Markdown reports/guides remain reviewable source
artifacts; detailed generated JSON, logs and screenshots stay under ignored
`test-results/`. No files were staged, committed, published or sent externally.

## Files changed in this audit

Created: `backend/services/matching_evaluation.py`,
`tests/test_matching_evaluation.py`, `DAY3_EVALUATION_REPORT.md`,
`DAY3_IMPLEMENTATION_GUIDE.md` and `DAY3_AUDIT_REPORT.md`.

Modified: `scripts/evaluate_matching.py`, `backend/services/matching_service.py`,
`backend/migrations.py`, `frontend/matching.js`, `README.md` and
`DAY3_MATCHING.md`. No dependencies or Day 1/2 extraction rules were changed.
No existing tests or assertions were removed/weakened.

## Unresolved limitations

No failing tests remain. Final duplicate recommendation recall is low on the
authored equivalent subset, principally because specifications are missing and
correctly routed to review; PAIR-005 remains below the default similarity
threshold. This is reported, not hidden by threshold tuning or invented ratings.

Overall precision/recall cannot be inferred from unlabelled pairs. The eight
previously seen synthetic groups cannot support a blind industrial validation
claim. Required fields, literal model/standard handling and regex dictionaries
are limited; manufacturer qualification and engineering tolerances are not
established. Browser coverage is headless Chrome at selected sizes, not every
engine/assistive technology. Authentication, production job/indexing design,
independent industrial labels and Day 4 approval/code generation remain outside
this work.
