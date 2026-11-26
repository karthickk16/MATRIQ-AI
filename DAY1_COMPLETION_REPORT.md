# MATRIQ AI Day 1: final audit and completion report

Audit date: 26 November 2026 (Asia/Calcutta).

**Result: Day 1 is complete for local development and demonstration.** The
implemented scope is material import, storage, dashboard counts, and registry
exploration. This is not a production security certification. No Day 2 feature
was implemented during this audit.

## Actual verification results

| Check | Observed result |
| --- | --- |
| `.venv\Scripts\python.exe -m pytest -v` | 77 passed in 15.74 seconds; 0 failed, 0 skipped, 0 warnings |
| Browser checks within pytest | 13 checks passed in headless Chrome against a temporary database |
| `python -m pip check` in `.venv` | No broken requirements found |
| Python compilation | Backend, tests, and both Python scripts passed |
| Node syntax checks | `frontend/app.js` and `scripts/verify_frontend.mjs` passed |
| Pandas CSV/XLSX comparison | 100 rows in each; all five columns and values identical |
| Fixture validation | Both sample formats and the two-row CSV accepted without database writes |
| SQLite `PRAGMA quick_check` | `ok` for the existing application database, opened read-only |
| Existing database contents | `data/matriq.db`: 0 materials, 0 CPSE sources at audit time |
| Database preservation | All 3 pre-existing database files remained byte-for-byte unchanged |
| Git staging | Empty before the audit; nothing required unstaging |
| Git tracked paths | 23 initially tracked files; no generated or sensitive paths found |
| Ignore-rule probes | 19 generated/sensitive example paths ignored; intended fixtures remain trackable |
| Common credential-pattern scan | No matches in 22 tracked text files; fixture XLSX inspected as tabular data |

The full case-by-case pytest output is saved locally in
`test-results/final-audit/pytest.txt`. Dataset/database checks and Git checks are
recorded beside it as JSON. That entire results directory is ignored by Git.
No fixture records were inserted into the actual application database by the audit.

## Implemented architecture, in plain English

The browser displays `frontend/index.html`; `style.css` controls its appearance,
and `app.js` handles navigation, uploads, search, filters, and pagination. These
are ordinary HTML, CSS and JavaScript files, so no frontend build is required.

FastAPI in `backend/main.py` serves the page at `/`, serves its assets at
`/static/`, and receives the browser's relative `/api/…` requests on the same
server. Swagger is available at `/docs`, with its schema at `/openapi.json`.
`GET /api/health` returns the backend's basic running status.

When a user uploads a catalogue, the browser sends it in a multipart form field
named `file`. The backend bounds the request and passes the file to
`backend/services/importer.py`. That service checks the format, reads CSV with
Python's CSV parser or XLSX with openpyxl, validates every row, and constructs a
Pandas table without guessing numeric types for text identifiers.

Only after the entire file passes validation does `backend/database.py` insert
the records into SQLite. SQL parameters keep data separate from SQL commands.
All records are inserted in one transaction: either every new row is saved, or
the new rows are rolled back. Duplicate materials are deliberately retained.

SQLite is a database stored in a local file, normally `data/matriq.db`.
`MATRIQ_DB_PATH` can choose a different file. FastAPI's lifespan creates the
schema on startup. Each database helper closes its connection after use.

The dashboard calls `GET /api/stats`. Material counts, distinct CPSE counts, and
category counts are calculated with SQL over the records currently in SQLite.
They are not taken from the sample CSV or hardcoded into the page. An empty
application database therefore correctly produces zero counts.

The registry calls `GET /api/materials` in batches of up to 1,000 records, then
searches, filters, and paginates the complete loaded list. After an import, the
browser fetches fresh counts and records. API failures are shown to the user.

## Import correctness and preservation

- Both CSV and XLSX imports passed the existing tests and the real-browser flow.
- CSV identifiers are never inferred as numbers: `001` and `000012` retain their
  zeros. Descriptions retain their original text and surrounding spaces.
- XLSX text codes retain their zeros. Numeric cells with a simple zero-padding
  format are supported. Excel digits or zeros already discarded before upload
  cannot be recovered; use Text cells for identifiers.
- Required fields are `source_cpse`, `source_material_code`, and `description`.
  `category` and `uom` are optional. Missing required headers and empty or
  whitespace-only required values are rejected before insertion.
