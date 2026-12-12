# Render Free-demo implementation audit

28 November 2026, Asia/Calcutta. No deployment, push, credentials disclosure or
live database reset was performed. This report supersedes the earlier
schema-only/paid-storage-only configuration guidance.

The single complete environment table and exact commands are in
[FREE_TIER_DEMO.md](FREE_TIER_DEMO.md). Enable `MATRIQ_EPHEMERAL_DEMO=true` explicitly
with protected access and the synthetic acknowledgment. All password, origin,
quota and technical approval checks remain enabled. The password rule is still
24+ characters, at most 512 UTF-8 bytes, without outer whitespace; invalid values
continue to stop startup. The implementation fixes the missing explicit Free-demo
storage/seeding workflow, not that intentional security validation.

## Implemented behavior

- Safe automatic diagnostics precede validation: variable presence, password
  character/byte lengths, whitespace flag, failed rule names and deployed SHA.
  No password, password hash or arbitrary environment value is logged.
- Default ephemeral path is the system temporary directory plus
  `matriq-demo/matriq.db` (`/tmp/matriq-demo/matriq.db` on standard Render Linux).
  Explicit overrides must resolve inside temporary storage. Normal local
  `data/matriq.db` selection remains unchanged when the opt-in is absent.
- Schema creation and first seed share a serialized atomic transaction. Only a
  DB without user tables is seeded from the declared synthetic CSV. Metadata,
  expected row count and importer validation are checked before commit.
  Restarts/concurrent startup cannot add another sample. Existing initialized
  DBs, including empty registries, are never seeded or reset. Failed seeding
  rolls back and can retry after correction.
- Authenticated `/api/runtime` describes ephemeral storage without returning
  credentials/paths. A global frontend notice states that temporary cloud data,
  approvals and audit history can reset; it is visible on mobile too.
- Shared Basic authentication, origin restrictions, public storage-aware health,
  request limits and Day 1-4 functionality remain enabled.

## Executed focused checks

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_ephemeral_demo.py tests/test_configuration_diagnostics.py tests/test_access.py tests/test_render_configuration.py -q --junitxml=test-results/free-demo/focused.xml
```

**75 passed in 128.22 seconds.** This includes explicit opt-in validation,
protection/synthetic/origin/password requirements, path confinement/defaults,
first seed and original-field preservation, existing DB preservation, concurrent
startup, seed rollback/retry, safe diagnostics before failure, authenticated
runtime metadata, import/normalization/matching/approval/unification/analytics/
audit/CSV-XLSX export, same-file persistence, real HTTP proxy simulation and the
new desktop/390px mobile browser notice check. No assertions were weakened.

Full regression command:

```powershell
.\.venv\Scripts\python.exe -m pytest -v --junitxml=test-results/free-demo/pytest-final.xml
```

**448 passed, 0 failed, 0 skipped in 246.87 seconds**, including all six browser
workflows (existing Day 1-4/protected workflows plus the new ephemeral notice).
Compilation, `pip check` and `git diff --check` passed. Read-only before/after
hashes matched for every live database table; the material count remained 202.
Earlier baseline results preceded this feature and are historical only.

A standalone probe launched concurrently with the full suite initially failed
with an OpenBLAS memory-allocation error. The recommended Free configuration
now bounds `OPENBLAS_NUM_THREADS=1` and `OMP_NUM_THREADS=1`; the disposable HTTP
probe supplies these defaults before numerical imports. The subsequent sequential
probe completed successfully: health `ok`, anonymous/wrong-password reads 401,
authenticated reads/assets 200, 100 automatically seeded records, zero explicit
sample imports, 100 normalized records and 100 retained after restart. Startup
logs reported 100 seeded on first start and 0 on restart. No credential value was
printed. Native Render resource capacity remains unmeasured.

## Verification limits

The exact Render-style HTTP probe generates its secret in memory and substitutes
an isolated temporary path on Windows. It checks health, denied anonymous/wrong
login, authenticated UI/assets, automatic 100-row seeding, normalization,
preserved originals and restart without reseeding. It simulates trusted HTTPS
proxy headers on loopback, not real TLS termination or a native Linux runtime.

The browser runner owns its own temporary DB/server and generated credentials.
The new workflow test verifies 102 rows after a separate two-row authored import,
approval, two mappings, audit history and actual exports, then reopens the same
file to verify persistence. This is not a claim of durable Render Free storage.

Render Free has no persistent disk and resets filesystem changes on restart,
redeploy and spin-down. A new instance can reinitialize the synthetic catalogue;
previous uploads, decisions and mappings may be lost. Durable history requires a
paid disk and backups. See [Render Free](https://render.com/docs/free).
Actual Render deployment, native Linux execution, ingress, resource capacity and
secret provisioning remain external verification steps. Existing Linux CI was
not triggered. No production industrial validation or accuracy is claimed.

## Files

Production: new `backend/runtime.py`, `backend/services/demo_seed.py`; modified
`backend/access.py`, `backend/database.py`, `backend/main.py`, `frontend/index.html`
and `frontend/app.js`. Verification: startup/configuration utilities, isolated
browser runner, new `scripts/verify_ephemeral_frontend.mjs` and
`tests/test_ephemeral_demo.py`. Documentation: this report, `FREE_TIER_DEMO.md`,
README, deployment-readiness/predeployment notes and the secret-free `.env.example`.
Generated reports remain ignored under `test-results/free-demo/`.
