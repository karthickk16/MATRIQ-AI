# MATRIQ AI — Days 1–4

**Render Free protected synthetic demo (28 November 2026):** use the
[single complete environment configuration](FREE_TIER_DEMO.md).
Explicit `MATRIQ_EPHEMERAL_DEMO=true` confines SQLite to temporary storage and
atomically seeds the existing 100-row synthetic CSV only in a fresh database.
The site warns that cloud data can reset. Authentication and validation remain
enabled; safe startup logs contain password lengths and flags, never credentials.
Without the opt-in, existing database behavior and local data are preserved.
Current regression result: **448 passed, 0 failed in 246.87 seconds**, including
six real-browser workflows. The generated-secret Render-style probe seeded and
normalized 100 records and retained exactly 100 after restart; all live table
hashes remained unchanged (202 materials). See the
[current audit](RENDER_CONFIGURATION_AUDIT.md) for measured results and limitations.

Previous Render configuration audit:
Verification: **424 passed, 0 failed in 196.16 seconds**, including five browser
workflows and 21 new configuration tests. Generated-secret startup/authentication,
100-row synthetic import/normalization and same-file restart persistence passed
with an isolated temporary database. Live table hashes remained unchanged.
Protected mode requires the synthetic acknowledgment, a valid secret and origin,
an explicit writable absolute database path, and valid request limits. Startup
creates schema only unless explicit ephemeral-demo seeding is enabled. Free
storage is disposable; persistent history requires a mounted paid disk. No deployment was performed.

Previous targeted deployment-readiness check: **403 tests passed, 0 failed in 180.47
seconds**, including all five browser workflows. See
[the current readiness report](DEPLOYMENT_READINESS.md) for exact protected-demo
and Render commands. Server-side demo login now protects public UI/APIs, writes
and exports have origin/request limits, and local development is loopback-only.
Render fails closed if credentials, synthetic acknowledgment or an absolute DB
path are missing outside explicit ephemeral mode. **Use protected settings and a
passing Linux CI run.** A disposable Free demonstration is explicitly supported;
durable history requires persistent storage. No deployment was performed; live records are unchanged.

The five Day 4 pages are functional. If an old tab still shows Planned labels,
open the Uvicorn URL and press Ctrl+Shift+R. JS/CSS URLs are versioned and responses
now use no-store. A fresh browser verified the local Approval Queue, Unified
Materials, Analytics & Reports, Audit History and Export Center without errors.

The [earlier pre-deployment audit](PREDEPLOYMENT_AUDIT.md) records the baseline;
the linked current report distinguishes completed protections from remaining
native-Linux and operational gates. `.env.example` documents settings; the app
does not automatically load `.env` files. Reviewer identities are still demo
attribution, and all public demonstration data must be synthetic.

Day 4 adds persistent human review, transactionally generated unified codes,
database-driven analytics and safe CSV/XLSX exports. See the
[Day 4 architecture and API guide](DAY4_IMPLEMENTATION_GUIDE.md) and
[completion report](DAY4_COMPLETION_REPORT.md). All source records are preserved.
The website now includes Approval Queue, Unified Materials, Analytics & Reports,
Audit History and Export Center. See [the Day 4 frontend guide](DAY4_FRONTEND.md).
Day 4 audit result: **370 tests passed, 0 failed in 87.14 seconds**, including all
four browser workflows. See [the complete Day 4 audit](DAY4_AUDIT_REPORT.md).
The live 202 records are two imports of the same 100-row sample plus a two-row
test upload. Repeat uploads and broad top-k retrieval inflate row-pair conflict
counts; source records and critical conflict protections were preserved.
Try the APIs at <http://127.0.0.1:8000/docs>.
Reviewer names and evidence references
are demo attestations, not authenticated identities or verified certificates.

Historical Day 3 audit rerun: **303 tests passed in 52.08 seconds**, including all
three browser workflows. Evaluation inputs, code, split and metrics reproduced
the previous audit. See [the audit report](DAY3_AUDIT_REPORT.md) for current
verification artifacts, limitations and the unchanged synthetic-only findings.

The [complete Day 3 audit](DAY3_AUDIT_REPORT.md),
[measured synthetic evaluation](DAY3_EVALUATION_REPORT.md) and
[implementation guide](DAY3_IMPLEMENTATION_GUIDE.md) document the current
architecture, test results and limitations. The evaluator reports retrieval
separately from duplicate recommendations and never treats unlabelled pairs as
negative examples. Its group-disjoint split is retrospective: these small
authored fixtures were already seen during development, so there is no claim of
blind held-out or real-world industrial accuracy.

