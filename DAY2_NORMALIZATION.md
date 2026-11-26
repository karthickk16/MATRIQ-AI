# Day 2: deterministic material normalization and technical attributes

MATRIQ AI now keeps two views of every material: the original imported record
and a separate, versioned interpretation of its description. Original text,
codes, IDs, source filename, import date and imported status are never replaced.
These are controlled Python rules, not model predictions or confidence scores.
The shipped catalogues and evaluation labels remain synthetic.

## Start and try the APIs

No new packages are required. From the project root in PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

The dashboard remains at <http://127.0.0.1:8000>. Its Data Normalization page now
provides pending processing, confirmed reprocessing and before/after comparisons;
the registry includes normalized search, state filters and an attribute drawer.
Open <http://127.0.0.1:8000/docs> to try the same normalization APIs directly.
The default Day 1 API contracts are retained. See
[the frontend guide](DAY2_FRONTEND.md) for the browser workflow and verification.

Upload a catalogue as before, then process pending rows:

```powershell
curl.exe -F "file=@data/sample_materials.csv" http://127.0.0.1:8000/api/import
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/normalize
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/normalization/stats
```

Choose an actual material ID from `/api/materials`, then view its raw and derived
fields together; ID 1 below is only an example:

```powershell
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/materials/1/attributes
```

Explicitly reprocess selected IDs after changing a rule or retrying a failed row:

```powershell
$options = @{ reprocess = $true; material_ids = @(1); limit = 1000 } | ConvertTo-Json
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/normalize -ContentType "application/json" -Body $options
```

Only select IDs that exist. No automatic import or normalization of the user's
existing data is performed by the documentation examples themselves.

## API contracts

### POST /api/normalize

An omitted body, JSON null, or `{}` processes pending rows in ascending ID order.
Optional JSON properties:

| Property | Default | Meaning |
| --- | --- | --- |
| `reprocess` | false | A strict boolean. False selects only pending rows; true allows successful, failed and pending rows. |
| `material_ids` | null | Optional unique list of 1–1,000 positive SQLite integer IDs. Unknown IDs reject the entire request with 404. |
| `limit` | 1000 | Strict integer from 1 to 10,000; maximum number of selected rows processed by this call. |

The request body is bounded at 64 KiB. Invalid fields/types or extra properties
return 422; an oversized body returns 413. IDs cannot exceed SQLite's signed
64-bit positive integer range.

The response contains actual `processed`, `successful`, `failed`, `warning_count`,
`records_with_warnings`, and `normalization_version`. `warning_count` counts unique
warning codes per processed record, summed over the batch; it does not count every
occurrence of a warning. The same warning on two records counts twice.
`records_with_warnings` counts records with at least one warning, including failed
records. `processed = successful + failed` for a committed response.

Call the pending workflow again to process the next batch until `processed` is 0.
Successful rows and failed rows are not silently retried by this default workflow.
For reprocessing more than one bounded batch, supply explicit batches of IDs;
repeated `reprocess: true` without IDs selects the lowest IDs again. Existing
`GET /api/materials?limit=1000&offset=…` supplies IDs for that selection.

Each record transformation failure is persisted as failed with the safe warning
`record_processing_failed`; other selected rows can succeed. A database failure
is different: the batch transaction rolls back, the API returns a generic JSON
500, and no uncommitted processed counts are reported.

### GET /api/normalization/stats

Returns persisted `total`, `pending`, `successful`, `failed`, `warning_count`,
`records_with_warnings`, `outdated`, and the current `normalization_version`.
Counts come from SQLite rows, not fixtures or estimated coverage.
`outdated` counts previously processed rows bearing another rule version. Such
rows require explicit reprocessing; the service does not silently change them.

### GET /api/materials/{material_id}/attributes

Returns all original fields plus the eight derived fields below. Stored JSON is
decoded into objects/lists. An unknown ID returns 404; invalid IDs return 422.
Pending rows have null `extracted_attributes`, an empty warnings list and null
derived text/timestamp/version. Failed attempts store `{}` for attributes.

Each extracted attribute has `value`, `unit`, `evidence` and `ambiguous` fields.
Some have qualifiers such as `system`, `meaning`, or dimension `order`.
Numeric values are decimal **strings**, preserving precision instead of using
binary floats. Dimensions can be an ordered list of such strings. Unknown
attributes are omitted. Ambiguous attributes have null value/unit and a
`candidates` list containing every distinct observed interpretation and evidence.

