# Day 4: human review, unified registry and exports

This is a local synthetic-data prototype for SIH26099. Reviewer names are demo
attribution, not authenticated identities. Its MAT codes are a proposed local
format, not an officially adopted CPSE coding standard. No deployment was added.

## How it works

Day 1 stores the original upload. Day 2 stores a separate interpretation of it.
Day 3 stores matching snapshots and explanations. Day 4 adds a human decision
ledger and a separate unified registry. Approving a candidate creates mappings;
it never merges, deletes or rewrites imported material rows.

A decision uses `BEGIN IMMEDIATE` to serialize SQLite writers. Inside that
transaction the service checks the candidate, current material fingerprint,
normalization version/output and technical compatibility. It allocates a code,
records the decision, inserts mappings and appends the audit event together.
Any exception rolls everything back, including the sequence increment.

## Files and important functions

| File | Responsibility |
| --- | --- |
| `backend/review_models.py` | Validates `DecisionRequest`, `TechnicalEvidence` and individual `VerifiedAttribute` inputs. Rejects unknown fields, blank attribution, duplicate evidence bundles, invalid IDs and future/naive verification times. |
| `backend/governance_api.py` | Registers the seven Day 4 routes. `perform` translates business errors, missing resources and write contention into safe HTTP responses. |
| `backend/services/review_identity.py` | `pair_revision` hashes exact source/normalization snapshots and rule versions. `register_revision` supplies this function to SQLite. `project_reviews` overlays ledger decisions on existing matching responses. |
| `backend/services/governance.py` | `decide` owns the approval transaction. `current_material` validates current normalization. `effective_material` overlays supplied evidence in memory. `verified_evidence` checks its traceability. `check_pair` rejects conflicts/unknowns. `generic_validation` checks explicitly verified generic schemas. `allocate_group` reserves a persistent category sequence. `insert_mappings` publishes source membership. `source_fingerprint` and `material_revision` detect changed records. `decision_view` decodes persisted JSON. |
| `backend/services/governance_queries.py` | `list_approvals`, `list_unified`, `unified_detail` and `audit_log` return persisted records. `decode_group` decodes canonical JSON. `analytics` counts actual records, pairs and events. |
| `backend/services/exports.py` | `export_rows` takes a bounded database snapshot; `safe_csv` neutralizes spreadsheet formulas; `build_export` produces CSV/XLSX with Pandas/openpyxl. |
| `backend/migrations.py` | `migrate_governance` creates the additive tables, indexes, immutable-history triggers and revision-scoped review view. |
| `tests/test_governance.py` | Isolated Day 4 API, persistence, technical safety, concurrency, rollback, analytics and export checks. |

`backend/database.py` calls the new migration at startup. `backend/main.py`
registers the router and limits decision request bodies to 64 KiB.
`matching_service.py` projects review state into matching lists/details.
`specification_validation.py` accepts an optional evidence validator; its default
Day 3 behavior and technical rules remain unchanged.

## Database tables

| Table/view | Stored fields and meaning |
| --- | --- |
| `code_sequences` | `category_code` is the prefix key; `next_value` persists the next unused number. |
| `unified_materials` | ID, unique `unified_code`, category prefix/category, seed-derived `canonical_description`, JSON `canonical_specifications` and `canonical_provenance`, seed source ID, matching/normalization versions, creator and UTC creation time. Canonical text is a sourced seed description, not newly generated technical content. |
| `approval_decisions` | Candidate/source IDs, `revision_key`, action, reviewer/reason, unique idempotency key, request hash, JSON technical evidence and validation snapshot, nullable group ID and UTC time. Validation includes governance version and all group member revisions. |
| `source_material_mappings` | Source `material_id` is the primary key, enforcing one group per source. Stores group/decision foreign keys, original-source fingerprint, JSON original and approved interpretation snapshots, supplied evidence and UTC time. |
| `audit_events` | One immutable event per decision: candidate/source IDs, reviewer/action/reason, JSON payload describing group and newly mapped IDs, UTC time. |
| `candidate_reviews` | Computes the latest decision for a source pair's exact revision, defaulting to `pending`. It preserves Day 3's original pending-only column and requires the registered `pair_revision` SQLite function when queried outside the application. |

Foreign keys are enabled on every application connection. Committed decisions,
audit events, mappings and masters reject UPDATE/DELETE through triggers. Direct
database administrators can remove triggers; this is not a tamper-proof ledger.
The migration is repeatable and leaves every existing Day 1–3 row intact.

## Business rules

- Initial state is `pending`. Decisions can be `approved`, `rejected` or `deferred`.
  A rejected/deferred revision may be reviewed again. Approved mappings cannot be
  revoked through this API; unmapping/revocation is a separate unimplemented workflow.
- Only the latest completed, current matching run may receive a new approval.
  Source changes or normalization/rule changes require fresh processing/matching.
  Rejection/deferral of historical candidates records history without mapping them.