```powershell
# Uses only disposable databases; saves measured JSON and a Markdown report.
.\.venv\Scripts\python.exe scripts/evaluate_matching.py
# Optional validated configuration and explicit deterministic split seed:
# .\.venv\Scripts\python.exe scripts/evaluate_matching.py --config matching-config.json --seed 26099
```

At the audited defaults, all 32 labelled pairs were retrieved. On that labelled
subset, duplicate recommendations had TP=3, FP=0, FN=13: precision 100% from only
3 labelled recommendations, recall 18.75%, F1 0.315789. Twelve equivalent pairs
required manual review; one fell below the text threshold. All 16 authored
conflicts were detected. Three additional duplicate recommendations are
unlabelled, so overall recommendation precision is unknown. These measurements
describe synthetic fixtures, not deployment accuracy. See the reports for
group-split results, actual configuration, processing times and uncertainty.

Day 3 now provides a persisted, explainable hybrid matching backend. It combines
TF-IDF cosine and RapidFuzz token-sort similarity with source-backed technical
validation. Known conflicts override text similarity; missing or ambiguous
critical specifications require review. Scores are similarity, not confidence.
See [the Day 3 architecture/API guide](DAY3_MATCHING.md) and
[backend completion report](DAY3_COMPLETION_REPORT.md). The website now also has
functional AI Matching and Conflict Detection pages; see
[the frontend guide and verification](DAY3_FRONTEND.md). Dashboard counts use
actual completed-run results and explicitly identify stale snapshots. The backend
is also available through Swagger and these APIs:

| Method | Day 3 endpoint | Result |
| --- | --- | --- |
| POST | `/api/matching/run` | Persist a normalized-record snapshot run; optional weights, thresholds, top-k and limits. |
| GET | `/api/matching/stats` | Actual stored counts, run status, configuration, exclusions and staleness. |
| GET | `/api/matches` | Paginated candidates with classification, category, source and run filters. |
| GET | `/api/matches/{id}` | Score breakdown, original/normalized snapshots, technical evidence and explanation. |
| GET | `/api/conflicts` | Paginated specification conflicts with category/source/run filters. |

Default score: `0.50 * cosine_similarity + 0.50 * rapidfuzz_similarity`, both on
a 0–100 scale; thresholds are 85 (high) and 65 (general candidate). Candidate
retrieval unions bounded sparse cosine and fuzzy top-k neighbours, across sources
by default. A cross-process lock prevents overlapping runs, candidates publish
atomically, and fingerprints mark historical results stale after material changes.
No original material is merged/deleted. Day 4 adds explicit approval and separate
source mappings; matching itself never approves or generates unified codes.

```powershell
# After importing and normalizing records; these POST requests persist results.
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/matching/run
Invoke-RestMethod http://127.0.0.1:8000/api/matching/stats
# Disposable synthetic evaluation, independent of the application database:
.\.venv\Scripts\python.exe scripts/evaluate_matching.py
```

Day 2 now adds deterministic normalization and source-backed technical attribute
extraction. See [the Day 2 implementation guide](DAY2_NORMALIZATION.md) and
[final audit report](DAY2_AUDIT_REPORT.md). The Day 1 notes below describe
the preserved original import/dashboard functionality.

A small FastAPI and SQLite backend for SIH26099. It imports material catalogues
and normalizes them. Day 3 matching/conflict results use the dedicated APIs above;
legacy Day 1 AI statistics remain JSON `null` for compatibility.

## Run in VS Code (PowerShell)

Run these commands from the project root. If `.venv` already exists, skip its creation.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

Open <http://127.0.0.1:8000> for the dashboard, or
<http://127.0.0.1:8000/docs> to try the APIs interactively. Stop with Ctrl+C.
SQLite is included with Python; no separate database server is needed.

The default database is `data/matriq.db`, relative to your working directory.
FastAPI's lifespan hook creates its directory and table at startup.
To use another file, set this **before** starting Uvicorn:

```powershell
$env:MATRIQ_DB_PATH = "C:\path\to\matriq.db"
```

Use a file path, not SQLite's special `:memory:` name. Database files, Python caches,
virtual environments, and local secrets are ignored by Git.

## APIs

