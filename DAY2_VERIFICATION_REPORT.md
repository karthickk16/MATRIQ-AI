# MATRIQ AI Day 2 verification report

Completed 26 November 2026 (Asia/Calcutta).

## Final executed checks

- `.venv\Scripts\python.exe -m pytest -v`: **157 passed in 20.00 seconds**;
  0 failed, 0 skipped, 0 warnings.
- All 77 Day 1 tests are unchanged and passed, including its real-browser check.
  The 80 new Python test cases also passed. The test run used temporary databases.
- `python -m pip check`: No broken requirements found.
- `python -m compileall -q backend tests`: passed.
- `git diff --check`: passed. Git's LF-to-CRLF notices are line-ending notices,
  not pytest warnings or whitespace failures.
- A Git comparison confirmed no changes to existing test assertions, frontend
  files, dependency requirements, or synthetic catalogue/evaluation datasets.

Full final pytest output: `test-results/day2/pytest.txt` (ignored by Git).

## Implemented and verified

The implementation provides deterministic, idempotent normalization, controlled
category/abbreviation/UOM vocabularies, safe explicit unit conversion, and
category-aware technical extraction for the synthetic catalogue's seven families
(Bolts and Nuts share the Fasteners family). Attributes include original source
evidence, units, qualifiers and explicit ambiguity representations.

The three added endpoints are `POST /api/normalize`,
`GET /api/normalization/stats`, and
`GET /api/materials/{material_id}/attributes`. Request validation, bounded batches,
pending-only processing, selected-ID reprocessing, actual persisted counts,
record failure persistence, and database-error rollback are tested. Swagger's
schema contains the new contracts. Day 1 response shapes are preserved.

## Original data and migration

Before implementation, a SQLite backup was created at
`data/day1-before-day2.db`, and original rows/schema were recorded under
`test-results/day2/`. Both locations are ignored by Git.

The default application database, `data/matriq.db`, contained zero records at
the start of this work. It was migrated additively and initialized twice to
verify repeat safety. It now contains all eight requested derived columns,
passes `PRAGMA quick_check`, and still has the same original records. No sample
rows were inserted into this application database for verification.

A separate migration test starts with a populated Day 1 schema, a custom index,
an existing ID of 17, leading-zero code and original provenance. Both repeated
initialization and a later insert preserve the old values, index and ID sequence.

## Actual synthetic API exercise

In a newly created temporary database, the sample CSV was imported and processed
through the actual APIs. The persisted batch response was:

```json
{
  "processed": 100,
  "successful": 100,
  "failed": 0,
  "warning_count": 7,
  "records_with_warnings": 7,
  "normalization_version": "2.0.0"
}
```

The normalization statistics endpoint independently returned total 100, pending 0,
successful 100, failed 0, 7 warnings on 7 records, and outdated 0. Every raw
material returned before processing matched the original fields afterward,
including the raw fields returned through each individual attributes endpoint.

The warnings are intentional conservative review flags for unsupported/unqualified
size notation and an unspecified pressure-class standard. They are not cross-record
conflict detections, AI predictions, or an accuracy/confidence assessment.

Machine-readable exercise results are saved in
`test-results/day2/migration-and-sample-results.json`.

## Test coverage

The new tests exercise decimal/fraction parsing; compatible/incompatible units;
UOM/category aliases; Unicode and technical punctuation; unknown abbreviations;
all seven category extractors; exact original evidence offsets; all 100 synthetic
records for deterministic results and idempotence; technical distinctions;
ambiguous grades/voltages; equivalent explicit quantities; nominal-versus-physical
sizes; missing specifications; fastener pitch/length notation; conflicting source
categories; protected model tokens; bearing suffixes; and SI prefix casing.

Database/API tests cover a populated legacy schema, repeated additive migration,
raw response preservation, pending states, no-op repeat processing, explicit
reprocessing, batching, real warning/stat counts, persisted processing failures,
transaction rollback after an SQL failure, invalid/missing IDs, body limits,
full lifespan restart, rule-version changes and oversized description processing.

An initial new test exposed `230/400 V` being read as the arithmetic fraction
0.575 V. The implementation was corrected to retain voltage candidates and a
review warning; that test passes without weakening its assertions. Additional
regressions ensure ambiguous lowercase SI spellings cannot become mega-units on
a later normalization pass, and an explicit full bearing model is not incorrectly
marked ambiguous against its own base number.

## Limits and excluded work

The implementation is a conservative dictionary/regex system for the supported
catalogue, not a universal engineering parser. Unknown fields remain absent or
null; ambiguous values require human review. No dimensions are inferred from
bearing models, RPM from pole counts, physical diameters from nominal sizes, or
pressure measurements from class designations.

Descriptions over 100,000 characters are retained as raw imports but fail
normalization safely. Processing is synchronous in bounded SQLite transactions;
large production jobs need a separate scheduling/concurrency strategy. For
reprocessing multiple batches, use explicit ID groups as documented.

This report records the original backend implementation milestone. A subsequent
frontend upgrade now exposes Day 2 through the existing website; see
[DAY2_FRONTEND.md](DAY2_FRONTEND.md) for the latest browser verification results.
The local-development authentication/deployment limitations still apply.
No matching, duplicate merging, cross-record conflict detection, unified code
generation, or mock AI confidence scores were added. No dependency was added.

See [DAY2_NORMALIZATION.md](DAY2_NORMALIZATION.md) for every new file/function,
column, API, rule, example command, warning policy and supported unit.
