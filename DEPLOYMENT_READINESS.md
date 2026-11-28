# MATRIQ AI targeted readiness check

**28 November 2026 Free-demo implementation:** use
[FREE_TIER_DEMO.md](FREE_TIER_DEMO.md) for the single authoritative environment
table. Explicit ephemeral opt-in now supports protected Free deployment,
first-start synthetic seeding and a visible reset warning. Paid storage is
required only for durable history, not a disposable hackathon demo. See
[RENDER_CONFIGURATION_AUDIT.md](RENDER_CONFIGURATION_AUDIT.md) for verification. The results
below are the earlier targeted-readiness baseline; no deployment was performed.

Current feature regression: **448 passed, 0 failed in 246.87 seconds**, including
six browser workflows. Fresh seed/restart counts were 100/100; all live table
hashes and the 202 source records remained unchanged. The complete environment
table also bounds native numerical worker counts for the low-resource demo.

27 November 2026, Asia/Calcutta. No deployment, push, live reset or source-record
cleanup was performed. This report supersedes the historical access-control
blocker descriptions in `PREDEPLOYMENT_AUDIT.md` where noted below.

## Planned-label investigation

Before changing the frontend, direct HTTP requests to `http://127.0.0.1:8000`
returned the Day 4 script, navigation without Planned labels and the actual
governance analytics API fields. The Approval Queue, Unified Materials,
Analytics & Reports, audit and export implementations already existed. They
were retained rather than rebuilt.

After the freshness changes, served HTML, app.js and governance.js matched the
workspace bytes exactly and returned `Cache-Control: no-store`. A fresh Chrome
session visited all five Day 4 pages on the actual local server: each was visible,
the planned placeholder stayed hidden, navigation had no Planned labels, and no
uncaught browser error occurred. This check issued no imports/decisions.

The original old-tab view could not be reproduced in that fresh session, so its
cached bytes cannot be proven retrospectively. Current source, serving process
and API integration are consistent; a stale browser tab/cache or different
previous serving URL is the remaining explanation consistent with the evidence.
Do not describe this as a newly missing Day 4 implementation.

Local JS/CSS URLs now have `?v=day4-secure-1`, and all responses use no-store to
avoid mixing frontend generations. On an old tab, use Ctrl+Shift+R once and open
the actual Uvicorn URL, not a separate static-file/Live Server URL. The existing
local server was observed serving the new files and headers without killing it.
Evidence is saved in ignored `test-results/targeted-readiness/live-browser-observation.json`.

## Server-side protection implemented

`backend/access.py` protects the entire application, including static files,
Swagger, read APIs, audit and downloads. Only the GET health probe is public.

- Default `auto` mode is restricted to actual loopback transport and loopback
  Host names. Remote clients are denied even if they forge forwarded headers.
  Starlette's in-process test transport is supported; it is not a client-supplied
  network hostname. Keep local development bound to `127.0.0.1`.
- `MATRIQ_ACCESS_MODE=protected`, a configured password, or Render runtime markers
  enable protected mode. Render cannot downgrade to unrestricted/local access.
- Protected mode requires a random shared secret of at least 24 characters, an
  explicit synthetic-demo acknowledgment, a configured public origin, and HTTPS
  for nonlocal use. Render additionally requires an explicit absolute DB path.
  Invalid configuration fails before database initialization.
- HTTP Basic credentials are checked with constant-time comparisons. They are
  supplied through server environment/secrets, never JavaScript, URLs, SQLite,
  audit records or exports. A browser-native login preserves the premium UI.
- Configured Host/origin checks reject mismatch. Browser modification and export
  requests reject cross-origin/cross-site contexts. Authenticated nonbrowser CLI
  clients can omit Origin; they still need credentials.
- Protected mode defaults to 20 writes and 20 exports per minute, globally per
  process, and at most two active write/export jobs. Failed logins are limited
  per transport IP. The bucket store is bounded. Limits return 429/Retry-After.
  Auth runs before multipart/body processing. Use one worker for these demo bounds.
- Responses use no-store, nosniff, frame denial and same-origin referrer policy;
  HTTPS responses add HSTS. The server relies on ASGI's trusted scheme/transport,
  not arbitrary forwarded-header values supplied directly to the middleware.

The public health endpoint now checks the actual SQLite materials schema using
a read-only connection. Missing/unreadable storage returns a generic 503 and does
not create a substitute DB or expose its path. It is a read/schema probe, not an
ongoing guarantee of available disk capacity or write durability.

