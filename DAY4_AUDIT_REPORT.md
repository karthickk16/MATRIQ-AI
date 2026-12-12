# MATRIQ AI Day 4 audit

Audit date: 27 November 2026, Asia/Calcutta. Scope: local Days 1–4 only.

This system uses synthetic industrial fixtures, demo-level reviewer/verifier
attribution and a proposed local material-code convention. Nothing in this audit
establishes real-world industrial accuracy, official CPSE adoption, procurement
savings or authenticated engineering approval. No Day 5 deployment was added.

## Live database preservation and the 202-record finding

The provenance investigation opened `data/matriq.db` using SQLite `mode=ro`, set
`PRAGMA query_only=ON`, and read one transaction. It did not call the application
lifespan or API helpers against the live database: those can initialize schemas
or recover run state. All experiments ran against disposable databases instead.

The database contains **202 original material records**, explained by these
actual stored import batches:

| File | Imported at, UTC | Material IDs | Records |
| --- | --- | --- | ---: |
| sample_materials.xlsx | 2026-11-27 03:59:15.766009+00:00 | 1–100 | 100 |
| sample_materials.csv | 2026-11-27 03:59:25.679504+00:00 | 101–200 | 100 |
| test_materials.csv | 2026-11-27 03:59:42.307488+00:00 | 201–202 | 2 |

The first two batches each exactly match the current 100-row sample fixture as a
multiset of CPSE, original code, description, category and UOM. The CSV and XLSX
fixtures contain the same data. Importing both appends two copies; the importer
deliberately preserves duplicates for analysis rather than silently discarding them.
This is an upload-history explanation, not a migration/normalization duplication.

There are **102 distinct `(source_cpse, source_material_code)` identities**,
**100 repeated identity groups** and **100 extra identical source rows**. No
repeated identity has differing description/category/UOM payloads in this snapshot.
CPSE-A and CPSE-B each have 41 rows / 21 identities; CPSE-C/D/E each have 40 rows /
20 identities. The two small-test codes are `001` and `002`, distinct literal
identifiers from padded sample codes such as `000001`/`000002`; they were not
numerically collapsed or rewritten.

SQLite `integrity_check` returned **ok**; `foreign_key_check` returned **no
violations**. Ordered row hashes for every live table matched before and after
the investigation. That includes original/normalized materials, all three matching
runs, 1,297 stored candidates, SQLite sequence state and the currently empty
governance tables. No live approvals, mappings or codes were invented for testing.

The ordered material-row checksum also remained the previously recorded:
`80f75d84a6bb0bc9282ede1f43f88102439d65008b1376a93d4e075915dee8cc`.

## Repeated imports and conflict-volume investigation

Latest stored completed run: **#3**, algorithm **3.0.0**, normalization **2.0.1**.
Its actual configuration is cosine weight 0.5, RapidFuzz weight 0.5, high threshold
85, candidate threshold 65, top-k 10, within-source comparisons false, maximum
eligible records 2,000 and maximum candidate pairs 20,000.

A pure engine replay of the current normalized records and a separate temporary
SQLite import/normalize/match replay both reproduced its counts exactly:

| Synthetic experiment | Source rows | Candidate pairs | Potential duplicate pairs | Review pairs | Conflict pairs | Low-similarity pairs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Sample imported once | 100 | 505 | 6 | 56 | 438 | 5 |
| Same sample imported twice | 200 | 1,275 | 24 | 224 | 1,007 | 20 |
| Replay all live payloads | 202 | 1,297 | 24 | 226 | 1,013 | 34 |
| One copy of each exact source payload, diagnostic only | 102 | 525 | 6 | 57 | 449 | 13 |
| Sample once with top-k 1, diagnostic only | 100 | 86 | 6 | 33 | 45 | 2 |

All experiments retain the implemented engine and technical validator. The last
two rows are temporary sensitivity experiments, not live cleanup or recommended
retrieval settings. Their exact configurations and measured timings are saved
in `test-results/day4-audit/provenance-and-retrieval.json`.

Findings:

- Repeat uploads increase row-pair totals. The stored 1,297 pairs represent only
  **355 distinct unordered CPSE/code identity pairs**: 942 additional row pairs
  compare identities already represented elsewhere. The 1,013 conflict row pairs
  represent **280 conflicting identity pairs**, with 733 repeated-identity row
  pair occurrences. These are diagnostic identity counts, not merged materials.
- Repetitions also compete for the same bounded top-k slots. The 102-row diagnostic
  contains 525 distinct identity comparisons, while the repeated 202-row catalogue
  retrieves only 355 distinct identity comparisons. Candidate coverage therefore
  does not improve merely because row-pair counts increased. TF-IDF corpus weights
  and tie/neighbor competition also change; the effect is not a constant multiplier.
