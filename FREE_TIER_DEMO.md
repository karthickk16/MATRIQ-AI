# Protected synthetic demonstration on Render Free

28 November 2026. This configuration is an explicitly disposable hackathon demo,
not durable production storage. Authentication, HTTPS origin validation, request
limits, conflict protections and approval checks remain enabled. Nothing was
deployed by this implementation.

## Single complete environment configuration

Enter raw values in the correct Render service's Environment settings, not shell
commands or quoted assignments. The application does not automatically load `.env`.

| Variable | Free-demo value | Requirement / valid values |
| --- | --- | --- |
| `MATRIQ_ACCESS_MODE` | `protected` | Recommended explicitly. Allowed exactly `auto` or `protected`; default `auto`. Render always enforces protected mode. |
| `MATRIQ_SYNTHETIC_DEMO` | `true` | Required exact lowercase acknowledgment; use synthetic data only. |
| `MATRIQ_EPHEMERAL_DEMO` | `true` | Required explicit opt-in for automatic temporary storage and fresh-database seeding. Only `true` or `false` accepted; default `false`. Requires protected mode and synthetic acknowledgment. |
| `MATRIQ_DEMO_USERNAME` | `demo` | Optional; default `demo`. 1–80 ASCII letters, digits, `_`, `@`, `.`, `-`; case-sensitive. |
| `MATRIQ_DEMO_PASSWORD` | Privately generated random secret | Required: at least 24 characters, at most 512 UTF-8 bytes, no outer whitespace. No credential is supplied in this repository. |
| `MATRIQ_DB_PATH` | `/tmp/matriq-demo/matriq.db` | Optional in ephemeral mode; defaults to the system temporary directory plus `matriq-demo/matriq.db`. If set, must be absolute and resolve inside temporary storage, including symlink resolution. Never point it at the local application DB. Outside ephemeral mode, Render still requires an explicit absolute path. |
| `MATRIQ_PUBLIC_ORIGIN` | Leave unset for the standard Render URL | Optional if `RENDER_EXTERNAL_URL` is available. For a custom domain, use its exact HTTPS origin. No credentials, query, fragment or path except `/`; a valid optional port is accepted. |
| `MATRIQ_WRITE_REQUESTS_PER_MINUTE` | `20` | Optional; default 20, integer 1–120; per process. |
| `MATRIQ_EXPORTS_PER_MINUTE` | `20` | Optional; default 20, integer 1–120; per process. |
| `PYTHONUNBUFFERED` | `1` | Optional immediate Python logging. |
| `OPENBLAS_NUM_THREADS` | `1` | Recommended on the low-resource demo instance; bounds NumPy/OpenBLAS native workers. |
| `OMP_NUM_THREADS` | `1` | Recommended; bounds OpenMP numerical workers. Does not change security or matching thresholds. |
| `PYTHON_VERSION` | Leave unset | Tracked `.python-version` selects Python 3.12. If overriding on Render, use a supported fully qualified version. |
| `PORT` | Render supplied | Use `$PORT` in the start command; do not hardcode. |
| `FORWARDED_ALLOW_IPS` | Render Python default `*` | Uvicorn setting; use only behind trusted Render ingress with proxy headers enabled. Other hosts must specify their trusted proxies. |
| `WEB_CONCURRENCY` | No override needed | The explicit start command fixes one worker; demo quotas are process-local. |
| `RENDER` | Automatically supplied | Do not override. Any nonempty value activates Render validation. |
| `RENDER_SERVICE_ID` | Automatically supplied | Do not override. Any nonempty value also activates Render validation. |
| `RENDER_EXTERNAL_URL` | Automatically supplied | HTTPS public-origin fallback. |
| `RENDER_GIT_COMMIT` | Automatically supplied | Diagnostic deployed SHA only; not required for startup. |

No `DATABASE_URL`, AI API key, or separate seed switch is needed. Test-only
`MATRIQ_NODE_PATH`, `MATRIQ_BROWSER_CHANNEL`, `MATRIQ_BROWSER_ARTIFACTS`,
`MATRIQ_TEST_OUTPUT`, `MATRIQ_TEST_USER`, and `MATRIQ_TEST_PASSWORD` are not Render
service settings. Keep generated browser artifacts and local credentials ignored.