For example, the source `HEX BLT M12 X 50 mm SS 304` produces a length of `"50"`
with unit `"mm"`. Its evidence contains the exact original source substring,
`field: "description"`, and zero-based start/end offsets (end exclusive).
`normalized_text` identifies the regex match in the normalized representation.
Evidence offsets always address the original description, not the normalized one.

## Database migration and preservation

`backend/migrations.py` adds these columns using `ALTER TABLE ADD COLUMN` only:

| Column | Meaning |
| --- | --- |
| `normalized_description` | Canonical text; raw `description` remains intact. |
| `normalized_category` | A recognized category or null when unresolved. |
| `normalized_uom` | An unambiguous unit alias or null when unsupported. |
| `extracted_attributes` | JSON text containing attribute objects and evidence; null before processing. |
| `normalization_status` | pending, successful, or failed; existing and new raw rows default to pending. |
| `normalization_warnings` | JSON text containing warning codes; defaults to `[]`. |
| `normalized_at` | UTC ISO timestamp of the last processing attempt, including failed attempts. |
| `normalization_version` | Rule version used for that attempt; initially null, currently `2.0.1`. |

Startup checks column names before adding them, so running initialization again
does not duplicate fields. Schema initialization explicitly begins a SQLite
transaction with `BEGIN IMMEDIATE`; concurrent startup migrations serialize.
Rows are not copied into a replacement table. Existing indexes, IDs, originals,
provenance and duplicate rows stay intact. A SQLite backup was saved locally as
`data/day1-before-day2.db` before implementation; it is ignored by Git.

`GET /api/materials` explicitly selects its original nine fields. This preserves
the Day 1 response shape instead of inadvertently exposing eight extra columns
through its old `SELECT *`. The new attributes API exposes the derived view.
The original `status` remains imported; normalization has its own independent
status. Normalization never inserts, deletes, merges or renumbers materials.

The frontend opts into lightweight derived summaries through
`GET /api/materials?include_normalization=true`. This adds normalized text,
category, UOM, status, warnings, timestamp and version to each paginated row.
It does not include large extracted-attribute/evidence objects; the drawer loads
those on demand using the existing attributes endpoint. Without this flag,
the original nine-field response is unchanged.

## Normalization rules

- Unicode NFC, whitespace folding, uppercase canonical descriptions, and a small
  explicit mapping for typographic dashes, multiplication signs and fractions.
  Decimal points, slashes, model numbers, hyphens and thread notation are retained.
  Semicolon spacing is standardized. Unknown punctuation and abbreviations are
  retained rather than stripped or expanded speculatively.
- Category aliases recognize Bolts, Nuts, Fasteners, Pipes, Valves, Bearings,
  Motors, Pumps and Electrical components. When a source category is missing or
  unknown, a single explicit product word can supply it. Unknown source categories
  are warned about. Contradictory categories are flagged and extraction is withheld.
- Abbreviations are category-aware. For example, PE becomes PLAIN ENDS for pipes,
  but remains PE in electrical descriptions. CS expands to CARBON STEEL only in
  supported fastener/pipe contexts. DGBB, SHCS, MTR, VLV, SMLS, CBL and the other
  mappings are explicit dictionaries in `normalization.py`.
- SS 304 and SS-304 normalize to SS304; SS316, SS304L and SS316L remain distinct.
  SCH 40 becomes SCH40, while SCH40S and SCH80 remain different designations.
  PN 16 becomes PN16; CL150 becomes CLASS 150. An ASME prefix is recorded only if
  written in the source. PN and CLASS are never equated or converted to bar/psi.
- EA, EACH, NOS, PCS and PIECE become `ea`. Metre aliases become `m`; millimetres
  remain `mm`. Sets remain sets. A pack/box is not converted into individual items.
  There are no inventory quantities in the original schema to multiply or infer.
- Explicit model values following MODEL, MODEL NO or P/N are protected from
  abbreviation and unit rewriting. Standalone dimension formatting does not split
  embedded tokens such as AX12X50 or AB12M.
- Rules are deterministic and description normalization is idempotent. Repeated
  pending processing is a database no-op; explicit reprocessing yields the same
  derived content, but records a new operational timestamp.

## Supported attributes and conservative interpretations