- The engine blocks unrelated reliable categories; all 1,013 stored conflicts
  are within the same normalized category. There are no stored conflict pairs
  using the unknown-category fallback in this snapshot. However, categories are
  broad: **259** conflicts compare different explicit product subtypes (such as
  different component/pump/valve types).
- **425 of the 1,013 conflicts score below 65**, the configured text threshold.
  The code retrieves top-k cosine/fuzzy neighbors first and checks specifications
  before applying text thresholds. Thus an unrelated low-text neighbor with a
  written technical difference remains a conflict, rather than becoming a
  low-similarity row. This is conservative safety behavior, but its displayed total
  measures differences among retrieved pairs, not confirmed duplicate problems.
- Lowering top-k sharply reduces count volume in the sensitivity run, but has
  not been validated as a safe production recall tradeoff. No retrieval threshold,
  classification precedence or critical conflict rule was weakened in this audit.

Stored conflict-pair categories: Bearings 88, Bolts 128, Electrical components
152, Motors 112, Nuts 112, Pipes 161, Pumps 106 and Valves 154 (sum 1,013).
Conflicting-attribute occurrence totals are a different measure: a single pair may
contribute grade, size, schedule and other differences simultaneously. The JSON
report saves that distribution separately.

There are no independent labels for every stored pair. Broad retrieval is not
proof that a written difference is a false positive; no overall conflict accuracy
or precision is inferred from these counts. Future work could add repeat-import
warnings, explicit batch scope and independently evaluated subtype-aware retrieval.
Those changes require separate design/evaluation and were not silently introduced.

## Workflow and safety checks

| Requirement | Verification |
| --- | --- |
| Day 1 CSV/XLSX import | Existing validation/decompression/atomic-import tests; new full CSV and XLSX import→normalization→matching→approval→restart→export chains. |
| Normalization/extraction | Existing deterministic/idempotent unit/API tests and 40 independently authored attribute fixtures. Decimal pitch, evidence, original values and technical differences remain intact. |
| Unique persistent codes | Persistent category sequences, UNIQUE code constraint, one mapping per source primary key; all eight prefixes covered. Rollback restores sequence state. |
| Direct API conflict protection | SS304/SS316, SCH40/SCH80, Class 150/300, differing dimensions and bearing suffixes reject approval with no publication. Text similarity cannot override them. |
| Missing critical facts | Empty/incomplete/malformed/self-verified evidence is rejected; unsupported nominal/pressure meaning is blocked. Evidence cannot replace a known incompatible value. |
| Stale approval protection | Imports, changed source data, normalization reprocessing and historical matching candidates block new approval. Historical idempotent receipts do not publish a new decision. |
| Repeated/concurrent requests | Identical-key retries commit once; conflicting key reuse fails; concurrent same/different candidate requests share proper SQLite transactions without duplicate codes or source mappings. |
| Group-wide compatibility | All unordered member pairs checked, not only seed/candidate. Conflicting existing members and automatic merges of two existing groups are blocked. |
| Non-transitive chain | Motor A=415 V, B initially unknown but independently verified 415 V, C=690 V: A/B approval cannot make B a bridge into a group with C. |
| Original preservation | Exact pre/post source rows, leading-zero codes, descriptions and provenance equality asserted. Live table hashes verified read-only. |
| Restart/rerun durability | Decisions, events, mappings and codes persist across new FastAPI lifespans, additive migration reruns and unchanged matching reruns. |
| Analytics | Actual SQL counts, pair/event/record scopes and group CPSE coverage; snapshot-race regression added and fixed. |
| Exports | Seven datasets × CSV/XLSX use actual records. Literal XLSX text and escaped formula-like CSV values tested; zero-padded codes retained. Oversized/unsupported Excel cells reject safely rather than truncate. |
| Frontend | Four existing/new real-browser workflows cover filters, pagination, confirmation, approval/rejection/deferral/evidence, unified details, chart counts, audit links, all 14 downloads, stale/network/backend failures, XSS payloads and desktop/mobile layouts. |

## Genuine bugs fixed

1. **Mixed analytics snapshots.** Matching freshness was computed before a
   separate read transaction counted source records. An intervening import could
   produce an updated material total with `stale: false` for the previous snapshot.
   A new regression reproduced this exact failure. `matching_stats_snapshot` now
   derives fingerprints, run metadata, counts and facets inside the caller's one
   SQLite read transaction; analytics uses that same transaction for its totals.
2. **Pinned-export fallback after metadata failure.** A failed analytics refresh
   cleared the saved run object but retained a checked pin option and old scope
   copy. The download could silently omit `run_id` and use the latest run. The UI
   now clears unavailable scope, disables pin selection, and refuses a pinned pair
   export until run metadata is refreshed. A browser regression verifies that no
   export HTTP request is sent on that failure path and that refresh recovers it.

