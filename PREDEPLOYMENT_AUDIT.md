# MATRIQ AI pre-deployment audit

**Current Free-demo support:** explicit protected ephemeral storage and atomic
first-start synthetic seeding are now implemented. Use
[FREE_TIER_DEMO.md](FREE_TIER_DEMO.md) for the complete environment table and reset
limitations, and [the current audit](RENDER_CONFIGURATION_AUDIT.md) for actual
verification. Paid disks remain necessary for durable history, not this disposable demo.

**28 November 2026 Render configuration follow-up:** see
[RENDER_CONFIGURATION_AUDIT.md](RENDER_CONFIGURATION_AUDIT.md) for all required and
optional settings, protected startup/authentication verification, synthetic data
initialization and ephemeral Free-storage limitations. This document retains
the historical audit findings below.

Date: 27 November 2026 (Asia/Calcutta). Scope: Days 1–4, before Day 5.
No deployment, cloud service creation, push, database reset or live data import
was performed.

**Subsequent targeted check:** shared server-side demo authentication, same-origin
write/export protection, request/concurrency bounds, no-store/versioned assets,
storage-aware health, a verified backup/temporary-restore command and a Linux CI
workflow are now implemented. See [DEPLOYMENT_READINESS.md](DEPLOYMENT_READINESS.md)
for current configuration, exact commands and **403 passing tests**. The
unauthenticated-API findings below describe the earlier baseline, not the current
protected mode. Actual Linux CI execution, persistent-disk/secret provisioning
and off-host backup scheduling remain external gates; nothing was deployed.

## Readiness decision

**Local functional baseline: passing. Unrestricted public production deployment:
not ready.** The application is a synthetic-data prototype with unauthenticated
demo reviewer attribution and a proposed material coding convention. Its tests
do not establish industrial accuracy or official CPSE acceptance.

A controlled Render pilot is conditional on private/authenticated access,
persistent storage, a backup/restore procedure, and successful native Linux
build/runtime verification. Authentication is not supplied by the UI design,
HTTPS, CORS policy or a reviewer-name field.

## Completed features and observed verification

| Area | Implemented behavior |
| --- | --- |
| CSV/XLSX import | UTF-8 CSV and single-sheet XLSX, required-field/row validation, original leading-zero codes, 5 MiB file and 10,000-row limits, decompressed-workbook and XML safeguards, atomic insertion; repeat imports are preserved. |
| SQLite | Foreign keys, parameterized SQL, additive idempotent migrations, transactional imports/approvals, durable category sequences, unique master codes and one mapping per source. |
| Normalization | Deterministic/idempotent transformations separated from originals; supported categories, grades, schedules, dimensional units and UOM handling. |
| Technical extraction | Category-aware explicit specifications, units, source evidence, unknown values and ambiguity warnings; no fabricated attributes. |
| Matching/conflicts | Persisted TF-IDF/RapidFuzz hybrid runs, bounded retrieval, exclusions, snapshot freshness and explainable technical comparisons. Known conflicts override textual similarity. |
| Human review | Pending/approved/rejected/deferred states, mandatory attribution/reason, backend conflict/stale/evidence checks and idempotency. Names are demo attribution, not authentication. |
| Unified registry | Persistent proposed MAT codes, original membership/provenance and all-member compatibility checks; automatic existing-group merging is blocked. |
| Analytics | Actual SQLite record/group/event counts and run-scoped pair counts, category/source/classification/decision/conflict charts and explicitly scoped coverage. |
| Export | Seven stored-data datasets in CSV/XLSX, source provenance/times, text codes, formula-injection safeguards and bounded output. |
| Audit | Persistent append-only decision events with reviewer, reason, source/candidate/group references and UTC timestamps. |
| UI | Existing navy/blue/slate/Inter design, functional Day 1–4 navigation, loading/error/empty states, responsive comparisons and safe text-node rendering. No design changes in this audit. |