- A supplied idempotency key identifies one exact request. Identical retries return
  the stored receipt without creating another event; reuse with different input is
  HTTP 409. Replay of a historical approved receipt does not create a new approval.
  Another key records another review event, while existing mappings/codes remain unique.
- Identical matching reruns retain decisions for identical snapshots/rule versions.
  Reprocessing normalization changes the revision and requires a fresh review.
  Old decisions, evidence and mappings remain available. Group details mark current
  changes with `needs_revalidation`; a successful new review revalidates all members.
- Known specification-conflict candidates cannot be approved. SS304/SS316,
  SCH40/SCH80, pressure designations, dimensions, bearing suffixes and incompatible
  units retain the existing technical protections regardless of text similarity.
- Missing/ambiguous critical facts need independently verified evidence. The
  verifier must differ from the reviewer; supplied values must appear literally
  in their source quotes. Units and specification meanings must be compatible.
  Existing unambiguous technical values cannot be overridden by supplied evidence.
  Nominal sizes require NPS/DN designation meaning; pressure classes require an
  explicit PN/ASME rating designation, never a measured pressure. Equal bare
  numbers or resolved warning flags alone do not establish equivalence.
- An evidence reference is an attestation supplied by a caller. The server does
  not fetch a certificate, authenticate its author, or establish that it is true.
  Software cannot turn untrusted documents into independently verified facts.
- Every pair within a proposed group is checked, including existing members
  outside the candidate pair. No transitive equivalence is assumed. Two existing
  groups cannot be automatically merged. Changed original group-member data or a
  need to replace stored evidence requires a separate reverification workflow.
- Codes use `MAT-{FST|PIP|VLV|BRG|MTR|PMP|ELC|GEN}-{six digits}`. Each prefix has an
  independent persistent sequence, up to 999999. A code itself proves no equivalence.
  Unknown categories require independently declared critical attributes for both
  records, agreed explicit category/UOM and compatible verified values before GEN
  approval. Unknown technical families are not silently treated as complete.

## API contracts

All list responses use `{items, total, limit, offset}`. Default limit is 100;
maximum is 1000; offset is zero or greater. Source/category filters are exact
matches (source is case-insensitive). UTC timestamps are ISO 8601 strings.

| Method and path | Inputs and actual output |
| --- | --- |
| `GET /api/approvals` | Optional `run_id`, `status` (pending/approved/rejected/deferred), `category`, `source`, `limit`, `offset`. Adds `run` metadata. Items are full Day 3 candidates: original/normalized left/right snapshots, component scores, classifications, matching/conflicting/missing attributes and explanations. `review_status` is effective ledger state; decided items add full `review_decision`. |
| `POST /api/approvals/{candidate_id}/decision` | JSON below. Returns `{decision, idempotent_replay}`; new events also include `created_group` and `newly_mapped_material_ids`. Decision contains IDs, revision/action, reviewer/reason, idempotency/request hashes, decoded evidence/validation, group ID and creation time. |
| `GET /api/unified-materials` | Optional `category`, `source`, pagination. Items contain all canonical master fields, `mapped_source_records` and `distinct_cpse_sources`. |
| `GET /api/unified-materials/{id}` | Master fields plus `members`, counts, `last_verified_at`, `needs_revalidation`. Members include mapping IDs, immutable `{source, approved}` snapshot, evidence, current material and revalidation flag. |
| `GET /api/audit-log` | Optional `reviewer`, `action`, `candidate_id`, pagination. Items contain persisted event columns with decoded `payload`. |
| `GET /api/analytics` | Actual SQL-derived record, group, pair and event metrics described below. |
| `GET /api/export` | Required `dataset`: materials/normalized/matches/conflicts/unified/mappings/audit. `format`: csv (default) or xlsx. Optional `run_id` only for matches/conflicts, default latest completed run. Returns a download with a UTC filename and appropriate content type. |

Example decision structure (replace the candidate ID and key for your real action;
this example is not an approval of any actual record):

```json
{
  "action": "deferred",
  "reviewer": "Demo reviewer",
  "reason": "Awaiting an independently verified technical specification",
  "idempotency_key": "unique-demo-request-0001"
}
```

Approval uses `action: "approved"`. Optional `target_unified_id` chooses an
existing target group. Optional `technical_evidence` is an array with at most one
bundle for each of the two source IDs:

```json
{
  "material_id": 1,
  "verified_by": "Independent verifier",
  "verified_at": "2026-01-01T00:00:00Z",
  "reference": "SYNTHETIC-FIXTURE-ONLY",
  "source_quote": "Synthetic independently authored specification: pitch 1.75 mm",
  "verification_reason": "Synthetic example demonstrating the contract",
  "attributes": {
    "thread_pitch": {"value": "1.75", "unit": "mm", "source_quote": "pitch 1.75 mm"}
  },
  "resolved_warnings": [],
  "critical_attributes": []
}
```