- Tests confirm persistence across application lifespans and counts from actual
  SQLite rows, including rows inserted independently of the importer.
- Validation failure at the last row leaves existing records intact. A simulated
  SQLite failure during the second insert also rolls back the entire new import.

## Security, validation and error handling

Reviewed safeguards include the 5 MiB file limit, bounded multipart request,
10,000-row limit, 100-column limit, and XLSX archive inspection before parsing.
XLSX limits include 50 MiB decompressed content and 1,000 archive entries.
Encrypted archives, duplicate ZIP entries, XML entity declarations, sparse cells
outside the supported range, multiple worksheets, formulas, errors, dates and
booleans are rejected. No uploaded archive is extracted to the filesystem.

Original filenames are reduced to a basename and stored as metadata. Uploads
are not saved into the public static-assets directory. Database SQL uses
parameters, and `/static/` exposes only the frontend directory.

Imported descriptions, codes, sources, categories, filenames and error messages
are inserted into the page as text, not HTML. The browser test uploads an HTML
event-handler payload and verifies literal display, no created image element,
and no executed handler. Planned AI features show no invented scores or results.

Validation failures return useful `detail` messages with appropriate HTTP status
codes. The audit added a generic JSON response for unexpected SQLite failures,
preserving HTTP 500 while keeping SQL and database paths out of the response.
The existing rollback test was strengthened to verify that contract. Server-side
logs retain the exception for diagnosis; generated logs are ignored by Git.

## Synthetic data and authored labels

All four shipped dataset files are documented as synthetic, with no actual CPSE
or supplier provenance:

| Dataset | Records | Purpose |
| --- | ---: | --- |
| `data/sample_materials.csv` | 100 | Five fictional sources, eight material categories |
| `data/sample_materials.xlsx` | 100 | The same catalogue in Excel format |
| `data/test_materials.csv` | 2 | Minimal upload smoke test |
| `data/ground_truth_pairs.csv` | 32 | 16 authored equivalent and 16 authored conflicting pairs |

All ground-truth references resolve to existing catalogue records. Labels are
author-designed test expectations, not AI predictions. Unlisted pairs remain
unlabelled. `data/README.md` and `data/DATASET_METADATA.json` explain provenance
and unit conventions. The workbook's sheet is named `Synthetic materials`.

The frontend visibly shows Synthetic Data Mode. This identifies the demo
workspace; it does not certify the origin of arbitrary user uploads or SQLite rows.

## Git review and changes made

The staging area was empty, so **no files were unstaged or deleted**. The 23
initially tracked paths contain only source, documentation, tests, requirements,
scripts, and intended synthetic fixtures. No commit was created by this audit.

The `.gitignore` review retained exclusions for virtual environments, SQLite
files and sidecars, Python caches, node_modules and `.env` secrets. It added
exclusions for screenshot/report directories and patterns, coverage and analysis
caches, generated logs/inspection files, and common credential/key locations.
The synthetic CSV/XLSX fixtures and new provenance JSON remain trackable.

The small audit changes are: stronger ignore rules; explicit two-row fixture
documentation and dataset metadata; generic JSON SQLite error handling with a
stronger existing test; README links; and this completion report. Working
import, registry, dashboard, and schema code were otherwise retained.

## Remaining boundaries

- This is a local demo without authentication, per-user authorization, upload
  rate limiting or a production CSRF/access policy. Keep it on loopback; public
  deployment requires additional controls.
- File/decompression limits bound individual imports, but production load and
  concurrent resource-exhaustion testing were not performed.
- The registry loads all rows into the browser. Large-scale use needs
  server-side search/filtering and stronger concurrent snapshot guarantees.
- Browser coverage is headless Chrome with a mobile viewport, not every browser,
  physical device, keyboard workflow or assistive technology.
- `pip check` checks dependency compatibility; it is not a CVE audit. The
  credential-pattern scan is not an exhaustive secret/history investigation.
- Google Fonts uses a network request when available, with system-font fallback.
  Rebuilding the supplied workbook uses the documented artifact-tool authoring
  runtime; running the app and importing its existing workbook do not require it.
- AI matching, conflict detection, approvals and extended reporting remain
  planned. AI match/conflict API statistics stay null, and cards show Not analyzed.

Installation and execution commands are in README.md. The verified Day 1
foundation is ready for continued local development within these boundaries.
