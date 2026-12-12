# Day 3 frontend: matching and conflict workspace

The existing navy sidebar, electric blue, slate surfaces, Inter typography,
icons and spacing are retained. Dashboard, CSV/XLSX import, registry and
normalization workflows remain available. AI Matching and Conflict Detection
are now functional pages, rather than planned placeholders. Approval Queue,
approval actions and unified material code generation remain planned for Day 4;
extended analytics is also planned.

## Use the pages

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

Open <http://127.0.0.1:8000/#matching> or <http://127.0.0.1:8000/#conflicts>.
Import and normalize records first. Run AI Matching creates an actual persisted
backend run; it does not merge or approve any materials. Default analysis is
across different CPSE sources, with an explicit option to include same-source
pairs. All source text is rendered safely as text.

The four matching cards display eligible analyzed materials, potential duplicate
pairs, manual-review pairs and specification-conflict pairs from the latest
completed run. Last-run identity/time, total snapshot records, exclusions and
same-source/cross-source scope are shown separately. Excluded-record details
show actual reason counts and the stored configuration used for that run.

Before any completed run, cards say Not analyzed. An actual completed empty run
can legitimately show zero analyzed records and candidates. An unavailable
matching API shows Unavailable and clears list/metric data. It does not pretend
there are zero matches. If a new run fails, the last completed results remain
visible, explicitly labelled with their old run ID, while the latest failed
attempt and its safe error are shown separately.

## Controls, tables and evidence

- Run AI Matching prevents repeated submissions. Processing state disables the
  run/settings and local import/normalization mutations. The backend OS lock is
  still authoritative for other tabs/processes. Remote running status is polled
  every three seconds until complete; no invented progress percentage is used.
- Collapsible controls expose supported weights, thresholds, top-k, record/pair
  caps and same-source analysis. Defaults are the backend starting heuristics,
  not industrially validated settings. HTML bounds and cross-field checks provide
  immediate feedback; backend validation remains authoritative. Invalid hidden
  controls open the parameter section so users can correct them.
- Matching rows show both original codes/CPSEs/descriptions from the stored run
  snapshots, combined similarity, classification, pending review status and
  View Details. Codes retain leading zeros. Search includes original/normalized
  descriptions, source codes and CPSEs. Source/category/classification filters,
  sort options and pagination execute on the server rather than a partial
  browser-side result list.
- Conflict rows show actual attribute names, both values/units/qualifiers and
  original evidence snippets/ranges. Red outlined comparisons make the values
  easy to distinguish. Filters support category, source and actual conflict type.
  High textual similarity never overrides specification conflicts.
- The native accessible comparison drawer presents both original and normalized
  descriptions, identities, TF-IDF cosine, RapidFuzz and combined scores, stored
  algorithm version/configuration, explanation, matching/conflicting attributes,
  missing or ambiguous values and source evidence. Unknowns are not filled in.
  Scores display two decimal places on a 0–100 scale, with underlying score in
  the card title. They are never labelled confidence percentages. Escape/Close
  restore focus, and keyboard focus stays in the modal.
- Under 760px, pair tables become vertically stacked labelled cards. Comparison
  columns and score cards also stack; long descriptions/evidence wrap or scroll
  within their own areas. The page itself should not overflow horizontally.

## Dashboard and staleness

Dashboard matching/conflict cards use `/api/matching/stats`, independently of the
legacy null AI fields in Day 1 `/api/stats`. They show the selected completed
run's candidate counts and explicit run scope, not claims about every current
registry record. No calibrated confidence or matching accuracy is displayed.

Imports, normalization and source changes can make results stale. The UI uses
the actual backend fingerprint check, shows STALE SNAPSHOT on the dashboard and
run scope, and warns in the comparison drawer. It continues to display immutable
historical descriptions/evidence rather than joining changed live registry text
onto old scores. Run matching again to create new results. Stale results are not
current duplicate recommendations. Requests that time out may still complete on
the backend; the UI refreshes/polls status before another submission.

## Frontend/backend connection

`frontend/matching.js` is a small separate vanilla-JavaScript module. It fetches
run statistics/facets and paginated candidates through relative same-origin URLs.
Full pair details are loaded on demand. `frontend/matching.css` extends the
existing design tokens; it does not replace the Day 1/2 stylesheet.

`app.js` continues to own import, registry, normalization and navigation. Small
workspace-refresh/busy events coordinate the two modules so an import or
normalization refresh also rechecks matching staleness, and local mutation
controls remain consistent during processing. Each list/drawer request has a
generation guard; superseded list fetches are aborted so a late response cannot
overwrite a newer search/filter selection or closed modal.