This is shared demo access, not individual enterprise authentication or roles.
Reviewer/verifier names remain demo attribution. Authorized holders can import,
review and export synthetic records; their names do not authenticate a real
engineer or certificate. HTTP Basic has browser credential caching rather than
an application logout/session UI; use a private window and close it after a demo.
Rotate the shared secret through service settings and restart to revoke access.

## Existing functionality retained and verified

The complete existing suite covers CSV/XLSX validation, normalization, technical
extraction, hybrid matching, critical conflict precedence, required evidence,
stale candidates, idempotency, concurrency, group-wide compatibility, persistent
codes, original values/provenance, analytics, audit and all seven export datasets.

The governance browser workflow was also run with real protected access enabled.
It uses temporary random credentials and an isolated synthetic database/server:
approval creates a real MAT code, compatible additions reuse its group, conflicts
are blocked, missing facts require evidence or deferral, audit/analytics update,
and all fourteen CSV/XLSX buttons download actual server files. No real secret
is saved in browser verification reports.

## Backup and recovery check

`scripts/backup_database.py` uses SQLite's backup API through a read-only source
connection, refuses to overwrite an existing output or its source, checks database
integrity and foreign keys, and restores only to a disposable DB for verification.
It has no public route and does not offer a live restore/reset operation.

Executed on the existing local database:

```powershell
.\.venv\Scripts\python.exe scripts/backup_database.py --db data/matriq.db --output backups/targeted-readiness-2026-11-27.db
```

Backup and temporary restore both verified, including 202 materials, 1,297 stored
candidates, three runs and the unchanged governance-table counts. The backup is
ignored and not served as a static file. Do not reuse that output filename: existing
backups are intentionally protected from overwrite. Backup scheduling, secure
off-host retention and a cloud operator restore drill still need operational setup.

## Linux, installation and verification

`.python-version` selects Python 3.12. Existing requirements pins remain unchanged.
The earlier public-PyPI CPython 3.12 modern-manylinux wheel-selection dry run
resolved all 40 distributions; local `pip check` passes. That is dependency
availability/consistency evidence, not native Linux execution or a CVE audit.

The backend uses portable paths and POSIX locking on Linux; frontend assets are
module-relative. SQLite is configurable through `MATRIQ_DB_PATH`. Browser scripts
use bundled Chromium on Linux, installed Chrome on Windows and an optional
`MATRIQ_BROWSER_CHANNEL` override. There is no production Node/frontend build.

`.github/workflows/verify.yml` now defines a non-deploying Ubuntu 24.04/Python
3.12/Node 22 job that installs Python dependencies and Playwright Chromium and
runs the entire suite. It has read-only repository permissions. It has not been
pushed or executed on GitHub during this task. Native Linux runtime verification
therefore remains a required external gate; WSL/Docker are unavailable locally.

Reproduce in a clean Linux CI/test environment:

```sh
python -m pip install -r requirements.txt
python -m pip check
npm install --include=dev
npx playwright install --with-deps chromium
python -m pytest -v
```

The full suite should run from a clean test shell without production demo
credentials. Protected test runners generate their own temporary settings.

## Exact local commands

Ordinary loopback development retains the existing live DB path and UI:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

To try protected access locally, use a separate synthetic database and environment
in a fresh terminal (these commands are instructions, not an executed live reset):