Tests own disposable SQLite files and temporary browser servers. The full suite
includes two complete CSV/XLSX import→normalize→extract→match→conflict check→approve
→restart→analytics→seven-dataset export chains, plus group/concurrency/rollback,
unit interpretation, injection protection and all four browser workflows.

Initial full run: **370 passed, 0 failed in 88.90 seconds**. The post-change full
suite returned **370 passed, 0 failed, 0 skipped in 89.86 seconds**, including all
four browser workflows. No assertions were weakened,
removed, skipped or replaced with fake responses for successful workflows.
Existing explicit fault-injection scenarios remain fault tests.

Commands executed:

```powershell
.\.venv\Scripts\python.exe -m pytest -v --junitxml=test-results/predeployment/pytest.xml
$env:MATRIQ_BROWSER_ARTIFACTS = 'test-results/predeployment/browser'
.\.venv\Scripts\python.exe -m pytest -v --junitxml=test-results/predeployment/pytest-final.xml
.\.venv\Scripts\python.exe -m pip check
```

`pip check` found no broken installed requirements. Test artifacts and dependency
reports are saved under ignored `test-results/predeployment/`.

## Dependency and Linux assessment

- Local test runtime: Python **3.12.0**, SQLite **3.42.0**, Windows. No usable WSL
  distribution or Docker runtime is installed here, so no native Linux test is
  claimed.
- `requirements.txt` pins **40 distributions**, including runtime and test tools.
  It has no Windows filesystem references or mandatory Windows-only native
  dependency. No requirement version was changed in this audit.
- An isolated public-PyPI dependency dry run selected CPython 3.12 Linux x86-64
  wheels and resolved all 40 pins. NumPy, Pandas, Pydantic Core, RapidFuzz,
  scikit-learn and SciPy have matching selected manylinux wheels. The dry run did
  not install them into the existing virtual environment.
- The first restricted-network lookup could not list packages. A retry with
  normal network access succeeded. A manylinux2014-only attempt excluded modern
  NumPy wheels; allowing modern manylinux 2.27/2.28 tags resolved it. This was a
  target-tag issue, not evidence of nonexistent dependency pins.
- This is cross-platform wheel selection from a Windows host. Dependency markers
  and native execution still need verification in a clean Linux environment.
  `linux-dependencies.json` records the actual selected URLs/metadata; the host
  platform in that report is honestly `win32`.
- No vulnerability scanner or penetration test was executed. Passing dependency
  consistency and wheel resolution is not a claim of vulnerability-free software.
- Requirements include development tools such as pytest and browser-readiness
  HTTP clients. Splitting runtime/dev locks and adding hashes would improve a
  production build, but was not done merely to rewrite a working environment.

Backend Linux checks: `pathlib` handles database/static locations; filenames are
sanitized for both slash forms; Windows `msvcrt` locking is isolated behind an
`os.name` branch with POSIX `fcntl` on Linux. Assets are resolved from
`backend/main.py`'s module location, not a Windows directory. Existing tests also
verify frontend/Swagger access from a different working directory.