| Method | Path | Result |
| --- | --- | --- |
| GET | `/` | Responsive HTML dashboard (health JSON remains at `/api/health`). |
| GET | `/api/health` | `{"status":"ok"}` |
| GET | `/api/materials?limit=100&offset=0` | Array of materials, ordered by ID. Limit: 1–1,000; offset: zero or greater. |
| GET | `/api/stats` | SQLite counts: `total_materials`, `total_cpses`, `by_category`, plus `ai_matches: null`, `conflicts: null`. |
| POST | `/api/import` | Multipart field named `file`; returns HTTP 201 with `imported_count`, `source_filename`, `imported_at`. |

Example upload (PowerShell uses `curl.exe` to avoid its `curl` alias):

```powershell
curl.exe -F "file=@materials.csv" http://127.0.0.1:8000/api/import
```

Example UTF-8 CSV:

```csv
source_cpse,source_material_code,description,category,uom
CPSE A,000123,Steel hex bolt,Hardware,ea
CPSE B,000045," Washer, stainless steel ",Hardware,ea
```

## Day 2 architecture and APIs

The browser sends requests to FastAPI on the same server. SQLite keeps each
original imported record and its provenance unchanged. At startup,
`backend/migrations.py` adds any missing normalization columns in a transaction;
it preserves existing rows, indexes and IDs. No material is merged or deleted.

`normalization.py` prepares canonical text and tracks original character offsets.
`units.py` parses explicit numbers and units using Decimal/Fraction.
`attributes.py` applies category-specific regex rules and attaches original source
evidence to each extracted candidate. `normalization_service.py` combines these
steps, saves derived values, and counts persisted states. The frontend uses those
actual results for dashboard cards, comparisons and the attribute drawer.

| Method | Day 2 endpoint | Behavior |
| --- | --- | --- |
| POST | `/api/normalize` | Process pending records; optional JSON `reprocess`, `material_ids`, `limit`. Default batch 1,000, maximum 10,000. Explicit ID lists allow at most 1,000 IDs. Returns processed, successful, failed and warning counts. |
| GET | `/api/normalization/stats` | Actual total, pending, successful, failed, records with warnings, warning count and outdated-version count. |
| GET | `/api/materials/{material_id}/attributes` | Original record, canonical values, extracted candidates with units/evidence, warnings, version and timestamp. |
| GET | `/api/materials?include_normalization=true` | Opt into lightweight derived summaries. The default Day 1 nine-field response stays unchanged. |

Derived fields are `normalized_description`, `normalized_category`,
`normalized_uom`, `extracted_attributes` (JSON), `normalization_status`,
`normalization_warnings` (JSON), `normalized_at` and `normalization_version`.
Repeated pending processing is a no-op. Explicit reprocessing updates derived
fields and the operational timestamp, without inserting new material rows.
Rule version **2.0.1** includes the final audit fixes. Older results are counted
as outdated; use the UI's confirmed reprocess option to update them deliberately.

Supported families are Fasteners (including Bolts and Nuts), Pipes, Valves,
Bearings, Motors, Pumps and Electrical components. Rules normalize Unicode,
whitespace, controlled punctuation, context-specific abbreviations, recognized
category names and unambiguous UOM aliases (EA/NOS/PCS → `ea`). Unknown terms
remain available in the original and normalized description.

SS304/SS316, SCH40/SCH80 and Class 150/Class 300 stay distinct. A shared-prefix
alternative such as `SS304/316` retains both candidates with a null selected value.
DN/NPS are nominal designations, never measured diameters. Pressure classes are
designations, never converted into bar/psi. Explicit supported physical units can
be converted: length/head to mm, power to kW, voltage to V, current to A, frequency
to Hz and flow to m3/h. SI prefix case matters. Ranges, comma notation and unclear
rating roles are flagged rather than partially interpreted. Model numbers,
decimals, fractions and meaningful thread punctuation are protected. Missing
specifications stay absent/null; RPM and bearing dimensions are not inferred.

See [the rule and field guide](DAY2_NORMALIZATION.md) for individual functions,
supported attributes and unit conversions, and [the final audit](DAY2_AUDIT_REPORT.md)
for executed checks and measured results.

### Independent synthetic attribute evaluation

```powershell
.\.venv\Scripts\python.exe scripts/evaluate_attributes.py
```

This evaluates `tests/fixtures/attribute_ground_truth.json`: 40 explicitly
synthetic, manually authored cases (20 source-catalogue cases and 20 edge cases).
It checks 112 attribute expectations, 64 forbidden guesses, required warnings,
source evidence and repeatability. It never reads duplicate-pair labels, calls
AI, or modifies a database. Detailed output is saved in ignored
`test-results/day2-audit/attribute-evaluation.json`.