Both fixes preserve conflict protections, original data, API payload shape and
working functionality. No assertion was removed or weakened.

## Executed verification and artifacts

Baseline command: `.venv/Scripts/python.exe -m pytest -v` (with an additional
JUnit output path) — **367 passed in 84.61 seconds**.

The new snapshot regression was deliberately run before its fix: **1 failed,
2 passed** (the two complete CSV/XLSX workflow checks already passed). After the
fix, the focused governance/matching API suite returned **93 passed in 14.46 seconds**.
The final complete suite returned **370 passed, 0 failed, 0 skipped in 87.14
seconds**. This includes all four real-browser workflows and the three added
Python/API regression cases. There are no remaining test failures in this audit.
Browser reports contain 13 Day 1, 12 normalization, 13 matching and 11 governance
grouped checks (49 grouped checks within the four pytest browser cases), all
passing with empty browser-error lists.

Additional actual commands:

```powershell
.\.venv\Scripts\python.exe -m pytest -v --junitxml=test-results/day4-audit/pytest-final.xml
.\.venv\Scripts\python.exe scripts/audit_day4_data.py
.\.venv\Scripts\python.exe scripts/evaluate_matching.py --output test-results/day4-audit/matching-evaluation.json --report test-results/day4-audit/matching-evaluation.md
.\.venv\Scripts\python.exe scripts/evaluate_attributes.py --output test-results/day4-audit/attribute-evaluation.json
.\.venv\Scripts\python.exe -m pip check
```

Attribute evaluation: **40/40 cases**, 112/112 expected attributes, 64/64 unknown
guards, 170/170 evidence checks, 40/40 determinism and idempotence checks, and 5/5
warning expectations passed. These are authored synthetic fixture checks, not an
industrial extraction-accuracy estimate.

Matching evaluation rerun: 100 synthetic records, 32 authored labeled pairs;
32/32 labels retrieved. Of 16 labeled equivalent pairs, 3 received duplicate
recommendations, 12 required review and 1 was below the threshold. All 16 authored
conflicting pairs were classified as conflicts. On the labeled subset, duplicate
TP=3, FP=0, FN=13, precision=1.0 (only three labeled recommendations), recall=0.1875,
F1=0.315789. Three additional duplicate recommendations are unlabeled, so overall
precision is unknown. The split is retrospective, not a genuinely unseen holdout.
None of these results establishes real-world performance.

Reports, screenshots and JSON are generated under ignored `test-results/day4-audit/`.
The new `scripts/audit_day4_data.py` is reproducible, uses read-only live access,
and stores per-table preservation hashes, batches, diagnostic configurations,
timings and measured pair counts. It never deletes or normalizes live records.

Audit-specific source changes: added `scripts/audit_day4_data.py`; extended
`tests/test_governance.py` with two complete import/restart/export cases and the
snapshot regression; updated `backend/services/matching_service.py` and
`backend/services/governance_queries.py` for coherent analytics reads; updated
`frontend/governance.js` and `scripts/verify_governance_frontend.mjs` for the pinned
export guard and its browser regression; extended `.gitignore`; updated README,
the Day 4 guide and this report. Earlier Day 4 implementation/frontend work in
the working tree was retained.

## Git hygiene and remaining limits

No files were staged at audit time; no generated or sensitive staged files needed
unstaging. No tracked files matched the ignored database/cache/secret/artifact
patterns checked. Existing exclusions cover SQLite files and sidecars, local
configuration/secrets, virtual environments, caches, node_modules and generated
screenshots/test reports. Backup directories and `*.bak`/`*.backup` patterns were
added; ignore checks confirmed example databases, backups, secrets, caches and
artifacts are excluded. Required synthetic CSV/XLSX fixtures stay versionable.

Reviewer and verifier identifiers remain unauthenticated caller input. Independent
technical evidence must be verified outside the app; a quote/reference is not
certificate authentication. Existing-group merging, revocation/unmapping,
replacement of committed evidence and deployment remain unimplemented. Audit
triggers are append-only under the application contract, not tamper-proof against
database administrators. Proposed MAT codes do not prove equivalence or official
adoption. Group size, catalogue/retrieval and export bounds remain prototype limits.
Browser coverage is headless Chrome, not exhaustive browser/assistive-technology
certification. CSV has no native type schema: import identifier columns as Text
or use XLSX. Coverage counts stored assignments, including those needing revalidation.

The 202-row repeated-import history is preserved intentionally. Correcting that
history, changing candidate retrieval scope, or making industrial-accuracy claims
requires separate explicit work; this audit did not remove records or relax safety.
