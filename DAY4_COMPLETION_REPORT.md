# Day 4 completion report

Date: 27 November 2026 (Asia/Calcutta).

This records the backend implementation stage. The subsequent frontend work and
clean full-suite rerun are documented in [DAY4_FRONTEND.md](DAY4_FRONTEND.md):
367 tests passed, including the previously fixture-blocked checks. Approval,
analytics, unified registry, audit and export pages are now implemented.

## Implemented

Persistent reviewer decisions, append-only audit history, approval-time technical
revalidation, transactional category sequences and unified source mappings are
implemented. All seven requested read/write/export routes are registered. SQL
analytics distinguish records, pairs and historical review events. Seven actual
database datasets can be downloaded as CSV or XLSX with formula-injection
protection, original identifiers and appropriate provenance.

Approvals block known conflicts, incomplete evidence, stale/historical runs,
incompatible existing members and automatic merging of existing groups. They
check every group-member pair. Idempotent retries and SQLite write serialization
prevent duplicate publication. A transaction fault rolls back mappings, master,
sequence, decision and audit event together.

## Files

Created:

- `backend/governance_api.py`
- `backend/review_models.py`
- `backend/services/review_identity.py`
- `backend/services/governance.py`
- `backend/services/governance_queries.py`
- `backend/services/exports.py`
- `tests/test_governance.py`
- `DAY4_IMPLEMENTATION_GUIDE.md`
- `DAY4_COMPLETION_REPORT.md`

Modified:

- `backend/database.py`: invokes the additive migration.
- `backend/migrations.py`: new tables, foreign keys, indexes, immutable-history
  triggers and effective review view; preserves the Day 3 table constraints.
- `backend/main.py`: registers routes and bounds decision bodies.
- `backend/services/matching_service.py`: returns effective persisted review status.
- `backend/services/specification_validation.py`: optional evidence callback;
  default Day 3 validation remains intact.
- `README.md`: Day 4 overview and current functionality.
- `.gitignore`: ignores Windows-generated `desktop.ini`.

No frontend files, dependencies or original test assertions were changed. The
existing Approval Queue/Analytics pages remain planned; use Swagger for the new
backend functionality. No deployment was added.

## Verification record

All automated API tests use temporary databases; browser workflows launch their
own disposable servers/databases. No synthetic approval was inserted into the
application database.

- Existing matching/normalization API checks: 51 passed during integration.
- Existing matching API checks: 27 passed after route/export integration.
- Initial Day 4 checks: 43 passed, then 55 passed as coverage expanded.
- Earlier full suite: 358 passed in 90.35 seconds, including all three browser
  workflows (the then-current 55 Day 4 tests plus 303 existing tests).
- Expanded restricted full run: 360 passed, 3 failed in 1099.84 seconds. Failures:
  original import browser workflow, normalization browser navigation timeout,
  and evaluation CLI unable to read `data/sample_materials.xlsx` (PermissionError).
- Rerun with normal machine access: 361 passed, 2 failed in 105.62 seconds.
  Normalization/matching browser workflows passed; import browser upload and
  evaluation CLI still failed while reading the XLSX fixture. Excel was running;
  a workbook lock is suspected, not proven. No assertions were weakened.
- Final Day 4 checks: **63 passed in 11.26 seconds**, including the explicit
  non-transitive motor-chain check and nominal/pressure meaning checks. No failed
  Day 4 test remains. The two fixture-dependent regression checks remain blocked
  pending closure of the Excel workbook and a clean rerun.
- `python -m compileall -q backend tests/test_governance.py`: passed.
- `python -m pip check`: no broken requirements.
- `git diff --check`: passed; only normal Windows line-ending notices.
- Git index contained no staged files. Databases, backups and test results are
  ignored; no source file was staged or deleted.

Commands actually used include:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m pytest -v --junitxml=test-results/day4/pytest.xml
.\.venv\Scripts\python.exe -m pytest -v --junitxml=test-results/day4/pytest-recheck.xml
.\.venv\Scripts\python.exe -m pytest tests/test_governance.py -q --junitxml=test-results/day4/governance.xml
```

Generated local XML reports are ignored in `test-results/day4/`. Earlier failed
development checks corrected a newly written classification name to the actual
`REVIEW_REQUIRED` contract and an incorrectly placed new fixture block. Existing
tests were preserved. The final review also fixed an oversized-catalogue approval
path to return a safe 409 and blocked incomplete nominal/pressure designations.

## Source preservation

A read-only before/after comparison found the same 202 application material rows,
including all original and normalized columns, IDs and timestamps. SHA-256 of
the ordered material tuple serialization remained:

`80f75d84a6bb0bc9282ede1f43f88102439d65008b1376a93d4e075915dee8cc`

An ignored local SQLite safety copy exists at `data/day4-safety-copy.db`. Tests
also verify additive migration reruns, original row equality, foreign-key
integrity, decision persistence across application restart and matching reruns,
all eight code prefixes, concurrent approvals, group membership and rollback.

## Limits

This is a synthetic-data prototype. Reviewer/verifier names are caller-supplied
attribution. The application cannot authenticate a certificate or its truth.
Independent technical evidence must be verified outside the application; its
reference, verifier, time, quote and selected values are retained for inspection.
MAT codes are proposed local codes and do not establish an official CPSE standard.

Group merges, revocation/unmapping, replacement of committed evidence,
authentication/authorization and production deployment remain unimplemented.
Groups are capped at 250 members; exports at 10,000 rows and 64 MiB. CSV has no
type schema: import codes as Text in Excel, or use XLSX to retain text typing.
Persisted mapping coverage includes assignments needing revalidation and is not
an industrial accuracy, procurement savings or financial performance claim.

See [the implementation guide](DAY4_IMPLEMENTATION_GUIDE.md) for every table,
service function, API request/response field, business rule and operating command.
