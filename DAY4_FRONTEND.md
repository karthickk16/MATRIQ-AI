# Day 4 frontend: human decisions and a traceable material registry

Implemented and verified on 27 November 2026 (Asia/Calcutta).

The existing navy sidebar, blue accents, slate background, white panels, Inter
fonts and Day 1–3 screens are retained. No frontend framework or dependency was
added. All displayed records and metrics come from the FastAPI/SQLite backend.

## What you can do

- **Approval Queue** shows pending/approved/rejected/deferred candidate-pair
  counts for the latest completed run. Search source codes, descriptions and
  normalized descriptions; filter status/category/CPSE; sort similarity, date or
  status; paginate on the server.
- **View Details** opens a native accessible dialog with original/normalized
  descriptions, category/UOM, all extracted attributes, evidence, conflicting
  values, unknown specifications and the three similarity components. Source
  codes retain their leading zeros. Similarity is labelled `/ 100`, never a
  confidence percentage.
- Enter a reviewer identifier and mandatory reason to **Approve**, **Reject**
  or **Defer**. Approval has a second explicit confirmation. While saving,
  controls and dialog closure are disabled to prevent concurrent submissions.
  Backend errors appear in the drawer. Unchanged retries keep their idempotency
  key if the response is lost or times out.
- Known conflicts, stale/historical runs and unresolved critical specifications
  explain why approval is disabled. Missing details can be rejected or deferred.
  The advanced verified-evidence section accepts the backend's actual JSON array
  contract and links to Swagger. Supply only facts already independently verified
  outside the app; names/references are caller attestations, not authenticated
  identities or certificates. Known conflicts cannot be overridden.
- **Unified Materials** shows real codes, canonical descriptions/categories,
  mapped source counts, distinct CPSE counts and creation dates. Search canonical
  or original mapped source codes/descriptions, filter category/CPSE and paginate.
  Details list every original member, mapping decision, stored source snapshot,
  approved interpretation, evidence and canonical provenance. Changed groups show
  revalidation warnings. An audit link opens the associated stored decisions.
- **Analytics & Reports** displays five accessible bar-chart summaries: material
  categories, CPSE sources, matching classifications, approval statuses and conflict
  attributes. Every bar has its actual numeric count and a native tooltip.
  Records, pairs and attribute occurrences have distinct labels. Coverage is
  mapped records divided by total records; empty coverage is unavailable. Historical
  assignments can need revalidation, so coverage is not an industrial validation
  score or a financial savings claim.
- **Audit History** shows reviewer, action, reason, candidate/source identifiers,
  unified code where applicable and stored UTC timestamp. Filter exact reviewer,
  action or unified group ID and paginate. Candidate and group buttons open their
  actual detail views.
- **Export Center** has CSV/XLSX downloads for originals, normalized materials,
  matches, conflicts, unified master, mappings and approval history. These call
  `/api/export`, use the response filename and download its actual bytes. Loading
  and backend errors are visible. Pair exports default to the latest completed
  run; an option pins the displayed run. Other exports use their current stored
  tables. XLSX explicitly stores text identifiers; import CSV code columns as Text
  in Excel. Backend formula-injection protection remains in force.
- **Dashboard** adds pending approval pairs, unified group count and actual
  harmonization coverage. Decisions refresh metrics and invalidate affected lists.
  Existing normalization statistics and matching snapshot warnings remain intact.

## Files and connections