This fixture is a partial labelled regression benchmark, not an exhaustive
industrial accuracy measurement. Dictionaries and notation coverage are limited;
unsupported manufacturers, units, standards, ranges and shorthand may remain
unextracted. A successful processing status does not mean complete or approved
engineering specifications. Source evidence proves where text came from, not
that every semantic interpretation is correct. There are no confidence scores.
The app remains a local development prototype: authentication, production job
queues and large material-registry server-side search are outside scope. Matching
and technical conflicts are implemented separately by Day 3. Merging, approvals
and unified code generation remain unimplemented.

## Day 1 import rules

- Required, case-sensitive headers: `source_cpse`, `source_material_code`, `description`.
  Header whitespace is removed. `category` and `uom` are optional; empty values become SQL NULL.
  Other columns are accepted but not stored. Duplicate or empty headers are rejected.
- Every data row must have all required values. Descriptions and codes retain their
  original text, including surrounding spaces and leading zeros. Nothing is deduplicated.
  CSV values are never inferred as numbers or missing-value markers such as `NA`.
- CSV must be UTF-8 (a BOM is accepted), comma-separated, and properly quoted. Every
  CSV row must match its header width. Empty data rows are rejected.
- XLSX must contain exactly one worksheet, with headers on its first row. Text cells
  preserve codes exactly. Numeric cells using a simple zero format such as `00000`
  preserve that displayed padding. For all other material codes, use Excel **Text**
  cells: zeros or digits already lost by Excel cannot be reconstructed. Formula,
  error, date, and boolean cells are rejected; paste plain values first.
- Maximum file size: 5 MiB (5 × 1,024 × 1,024 bytes). Maximum: 10,000 data rows and
  100 columns. XLSX blank row positions count toward the row limit.
  The entire multipart request is capped at 5 MiB plus 64 KiB for headers/fields,
  even without a Content-Length header.
- XLSX archives are checked before loading: at most 1,000 entries and 50 MiB total
  decompressed data. Actual decompressed bytes are checked, duplicate archive entries
  and XML entity declarations are rejected, and worksheets are read in streaming mode.
- The entire file is validated before insertion. An error rejects the whole import;
  errors identify spreadsheet row numbers (up to 20 reported errors). SQL parameters
  keep user data separate from SQL instructions. One transaction commits all rows or none.
- Each stored row includes an auto-generated ID, source filename (without directories),
  UTC import timestamp, and `status="imported"`. Duplicates remain separate rows.

Invalid/empty files return 400, unsupported extensions 415, size/row limits 413,
and missing upload fields or invalid query parameters 422. Errors use FastAPI's
`{"detail": ...}` response shape. A successful import appends to existing data.
Unexpected SQLite errors return HTTP 500 with a generic JSON `detail` message;
SQL statements and database paths are not included in that API response.

## How the code fits together

- `backend/main.py` defines the APIs, bounds request bodies, initializes the database
  through lifespan, and runs blocking import work in a thread pool.
- `backend/services/importer.py` checks archive safety, reads CSV with Python's CSV
  parser and XLSX with openpyxl, validates every row, and builds a Pandas table without
  type inference. Only validated records reach the database.
- `backend/database.py` owns the schema, parameterized inserts, pagination queries,
  and statistics. Every connection closes after use; transactions handle rollback.
- `tests/test_api.py` covers API contracts, validation, persistence across app
  lifespans, real SQLite statistics, API-level rollback, frontend compatibility,
  and a real-browser integration check.
- `tests/test_backend.py` retains the original import, archive-safety, and boundary tests.