```powershell
$env:MATRIQ_ACCESS_MODE = 'protected'
$env:MATRIQ_SYNTHETIC_DEMO = 'true'
$env:MATRIQ_DEMO_USERNAME = 'demo'
$env:MATRIQ_DEMO_PASSWORD = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$env:MATRIQ_PUBLIC_ORIGIN = 'http://127.0.0.1:8000'
$env:MATRIQ_DB_PATH = Join-Path (Get-Location) 'data/protected-demo.db'
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Use username `demo` and the generated value in `$env:MATRIQ_DEMO_PASSWORD` in the
browser-native login. Copy/view that value locally if needed; never commit it or
paste it into the frontend. The loopback-only HTTP exception is for local tests;
public protected origins require HTTPS.

## Exact Render configuration — not deployed

After Linux CI passes, choose explicitly disposable Free storage or durable paid storage:

| Setting | Value |
| --- | --- |
| Runtime/root | Python; repository root |
| Python | `.python-version`: 3.12; validate Render's selected patch |
| Instance | Free for the bounded disposable synthetic demo; paid with disk for durable history |
| Build | `python -m pip install -r requirements.txt` |
| Start | `python -m uvicorn backend.main:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers` |
| Health | `/api/health` |
| Disk | Free opt-in uses temporary storage; paid durable mode mounts `/var/data` |
| Access mode | `MATRIQ_ACCESS_MODE=protected` |
| Synthetic acknowledgment | `MATRIQ_SYNTHETIC_DEMO=true` |
| Login identifier | `MATRIQ_DEMO_USERNAME=demo` or chosen operator ID |
| Secret | Set `MATRIQ_DEMO_PASSWORD` in Render secret/environment settings to a separately generated random value |
| Origin | `MATRIQ_PUBLIC_ORIGIN=https://YOUR-SERVICE.onrender.com`; use your exact custom domain if applicable |
| Database | Free opt-in: temporary DB; paid durable: `/var/data/matriq-demo.db`. Use the complete table in `FREE_TIER_DEMO.md`. |
| Quotas | `MATRIQ_WRITE_REQUESTS_PER_MINUTE=20`, `MATRIQ_EXPORTS_PER_MINUTE=20` (allowed range 1–120) |
| Logs | `PYTHONUNBUFFERED=1` |

Generate a secret locally with `python -c "import secrets; print(secrets.token_urlsafe(32))"`
and transfer it privately to the service's secret setting. The app does not load
`.env` files automatically; `.env.example` documents names without a real secret.

Render's Python environment provides forwarded-proxy settings; trust forwarded
headers only behind its trusted ingress. For a different host/proxy, configure
`FORWARDED_ALLOW_IPS` to the actual trusted proxy addresses, not arbitrary public
clients. See [Render environment variables](https://render.com/docs/environment-variables)
and [FastAPI proxy guidance](https://fastapi.tiangolo.com/advanced/behind-a-proxy/).
Durable SQLite requires a paid persistent disk; free ephemeral storage is not a
durable option. See [Render disks](https://render.com/docs/disks). The configured
absolute path is required by the app; confirming that it is an actual persistent
mount remains the operator's responsibility.

No local database is automatically transferred to Render. Fresh explicit
ephemeral-demo databases seed the shipped synthetic CSV once. Durable databases
still require explicit imports. Use a dedicated synthetic cloud DB, or plan a separate
authorized transfer. Do not point a public demonstration at real procurement data.
Shared access is not an invitation to load confidential material catalogues.

## Changes, results and remaining gates

Created: `backend/access.py`, `tests/test_access.py`, `scripts/backup_database.py`,
`tests/test_backup.py`, `.env.example`, `.github/workflows/verify.yml`, this report.
Modified: `backend/main.py` (startup/access/health), `frontend/index.html`
(asset versions only), protected browser-runner/test integration, README and the
historical predeployment report's status note. Existing premium styling and Day
1–4 implementation services were retained.

Development verification caught and fixed rate-bucket state leaking between new
in-process app lifespans. No existing assertion was removed or weakened. Initial
full integration: **402 passed in 198.16 seconds**. A final full run includes one
additional Render database-path configuration regression: **403 passed, 0 failed,
0 skipped in 180.47 seconds**, including all five real-browser workflows (four
existing workflows plus authenticated governance). Focused access/backend/backup run: **61 passed in
14.73 seconds**. Focused access checks after cross-site export protection: **29
passed in 14.28 seconds**. Protected standalone browser: **11 grouped checks
passed** with real writes/downloads, and no uncaught errors.

Final read-only preservation check: **every live table unchanged**, 202 materials,
SQLite integrity `ok`, no foreign-key violations. The manifest comparison is saved
in ignored `test-results/targeted-readiness/live-preservation.json`. `pip check`,
compilation and `git diff --check` also passed. No failing test remains.

The remaining gates are actual Linux CI execution, provisioning secret/origin
settings, a paid disk/off-host backups if durability is needed, and cloud restart/capacity
verification. A shared Basic secret plus in-process limits is suitable for a
bounded synthetic demonstration, not enterprise identity, roles or a distributed
rate-limiting/WAF system. Operator-managed secret rotation and synthetic-data
discipline remain necessary. No production penetration/load/CVE audit is claimed.
Group merging, revocation and external certificate authentication remain outside
Day 4. No deployment or live-source cleanup was performed.