The backend retains its default list projection and adds optional
`include_materials=true` for lightweight immutable snapshot identities and
descriptions plus conflicting attributes. It avoids fetching full details for
every list row. SQL parameters handle search/source/category/conflict filters;
sort values are restricted to a fixed allowlist. Statistics return distinct
stored source/category/conflict-type facets. See [API details](DAY3_MATCHING.md).

All imported values, error messages, explanations and evidence use `textContent`
or native text options. There is no user-supplied HTML or new dependency.

## Files

Created for this frontend change:

- `frontend/matching.js`: run metrics/controls, list requests, filtering, drawer,
  error handling, safe rendering and module coordination.
- `frontend/matching.css`: matching controls/tables, comparison styling and
  responsive layouts using existing colours and typography.
- `scripts/verify_matching_frontend.mjs`: real Chrome/HTTP/SQLite browser checks.
- `tests/test_matching_frontend.py`: three isolated query-contract checks and the
  real browser workflow wrapper.
- `DAY3_FRONTEND.md`: this usage/architecture/verification guide.

Modified: `frontend/index.html`, `frontend/app.js`, `backend/matching_api.py`,
`backend/services/matching_service.py`, `scripts/run_frontend_tests.py`,
`scripts/verify_frontend.mjs`, `scripts/verify_normalization_frontend.mjs`,
`README.md` and `DAY3_MATCHING.md`. Older checkpoint reports have a link to this
subsequent frontend work; their historical test results are retained.

The two older browser scripts change their obsolete assertions that matching
and conflicts must be planned pages into assertions for functional empty pages.
Approval/analytics planned checks and existing import, registry, normalization,
safety and accessibility checks remain. No existing test was deleted.

## Verification commands and scope

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe scripts/run_frontend_tests.py --matching
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m compileall -q backend tests
```

The runner always owns a temporary SQLite database and an isolated ephemeral-port
server. Do not invoke the low-level JavaScript checker on the application server:
it imports explicitly synthetic test records. Optional
`MATRIQ_BROWSER_ARTIFACTS` keeps screenshots/results in an ignored output folder.
List/stat/detail HTTP 500 responses are explicitly injected only to verify error
handling; successful matching outputs come from real requests and SQLite.
The failed normalization record and pair-limit failed run are actual backend
failures, intentionally exercised by the fixture.

The fixture uses 12 synthetic imported records: 10 current successful normalized
records, 1 pending raw record and 1 oversized-description normalization failure.
It exercises real duplicate, review and conflicting candidates, unknown specs,
literal hostile markup, exclusions, source-preservation, paging/filter/sort,
run failure/recovery, stale imports, same-source configuration, keyboard and
390px mobile layouts. The original synthetic catalogue and labels are unchanged.

### Actual executed results

26 November 2026, Asia/Calcutta:

| Check | Actual result |
| --- | --- |
| Query-extension and matching API checks | 30 passed, 1 browser wrapper deselected in that targeted run |
| First full `python -m pytest -v` | 287 passed in 55.30 seconds |
| Final full `python -m pytest -v` | **287 passed in 52.27 seconds; 0 failed, 0 skipped; no warnings reported** |
| Day 1 browser workflow | 13 checks passed |
| Day 2 browser workflow | 12 checks passed |
| Day 3 browser workflow | 13 checks passed |
| Uncaught JavaScript errors | None across the three workflows |
| `python -m pip check` | No broken requirements found |
| `python -m compileall -q backend tests` | Passed |
| Node `--check` for `app.js` and `matching.js` | Passed |
| `git diff --check` | Passed; Git printed only line-ending notices |

Actual fixture output: cross-source analysis produced 16 candidate pairs
(9 potential duplicates, 1 review, 6 specification conflicts) from 10 eligible
materials. The explicit same-source option produced a new run with 17 pairs
(10 potential duplicates, 1 review, 6 conflicts). Both runs reported 2 exclusions:
1 pending and 1 failed normalization record. A later real import made the stored
run stale, as expected. These are fixture measurements, not industrial accuracy
or confidence claims. The failure logs for the oversized-description record and
pair-limit run are intentional negative checks, not unresolved test failures.

Full pytest output is in ignored `test-results/day3-frontend/pytest-final.txt`.
`test-results/day3-frontend/browser/` contains actual browser result JSON and
desktop/mobile screenshots; these generated artifacts remain ignored. The
matching desktop, mobile and mobile-detail screenshots were visually inspected.
The mobile screenshot waits until the existing sidebar transition has finished.

Verification covers headless Chrome at selected desktop/mobile sizes, not every
browser engine or assistive technology. The underlying matching/extraction
limitations and heuristic thresholds remain; a functional UI is not engineering
approval or an accuracy certification. Large runs remain synchronous and bounded;
the existing registry still loads material pages into browser memory. Matching
lists use server pagination. Authentication, approvals, merging and unified codes
remain outside this change.