Portability fix: all four browser scripts previously forced the Google Chrome
channel, which is not installed by the normal Linux Chromium-only setup. They now
use bundled Chromium by default on Linux and retain installed Chrome on Windows.
`MATRIQ_BROWSER_CHANNEL` can explicitly select a channel. Assertions and the UI
were unchanged. Browser binaries belong in the CI/test environment, not the
production Python web service. See [Playwright browser installation](https://playwright.dev/docs/browsers).

Suggested clean Linux verification commands (documented, not executed here):

```sh
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm install --include=dev
npx playwright install --with-deps chromium
.venv/bin/python -m pytest -v
```

The local `scripts/node_modules` is an ignored Windows junction into Codex's
runtime. It is not shipped in Git; Linux CI must install the pinned package from
`package.json` normally. There is currently no committed npm lockfile or Linux CI
configuration. Neither Node nor Playwright is required to serve the website.

## Paths, environment and persistence

| Setting | Actual interpretation |
| --- | --- |
| `MATRIQ_DB_PATH` | Backend reads it during lifespan startup. Default is `data/matriq.db`, resolved relative to the process working directory. Use an absolute persistent-disk path in cloud configuration. |
| `.python-version` | Added `3.12` so Render selects the tested minor line rather than an unrelated platform default. Render can select its latest available patch in this minor line; that patch still needs the Linux test gate. |
| `PYTHON_VERSION` | Render-specific override, not application configuration. If used instead of the file, Render requires a full version, not just `3.12`. Do not set conflicting values. |
| `PORT` | Set by Render; read through the proposed start command, not hardcoded in Python. |
| `MATRIQ_NODE_PATH` | Test-only override for Node's executable. Not required in production. |
| `MATRIQ_BROWSER_ARTIFACTS` | Test-only artifact location; kept under ignored test-results. |
| `MATRIQ_BROWSER_CHANNEL` | Test-only channel override introduced for portability. |
| `MATRIQ_TEST_OUTPUT` | Internal browser-runner artifact directory. |

The application does not automatically load `.env` files. Render must inject its
configured environment. No application secret/authentication environment variable
currently protects the APIs. Do not put secrets in frontend JavaScript or Git.

Only `/static` serves the frontend directory. SQLite files, backups and project
secrets are not mounted as static content. Relative browser API URLs keep the
frontend/backend on one origin. No separate frontend build/root service is needed.

## Public exposure blockers and operational risks

| Priority | Finding | Required before unrestricted public use |
| --- | --- | --- |
| Blocker | All import, normalization, matching, review and export APIs are unauthenticated. Reviewer/verifier names can be chosen by any caller. | Authenticate users and authorize importer/reviewer/export roles, or keep the pilot behind a properly enforced authenticated/private gateway covering both UI and every API. |
| Blocker | Anonymous readers can retrieve catalogues, evidence, reviewer identifiers, reasons, audit history and exports. | Apply read/export permissions, data-retention policy and privacy review before real procurement data is loaded. |
| Blocker | Local SQLite is ephemeral without a mounted persistent disk. An empty replacement database would initialize successfully. | Provision persistent storage, set absolute DB path, confirm restart persistence and test database-consistent backup/restore outside the live DB. |
| High | Per-file bounds do not impose per-user quotas, aggregate storage limits or heavy-job rate limits. Repeated imports/exports/normalization can consume CPU, RAM and disk. | Rate limits, quotas, abuse protection, capacity measurements and monitoring; preserve current technical checks. |
| High | Matching/export processing is synchronous request work and can be expensive. Browser timeouts do not guarantee cancellation or completion. | Profile representative loads, limit concurrency and consider tracked background jobs before larger catalogues. Keep one local SQLite instance initially. |
| High | Backups/restore drills, disk monitoring, operational alerts and Linux CI are not implemented as production automation. | Establish these operational controls and retain independent backups. Persistent-disk presence alone is not a restore strategy. |
| Follow-up | `/api/health` is an application liveness response, not an ongoing DB-write/readiness probe. Docs/OpenAPI are public. | Add/choose storage readiness monitoring and documentation exposure policy during deployment hardening. |

Existing safeguards verified in code/tests: parameterized queries; bounded
uploads/decompression/row counts; plain-value XLSX import; transaction rollback;
safe DOM rendering; bounded exports; literal XLSX text; CSV formula escaping;
known-conflict and missing-evidence approval checks; immutable audit triggers and
idempotency. These reduce specific risks but do not substitute for access control.
The absence of permissive CORS does not stop direct API clients or cross-origin
form uploads. Cookie-based authentication would also need an appropriate CSRF/
SameSite/origin design. No blanket CORS wildcard or weaker approval rule was added.

## Recommended Render configuration — proposal only

Apply these settings only after the access/storage/Linux gates above are met.
Render documents the [FastAPI build/start pattern](https://render.com/docs/deploy-fastapi)
and [Python version selection](https://render.com/docs/python-version).

| Render setting | Recommended value for this repository |
| --- | --- |
| Service type | Python Web Service; one instance initially |
| Repository | `karthickk16/MATRIQ-AI` |
| Branch | Current `day-2-development`, after review/commit of the audit changes; do not assume `main` contains Day 4 |
| Root directory | Repository root (leave blank), so both backend and frontend are included |
| Build command | `python -m pip install -r requirements.txt` |
| Start command | `python -m uvicorn backend.main:app --host 0.0.0.0 --port $PORT --workers 1` |
| Python | `.python-version` = `3.12`; validate the selected current patch in Linux CI |
| Health check | `/api/health` for liveness, with the readiness limitation above |
| Persistent disk mount | `/var/data` on a paid disk-capable service |
| Database environment | `MATRIQ_DB_PATH=/var/data/matriq.db` |
| Logging environment | `PYTHONUNBUFFERED=1`; avoid logging credentials or uploaded sensitive data |
| Auto-deploy | Keep disabled until a reviewed commit and successful Linux/security gates |
| Node/frontend build | None for application serving; install Node/Playwright separately in CI only |

Do not use `--reload` in the cloud. The lock file and SQLite sidecars reside next
to the database, so the disk directory must be writable by the service account.
Migrations run at runtime startup, not in the build command. Disk-backed Render
services have one-instance and deploy-availability constraints; see
[Render persistent disks](https://render.com/docs/disks). Free Render services
cannot attach persistent disks and lose local files across lifecycle events;
they are unsuitable for durable SQLite records. See [Render Free services](https://render.com/docs/free).

Select memory/CPU/disk capacity using observed workloads; no production capacity
or low-cost plan sufficiency has been measured. If horizontal scaling is needed,
SQLite-on-one-disk architecture must be revisited rather than replicated into
independent divergent catalogues.

The cloud will not automatically inherit the local 202-record SQLite database,
which correctly remains ignored. Any future seed/import or database transfer
requires a separate controlled data operation. The existing 202 rows are two
imports of the same 100-row sample plus two test rows; this audit did not clean
up that preserved provenance history.

## Git and live-data status

Inspected branch: **day-2-development**. HEAD:
`875c076bc610efdfada64273f84c333618490db4` —
`Day 4: Approval workflow, unified material codes, analytics and export`.
The cached tracking comparison showed **0 ahead / 0 behind**
`origin/day-2-development`; no network fetch was performed to claim fresh remote
state. Origin uses HTTPS without embedded credentials. No files were staged,
committed or pushed by this audit.

At entry the only untracked file was a malformed-command-named, 2,006-byte Git
output artifact. It was preserved (same SHA-256) under ignored
`outputs/predeployment/git-command-output-875c076.txt`; the original filename and
preservation hash are in adjacent `preservation.json`. No local content was deleted.

The current exclusions already cover secrets, virtual environments, databases,
sidecars, backups, node_modules, caches and generated reports/screenshots. Ignore
checks passed and no tracked ignored files were found. Actual synthetic fixtures
remain tracked intentionally. No `.gitignore` rewrite was necessary.

Audit changes to review/commit: `.python-version`, the four browser verification
scripts, this report and README. Generated test/dependency files and the preserved
artifact must remain ignored. Every live table hash matched before/after, all 202
material records were preserved, SQLite integrity was `ok`, and no foreign-key
violations were found. Preservation results are in
`test-results/predeployment/live-before.json` and `live-after.json`.

## Remaining limitations

No automated test remains failing after the audit changes. Native Linux execution,
fresh Linux installation, vulnerability scanning and production load/penetration
tests remain unverified. Authentication/roles, quotas and operational recovery
are deployment blockers, not silently completed features. Existing group merging,
revocation/unmapping, replacement of committed evidence and external certificate
authentication remain outside the Day 4 prototype. Audit triggers do not protect
against a database administrator. CSV identifier typing depends on the consuming
spreadsheet application; XLSX provides explicit text cells. Matching scores are
similarity, not calibrated confidence. No financial or industrial-validity claim
is made.
