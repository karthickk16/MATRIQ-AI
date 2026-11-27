# Day 2 frontend: normalization workspace

This is the Day 2 checkpoint. Matching/conflict pages were subsequently built;
see [the Day 3 frontend guide](DAY3_FRONTEND.md) for their current behavior.

The website now includes **Data Normalization** between Material Registry and
AI Matching. The existing navy, electric blue, light slate, Inter typography,
SVG icons, cards and spacing conventions are retained. Day 1 imports still work,
and AI matching/conflict detection remain explicitly planned.

## Using the page

Start FastAPI as usual and open <http://127.0.0.1:8000/#normalization>:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

Import a catalogue first. **Run Normalization** processes only the currently
loaded pending records by default. A run takes a snapshot of their IDs and sends
bounded batches of up to 1,000 IDs to `POST /api/normalize`. Records imported in
another session after that snapshot require a later refresh/run. Previously
successful or failed rows are not silently reprocessed.

During processing, a loading state and actual completed-batch counts appear.
Run, Refresh, Import and reprocess controls are guarded against overlapping
operations in this page. There is no estimated completion percentage.

To process already attempted records, select **Reprocess all loaded records**.
The separate confirmation dialog states the actual scope. Cancel and Escape
perform no request. Confirm sends `reprocess: true`. Original descriptions,
codes, IDs and provenance remain intact.

Completion shows the backend's actual processed, successful, failed and warning
counts. Counts are summed only from valid completed responses. If a later batch
fails, earlier committed batches remain saved and the UI reports partial results.
A timeout can have an uncertain server outcome; refresh before retrying.

## Metrics and states

The dashboard retains total materials and CPSE counts from `/api/stats`, and
adds successful normalization, pending, records-with-warnings and failed counts
from `/api/normalization/stats`. The normalization page shows the same processing
metrics. Failed API reads show unavailable values rather than stale or invented
numbers. All views refresh after imports and normalization attempts.

Successful means the backend rules completed, not that every specification is
known or approved. Warning counts can overlap successful and failed totals.
The four table/filter states are mutually exclusive:

| State | Meaning |
| --- | --- |
| Raw / Pending | No normalization attempt yet. |
| Normalized | A successful result without recorded warnings. |
| Warning | A successful result with recorded review warnings. |
| Failed | A failed processing attempt, even if its warning list is nonempty. |

For example, five successful records plus one failed record can include two
records with warnings. These numbers must not be added as if they were four
disjoint counts. AI cards still say Not analyzed; no confidence scores are shown.

## Comparing source and derived data

The comparison page displays original and normalized descriptions, both UOMs,
categories, and the current processing state. Changed normalized tokens are
highlighted against literal source words. This is a simple presentation aid for
case/wording differences, not a semantic diff or matching judgment.

Search covers original and normalized descriptions as well as codes, sources,
categories and units. Both comparisons and the registry have state filtering and
pagination. Original long descriptions remain text and use bounded scroll areas.
Source data is never replaced by what is displayed in the normalized column.

## Attribute drawer and accessibility

Processed registry records have a **View Attributes** action. Failed records can
also be inspected; pending rows have no pretend attributes and their action is
disabled. The drawer fetches `/api/materials/{id}/attributes` only when opened.

It displays original code/CPSE/description, normalized description/category/UOM,
processing status, last attempt timestamp, rule version, category-specific
attributes, units, qualifiers, source evidence and warnings. Missing supported
attributes explicitly say Unknown. Ambiguous attributes have no selected value;
the source candidates and their evidence remain visible.

The drawer and confirmation use native modal dialogs with labelled headings,
focus containment, Escape handling and focus restoration. The drawer has a
sticky close button, independent scrolling and a full-width mobile layout.
Late responses and delayed close events cannot overwrite a newly opened drawer.
The closed mobile sidebar is inert to avoid offscreen keyboard focus.

Imported descriptions, codes, CPSEs, categories, warnings, evidence, candidates,
filenames and error text are rendered with text nodes/`textContent` or safe DOM
properties. Uploaded markup is not interpreted as page markup. No frontend
normalization engine invents results; processing and extraction stay in Python.

## API integration and files

- `frontend/index.html`: added navigation, normalization metrics/page, comparison
  controls, state filter, confirmation dialog and attribute drawer structure.
- `frontend/style.css`: new components use the existing color/font variables;
  mobile comparisons stack vertically and tables scroll inside their containers.
- `frontend/app.js`: loads real metrics/summaries, performs guarded batch runs,
  renders comparisons, filters/searches normalized data, and loads drawer evidence.
- `backend/database.py` and `backend/main.py`: add optional
  `include_normalization=true` to the existing paginated materials route. The
  default nine-field response remains unchanged. Summaries add normalized text,
  category, UOM, status, warnings, timestamp and version, but omit large evidence
  objects. This avoids a per-record request for every registry row.
- `scripts/verify_normalization_frontend.mjs`: adds a real browser workflow with
  synthetic fixtures, genuine successful/failed processing, fault injection,
  keyboard/mobile checks and screenshots.
- `scripts/run_frontend_tests.py`: selects the new checker with `--normalization`;
  every run still owns a fresh temporary SQLite database and local server.
- `tests/test_normalization_frontend.py`: runs that browser workflow under pytest.
  An API regression also verifies the optional summary/default-contract behavior.

No dependency was added. The existing Node.js/Playwright/Chrome browser-test
prerequisites still apply. The frontend requires no JavaScript build step.

## Executed verification

Final command:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

**159 passed in 27.80 seconds: 0 failed, 0 skipped, 0 warnings.** This includes all
157 existing tests unchanged, one optional-summary API test, and the new browser
test. The browser workflows comprise the existing 13 checks and 12 new checks.
Python compilation, Node syntax checks and `pip check` also passed.

The 12 new checks cover navigation/empty states, preserved imports, real pending
processing and concurrency guards, before/after display, state filters/search,
accessible attributes and ambiguity, safe markup rendering, confirmed/cancelled
reprocessing, API failure and recovery, 390px layouts, more than 1,000 pending
records across two real batches, and no uncaught browser JavaScript errors.

The small fixture deliberately includes one overlong description. It is
successfully imported but genuinely fails normalization under the existing
100,000-character processing limit. This validates the Failed counter and state;
it is not an unresolved application error. A separate HTTP 500 is deliberately
injected to verify visible error feedback and a later successful retry.

The initial new browser check exposed a keyboard focus-containment problem,
which was fixed. A test selector was also corrected to include a heading's
Ambiguous badge in its accessible name; the candidate-value assertions remain.
Expected server failure traces can appear in direct CLI output (PowerShell may
format stderr as NativeCommandError); the passing pytest result captures the
actual process status and keeps expected fixture logs separate from failures.

Final artifacts, ignored by Git, are under `test-results/frontend-day2/`:
`pytest.txt`, `normalization-browser-results.json`, desktop/mobile normalization
screenshots, and a mobile attribute-drawer screenshot. These views were visually
reviewed after layout transitions settled. Tests never import into the user's
application database.

Remaining limits: desktop Chrome and a mobile viewport were verified, not every
browser, physical device or assistive technology. Registry filtering still loads
the full lightweight catalogue into browser memory. Run locks are local to one
page; the backend transaction rules handle concurrent clients. Token highlighting
does not establish technical equivalence. The existing normalization and local
deployment limitations still apply. No Day 3 functionality is implemented.