## Verification

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m compileall -q backend tests
.\.venv\Scripts\python.exe -m pip check
```

Tests cover CSV/XLSX imports, preservation, duplicates, SQL-like text, pagination,
statistics, malformed files, missing values, atomic rejection and database rollback,
file/row limits, sparse Excel columns, formulas, decompression limits, and XML entities.

Every API test sets `MATRIQ_DB_PATH` to a pytest temporary directory. The browser
runner also owns a fresh temporary SQLite file and a random loopback port; it
starts and stops its own server. Neither test path imports into `data/matriq.db`
or uses the running application server. Persistence checks reuse only their own
temporary file across two application lifespans. A trigger-induced database
failure verifies that even a partially executed import rolls back completely.

The full suite includes the browser check automatically. For a fresh test
installation, install Node.js 20+ and Google Chrome, then run these commands from
the project root (PowerShell):

```powershell
npm install
.\.venv\Scripts\python.exe -m pytest -v
```

`package.json` pins the Playwright test dependency. No JavaScript build step
is needed to run the application. If Node is installed outside PATH, set
`MATRIQ_NODE_PATH` to the full path of `node.exe` before running pytest.
The runner also detects the bundled Codex Node runtime when available.
To run the isolated browser checks alone:

```powershell
.\.venv\Scripts\python.exe scripts/run_frontend_tests.py
```

To deliberately run only the Python/API checks:

```powershell
.\.venv\Scripts\python.exe -m pytest -v -k "not real_browser"
```

Browser checks exercise real CSV/XLSX imports, upload validation, drag-and-drop,
safe rendering of an uploaded HTML payload, search beyond the first 1,000 rows,
pagination and filters, null-category handling, planned-feature pages, mobile
navigation, connection failure/recovery, Swagger and OpenAPI. The upload payload
must appear as literal text with no inserted HTML element or executed handler.
The tests do not assert that production AI features exist.

`requirements.txt` includes `httpx2`, the installed Starlette TestClient's preferred
client, so the deprecated `httpx` fallback is not used. The older `httpx` dependency
is retained for the browser runner's HTTP readiness probes.
Browser coverage targets headless Google Chrome; other browser engines and
assistive-technology behavior are not exhaustively tested.

This is a local synthetic-data development backend. Authentication and production
deployment remain future work; matching and conflict detection are implemented.

## Frontend

`frontend/index.html` holds the markup for every page and `frontend/style.css` is
the single stylesheet for the whole app. `frontend/app.js` drives the dashboard,
import page, registry and Data Normalization page; `frontend/matching.js` adds the
Day 3 matching, conflict and comparison-drawer workflows; and
`frontend/governance.js` adds the Day 4 approval, unified-material, analytics,
audit and export pages. All three are vanilla JavaScript with no build step. See the
[Day 2 frontend guide](DAY2_FRONTEND.md) and [Day 3 frontend guide](DAY3_FRONTEND.md).
FastAPI serves the HTML at `/` and static assets at `/static/`, using absolute
filesystem paths derived from the backend module. No frontend build step is needed.

The browser calls relative `/api/…` URLs on the same server. On load or Refresh,
it checks health, reads original and normalization statistics, and retrieves all material pages in
1,000-row batches with optional normalization summaries. Search, CPSE/category
and normalization-state filters, and table pagination operate
on that complete in-browser list. After an import, it requests fresh data for
the dashboard, registry and comparisons. This is suitable for the development dataset;
larger production registries should use server-side search and filtering.

File selection and drag-and-drop send a `FormData` field named `file` to
`POST /api/import`. Client checks provide quick file feedback; backend validation
remains authoritative. Reported success counts come from the server. Imported
values are rendered using `textContent`, including descriptions and filenames.
Connection failures show errors rather than fabricated or stale metrics.

Approval Queue, Unified Materials, Analytics & Reports, Audit History and Export
Center now use the Day 4 backend APIs. Reviews require attribution, a reason and
approval confirmation; backend technical checks remain authoritative. Matching cards
show **Not analyzed** until an actual completed run exists, then display its real
candidate counts and snapshot scope, including stale status. The **Synthetic
Data Mode** label marks this development workspace; it does not verify uploaded
data provenance. Inter loads from Google Fonts when available, with local system
font fallbacks. Icons are inline SVG with no external icon dependency.

For browser verification, use `scripts/run_frontend_tests.py`, which invokes
`scripts/verify_frontend.mjs` against its own disposable server and database.
Avoid invoking the low-level JavaScript checker against any existing server:
it deliberately imports test records. Backend checks use `pytest`.

The full pytest suite also runs the new Day 2 browser workflow. To run that
workflow alone with its own temporary database:

```powershell
.\.venv\Scripts\python.exe scripts/run_frontend_tests.py --normalization
.\.venv\Scripts\python.exe scripts/run_frontend_tests.py --matching
```

## Synthetic sample data

`data/sample_materials.csv` and `data/sample_materials.xlsx` contain the same
100 synthetic records from fictional CPSE-A through CPSE-E. See
[the dataset guide](data/README.md) for deliberate variants, unit conventions,
and the separate authored ground-truth pairs. These fixtures contain no real CPSE
data and their labels are not AI predictions.

The two-row `data/test_materials.csv` is also synthetic. Machine-readable provenance
for every shipped fixture is in `data/DATASET_METADATA.json`.

See [the final Day 1 audit and completion report](DAY1_COMPLETION_REPORT.md) for
verified behavior, architecture, Git hygiene, executed checks, and remaining limits.