This bundle is a schema example, not evidence to use on real records. Attribute
values are strings or lists of strings; optional `system`, `meaning` and
`order: "as_written"` preserve nominal/pressure/dimension semantics. Optional
`normalized_category`/`normalized_uom` can resolve unknowns but cannot replace
known incompatible values. `resolved_warnings` must name existing warnings;
`critical_attributes` declares the verified schema required for generic categories.
Evidence limits: 20 bundles/request, 32 attributes/bundle, 32 warnings/critical
names, bounded quotes/reasons and a 64 KiB total request. See `/openapi.json` for
the exact input constraints.

Errors: 404 missing resource, 409 stale/conflicting/incomplete approval or key
reuse, 422 invalid input, 413 oversized request/export. Business errors use
`{"detail":{"message":"...", ...optional attribute details...}}`; validation
errors use FastAPI's standard list. SQLite failures return a generic message;
write contention returns 409 with same-key retry guidance, without server paths.

## Analytics and exports

`/api/analytics` contains `total_imported_source_records`, `distinct_cpse_sources`,
`normalized_source_records`, `current_rule_normalized_source_records`, nested
`matching` (run/status/staleness and classification counts), `decisions_current_run`
(pending/approved/rejected/deferred pairs), `historical_decision_events`,
`unified_material_groups`, `mapped_source_records`, `group_cpse_representation`,
`material_category_distribution` and `conflict_attribute_distribution`.
Conflict distribution counts attribute occurrences; a pair can contribute more
than one occurrence. Historical events can exceed current candidate counts.

`harmonization_coverage_pct = mapped_source_records / total_imported_source_records * 100`;
empty catalogues return null. `consolidated_group_reduction = mapped_source_records
- unified_material_groups`. These measure persisted assignments, including historical
ones needing revalidation, not current industrial certification, savings or efficiency.

Exports are bounded to 10,000 rows and 64 MiB and return a complete file or an
error, never a silently truncated subset. All rows include `exported_at`.
Matching/conflict rows include snapshot source codes/CPSEs/descriptions, algorithm
and normalization versions, run configuration and times. Mapping and audit files
retain source membership, decision and evidence provenance as JSON where structured.
XLSX includes Records and Metadata sheets with frozen headers and literal text
cells. Too-long Excel cells or unsupported control characters are rejected with
guidance to use CSV.

CSV formula-like strings are prefixed with an apostrophe; this deliberate export
escape does not change SQLite originals. XLSX preserves the exact original string
and explicitly writes it as text, disabling formula interpretation. Leading-zero
identifiers are text in XLSX and unchanged digit strings in CSV. CSV has no type
metadata: when opening it in Excel, import identifier columns as Text, or use
XLSX. Avoid re-saving an escaped export with applications that remove its protection.

## Run and verify

From the repository root in PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
# In a second terminal:
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m pytest tests/test_governance.py -v
```

Startup runs additive migrations. Try the APIs at <http://127.0.0.1:8000/docs>.
The existing website retains Day 1–3 pages and now adds the Day 4 approval, unified
registry, analytics, audit and export workflows. See [the frontend guide](DAY4_FRONTEND.md)
for their operation and browser verification.
No dependencies were added. Tests use disposable databases and browser servers.

## Day 4 audit additions

The [complete audit report](DAY4_AUDIT_REPORT.md) records **370 passing tests**,
all four browser workflows, the 202-record provenance investigation and measured
candidate-retrieval sensitivity. All live source records and other table rows
were preserved; diagnostic experiments use temporary databases.

`scripts/audit_day4_data.py` opens the live database read-only, groups actual import
provenance and exact CPSE/code payloads, hashes every table, and replays the actual
engine in disposable databases. The same 100-row sample was imported once as XLSX
and once as CSV, followed by two separate test rows. Its JSON output distinguishes
row pairs from distinct source-identity pairs; no record is silently deduplicated.
Top-k 1 and exact-payload collapse are diagnostic comparisons, not validated
production settings or live cleanup.

`matching_service.matching_stats_snapshot(connection)` now computes source
fingerprints, run metadata, classifications and facets within one read transaction.
`analytics` uses that same snapshot for its material/mapping/decision totals, so
an intervening import cannot yield a new total paired with an obsolete current-run
flag. The pinned-run export UI blocks if its run metadata becomes unavailable;
it never silently exports another run. Both changes have regression coverage.

```powershell
# Read-only live inspection; all matching experiments use disposable databases.
.\.venv\Scripts\python.exe scripts/audit_day4_data.py
# Optional explicit source and generated output:
# .\.venv\Scripts\python.exe scripts/audit_day4_data.py --db data/matriq.db --output test-results/day4-audit/provenance-and-retrieval.json
```

## Remaining limits

No authentication, authorization, enterprise document verification, CSRF/session
design, production rate limiting, tamper-proof audit storage, group merging,
revocation/unmapping, replacement of committed evidence, deployment or official
code governance is provided. Keep this demo local. Existing matching/extraction
coverage remains bounded and synthetic-only. Groups are capped at 250 members;
full pairwise revalidation has quadratic cost. Large ledgers/exports will require
production pagination/export jobs and measured query tuning.