| Family | Attributes supported from explicit text |
| --- | --- |
| Fasteners | Product type, SS/material grade, metric nominal thread diameter, explicit length, labelled pitch/P notation, conventional three-part metric thread dimensions, strength class. |
| Pipes | Pipe/material type, explicit NPS/DN nominal designation, schedule, grade/standard, separately labelled physical OD. |
| Valves | Valve type, DN/NPS nominal designation, PN or CLASS rating, material grade. |
| Bearings | Deep-groove ball-bearing type, dataset models 6205/6206 or explicitly labelled model, seal suffix 2RS/ZZ, clearance C3/CN, explicit dimension chains in source order; counts other than three are warned about. |
| Motors | Product type, power, voltage, frequency, explicit RPM/phase, poles, IE efficiency class, B3/B5 mounting, IP rating. |
| Pumps | Centrifugal/external-gear type, explicit flow/head/power, material grade/type, labelled differential pressure. |
| Electrical | Cable/circuit-breaker/contactor type, voltage/current/power/frequency, explicit model, breaker breaking capacity/curve, conductor area/core count, pole count and AC3 utilization category. |

Only written attributes are extracted. A motor's RPM is not inferred from poles
and frequency. A bearing's dimensions are not fetched from its model number.
Manufacturer-specific dimensions are stored in source order, not assigned a
guessed orientation. AC3 is a utilization category, not a model number.

Unitless `M12X50` is retained but not assumed to contain a length or pitch.
The supported bolt/screw syntax `M12 x 50 mm` expresses a length, while
`M12 x 1.75 x 50 mm` explicitly supplies metric pitch and length. Nuts do not
receive a guessed length from a two-part thread designation. Labelled PITCH or
P1.75 in a metric-thread context can supply pitch. Otherwise the field is absent
and ambiguous dimensions are warned about.

NPS 2 is a nominal designation, not a 50.8 mm actual outside diameter. DN50 is
also a designation, not a guaranteed measured diameter. Unlabelled `2IN` is kept
as an unspecified inch size with a warning; the service does not guess NPS or OD.
NPS fractions can be expressed as decimal nominal designations without any
conversion to actual diameter. ASTM A106, unqualified A106, SS304 and TP304 remain
separate source designations; no equivalence across standards is asserted.

## Units and ambiguity

`units.py` uses Decimal and Fraction for parsing. Explicit length units mm/cm/m/in
convert to mm, including pump head; power W/kW converts to kW; voltage V/kV to V;
current A/kA to A; frequency Hz/kHz to Hz; flow m3/h, L/min or L/s to m3/h; and
explicit physical pressure bar/kPa/MPa to bar. Nominal sizes and pressure classes
bypass this physical conversion layer. Additional units must be deliberately
added rather than guessed (for example GPM may mean different gallon standards).

Case-sensitive SI prefixes mA/MA, mV/MV and mW/MW are expanded to explicit
milli/mega words before uppercase conversion. `25mA` therefore differs from
`25MA`. Ambiguous spellings such as `ma` or `Mv` retain their source casing and
produce a warning, so repeated normalization cannot turn them into mega-units.
Other unit spellings are not handled by a general SI parser.
Decimal comma notation is warned about and is not silently read as a decimal
point. Supported physical fractions include 1/2 and mixed fractions such as
1 1/2; selected Unicode fractions have explicit mappings. Invalid denominators
are flagged. Nonpositive physical ratings are not accepted as known attributes.

Multiple distinct values in one attribute, such as SS304 / SS316, retain all
candidates and set the selected value to null. `230/400 V` supplies voltage
candidates with an ambiguity warning; it is not interpreted as the mathematical
fraction 0.575 V. Other slash-separated electrical ratings require review and
are not silently turned into a fractional rating. Normalized source text is
retained so unsupported notation remains available to a human reviewer.

## New files and function guide