| File | Change |
| --- | --- |
| `frontend/governance.js` | Builds only the new pages and sidebar items using safe DOM APIs; fetches metrics, paginated lists, pair/group details, decisions and export bytes. Owns dialog focus, confirmation, request tokens, timeouts and idempotent retries. |
| `frontend/governance.css` | Extends existing design tokens/components. New tables become labelled stacked cards at mobile widths; charts and comparison columns become single-column layouts. |
| `frontend/index.html` | Loads the new stylesheet and deferred script before the original app's route initialization. |
| `frontend/app.js` | Registers the new page routes instead of their old planned placeholders; existing import/registry/normalization behavior stays in place. |
| `backend/governance_api.py` | Adds bounded search/sort parameters for approvals, search for unified materials and an optional unified-group audit filter. |
| `backend/services/governance_queries.py` | Implements these parameterized SQL filters, includes stored unified codes in audit rows, and computes CPSE/unified-category distributions from the database. |
| `scripts/verify_governance_frontend.mjs` | New real-browser workflow against an isolated server/database. |
| `scripts/run_frontend_tests.py` | Adds `--governance` routing to the existing isolated browser runner. |
| `tests/test_governance_frontend.py` | Includes that workflow in the full pytest suite. |
| `scripts/verify_frontend.mjs`, `scripts/verify_matching_frontend.mjs` | Replace obsolete planned-page expectations with functional pages, real counts and retained responsive checks. Existing Day 1–3 assertions remain. |

The browser sends relative `/api/...` requests to the same FastAPI server. The
database remains authoritative: buttons provide early feedback, while the server
rechecks current sources, conflicts, evidence and every group member inside the
approval transaction. No original material is edited by the new screens.

New query parameters:

- `/api/approvals`: `search` (up to 200 characters), `sort` = score_desc,
  score_asc, newest, oldest or status; existing filters/pagination remain.
- `/api/unified-materials`: optional `search` (up to 200 characters).
- `/api/audit-log`: optional positive `unified_id`; rows now also include nullable
  `unified_material_id` and `unified_code` from actual stored relationships.
- `/api/analytics`: adds `cpse_source_distribution` entries
  `{source_cpse, source_records}` and `unified_category_distribution` entries
  `{normalized_category, unified_groups}`. Facets cover the entire database,
  independently of the currently displayed list page.

## Verification actually executed

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_governance.py -q
.\.venv\Scripts\python.exe scripts/run_frontend_tests.py --governance
.\.venv\Scripts\python.exe -m pytest -v --junitxml=test-results/day4-frontend/pytest.xml
```

- Existing Day 4 backend checks: **63 passed in 10.20 seconds** after the API
  query additions.
- Full suite: **367 passed, 0 failed in 86.43 seconds**. This includes all four
  real-browser workflows (Day 1, normalization, matching and governance) and all
  existing Python/API/attribute/evaluation checks.
- New standalone workflow: **11 grouped browser checks passed**, covering empty
  states, real metrics, filters/search/sort/pagination, conflict blocking,
  rejection/deferral, required input, approval confirmation, concurrent-click
  protection, stored evidence, compatible group additions, source provenance,
  audit links, charts, all 14 downloads, actual stale-result blocking, injected
  backend/network error recovery, literal hostile text and no uncaught JS errors.
- Desktop 1440px and mobile 390px checks passed. Screenshots were visually
  inspected for the queue, analytics and mobile review drawer; mobile tables use
  stacked cards. The final mobile-style changes were rerun in the standalone
  browser workflow after the full suite's initial start.
- Read-only source comparison: the original **202 application rows** and their
  complete ordered material-row checksum remained unchanged.

Browser tests generate only synthetic test records in disposable databases.
Fault-injected errors are explicitly simulated; success responses, decisions,
mappings, chart values and downloads use the real backend. Generated screenshots,
JSON verification and pytest XML stay ignored in `test-results/day4-frontend/`.

To run with retained browser artifacts:

```powershell
$env:MATRIQ_BROWSER_ARTIFACTS = 'test-results/day4-frontend'
.\.venv\Scripts\python.exe scripts/run_frontend_tests.py --governance
```

## Remaining limits

Verified-evidence entry is an advanced JSON workflow, not a document-verification
system. Authentication, authorization, external certificate verification, merging
existing groups, revocation and replacement of committed evidence remain outside
this prototype. The existing backend bounds and synthetic-only limitations still
apply. Browser checks use headless Chrome; other engines and assistive technologies
have not been exhaustively tested. No deployment or fake analytics were added.