Generate a secret privately on your computer:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Paste only its output into the password value; never share it in logs/chat or
commit it. Changing the service environment requires saving and a new deployment.
Invalid credentials continue to stop startup; ephemeral mode does not relax them.

## Service commands

Select Python, repository root, Free instance, and health path `/api/health`.

Build:

```sh
python -m pip install -r requirements.txt
```

Start:

```sh
python -m uvicorn backend.main:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers
```

Safe startup diagnostics are automatic, before access validation and storage.
They report variable presence, password character and UTF-8 byte counts, outer
whitespace, failed password rules and a validated commit SHA. They never log raw
environment values, password hashes or the password. The optional
`python scripts/check_render_configuration.py` command uses the same diagnostic.
Defaults/fallbacks mean an optional variable can be absent and still be valid.

## Fresh initialization and data preservation

`MATRIQ_EPHEMERAL_DEMO=true` changes storage selection and enables first-start
seeding from the shipped `data/sample_materials.csv`. The metadata must explicitly
declare that fixture synthetic and its row count must agree. The importer
validates the full catalogue; original codes/descriptions/provenance are retained.

The schema check, migrations and seed insert share a `BEGIN IMMEDIATE`
transaction. Only a database with no user tables is considered fresh. A restart
or concurrent startup cannot append another catalogue. Existing databases,
including an empty but initialized material registry, are not seeded or reset.
Fixture failure rolls back schema and inserts, so a corrected fixture can retry.
The default local `data/matriq.db` remains unchanged when the opt-in is absent;
an ephemeral path cannot target it outside temporary storage. No cleanup task
deletes a prior DB. The complete environment must validate before storage opens.

Fresh ephemeral startup has 100 raw synthetic records. Do not import the same
sample again unless repeated-source analysis is intentional. Normalize, run
matching, then review candidates; technical safeguards still decide eligibility.
Synthetic sample labels do not establish industrial accuracy or engineering approval.

An authenticated `/api/runtime` response reports `ephemeral_storage`,
`data_may_reset`, and a notice. The dashboard displays that notice across all
pages, including mobile. The public health response stays `{"status":"ok"}`
and checks SQLite availability without leaking paths or settings.

Render Free has no persistent disks, and local file changes are lost on restart,
redeploy or inactivity spin-down. The next fresh instance seeds the catalogue
again; uploads, normalization, matches, approvals, unified mappings and audit
history can reset. Same-file local restart tests are not a cloud durability claim.
See [Render Free storage limitations](https://render.com/docs/free).

For durable SQLite instead: disable the opt-in (`false`), provision a paid disk,
set an absolute DB path on its mount and arrange backups. There is no automatic
transfer of local or previous temporary data. Never delete an existing DB to fix
configuration. A durable-storage requirement cannot be met by this Free mode.

## Implementation and verification

`backend/runtime.py` validates the opt-in, confines paths and constructs safe
diagnostics. `backend/access.py` retains password/origin/quota validation and
requires protection for ephemeral storage. `backend/database.py` performs atomic
first-start seeding; `backend/services/demo_seed.py` verifies synthetic metadata
and parses the fixture. `backend/main.py` logs safe metadata and exposes the
authenticated runtime notice. Existing frontend files render the notice using
`textContent`. Existing authentication and Day 1–4 routes remain in place.

Reproduce the exact protected Render environment with generated temporary
credentials and isolated storage (Windows uses its corresponding temp path):

```powershell
.\.venv\Scripts\python.exe scripts/verify_render_startup.py --ephemeral
.\.venv\Scripts\python.exe -m pytest -v
```

The real HTTP probe simulates trusted HTTPS proxy headers on loopback; it is not
a native Linux execution, actual TLS termination or deployed Render verification.
Linux/Render capacity and ingress remain deployment-time checks. Native CI is
provided in `.github/workflows/verify.yml`; this work does not trigger a deployment.

Measured regression results and remaining limitations are recorded in
[RENDER_CONFIGURATION_AUDIT.md](RENDER_CONFIGURATION_AUDIT.md).