| File / function | Beginner-friendly purpose |
| --- | --- |
| `migrations.py`: `migrate_normalization` | Checks the existing table and adds missing derived columns inside the caller's transaction. |
| `normalization.py`: `category_family` | Groups Bolts and Nuts under the Fasteners extraction rules. |
| `normalize_category`, `normalize_uom` | Map only recognized category/unit aliases to their canonical names. |
| `resolve_category` | Chooses a supported source/product context and reports contradictory or unknown contexts. |
| `TrackedText.replace`, `TrackedText.evidence` | Keep a map from every rewritten character to its original source range, then provide exact evidence snippets. |
| `normalized_trace` | Runs Unicode, context dictionary, specification and spacing rules while retaining source offsets. |
| `normalize_description` | Returns just the canonical description string. |
| `units.py`: `parse_number`, `decimal_text` | Read decimal/fraction values and write stable decimal strings without float rounding. |
| `convert_quantity` | Converts an explicit supported unit only when its physical dimension matches the requested kind. |
| `attributes.py`: `AttributeCollector.add`, `literal`, `quantities`, `finish` | Collects source-backed values, deduplicates equal quantities, and represents ambiguity instead of selecting an arbitrary winner. |
| `_materials`, `_nominal_sizes`, `_electrical_ratings` | Shared material-grade, nominal-designation and electrical-rating extractors. |
| `extract_fasteners`, `extract_pipes`, `extract_valves`, `extract_bearings`, `extract_motors`, `extract_pumps`, `extract_electrical` | Small regex functions for the supported category families. |
| `extract_attributes` | Chooses the correct family, applies shared rules, and returns structured attributes plus warnings. |
| `normalization_service.py`: `normalize_material` | Combines the pure text and extraction rules for one original record. |
| `normalize_records` | Selects a bounded batch, persists successful/failed derived results, and returns actual counts after commit. |
| `normalization_stats` | Counts persisted statuses, warnings and rule versions. |
| `material_attributes` | Loads one original/derived record and decodes JSON for the attributes API. |
| `main.py`: `NormalizeRequest.validate_ids` | Rejects duplicate, noninteger, out-of-range or nonpositive IDs. |
| `normalize`, `normalization_summary`, `attributes` | HTTP handlers for the three new APIs. |
| `tests/test_normalization.py` | Checks pure rules, units, evidence, ambiguity, category behavior and all 100 synthetic rows. |
| `tests/test_normalization_api.py` | Checks additive migration, original preservation, batch/reprocess/failure behavior and API contracts in temporary databases. |

The existing `database.initialize` now calls the additive migration.
`database.list_materials` preserves the old response projection. The request-size
middleware also bounds normalization JSON bodies. All other Day 1 endpoints and
frontend files retain their existing behavior.

## Verification and limitations

The final audit added shared-prefix alternatives (`SS304/316`, `SCH40/80`,
`CLASS 150/300`) without selecting a winner. Numeric ranges and comma/list
notation are withheld with warnings rather than extracting a trailing number.
A kA value on a contactor is not automatically labelled breaking capacity;
that role requires explicit wording or circuit-breaker context. Bearing dimension
chains retain every written value, and spacing is idempotent for the whole chain.
These fixes incremented the rule version to 2.0.1. Stored older results remain
untouched until explicit reprocessing.

`tests/fixtures/attribute_ground_truth.json` contains 40 synthetic cases with
manually authored attribute expectations, independent of duplicate-pair labels.
`attribute_evaluation.py:evaluate_cases` compares only those labelled fields,
checks forbidden guesses and warnings, validates all emitted evidence spans,
and tests deterministic/idempotent text output. `scripts/evaluate_attributes.py`
writes a reproducible offline report without using any database. The API test
also imports all 40 cases into a temporary database and checks persistence,
originals, statistics and repeated processing. See [the final audit](DAY2_AUDIT_REPORT.md)
for measured results; this is not a general industrial accuracy certification.

Run the complete suite, including unchanged Day 1 tests and its browser test:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m compileall -q backend tests
```

The Day 1 browser-test prerequisites (Node.js, Playwright and Chrome) are still
required for the full suite. `python -m pytest tests/test_normalization.py
tests/test_normalization_api.py -v` runs just the new Python checks. All test
databases are temporary. See `test-results/day2/pytest.txt` for the actual full-run
output and the Day 2 verification report linked from README for final results.

These conservative dictionaries cover the synthetic catalogue's categories,
not all industrial catalogues or manufacturers. Unsupported grades, suffixes,
units, multi-meaning shorthand and product types can remain unextracted. Missing
values are not filled from ground-truth labels or external tables. A successful
status means the rules ran, not that all engineering data is complete or approved.
Warnings identify cases needing review; there are no AI confidence scores.

Descriptions over 100,000 characters remain importable under Day 1 limits but
their normalization attempt is marked failed, limiting regex-processing cost.
Batches are synchronous and hold a write transaction; large production workloads
need a different job/snapshot strategy. Existing local-only deployment and
authentication limitations remain. No matching, cross-record conflict analysis,
duplicate merging, approvals or unified code generation is implemented.
