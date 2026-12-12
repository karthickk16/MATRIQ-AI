# Synthetic MATRIQ AI material fixtures

**All records and labels are synthetic and authored for software testing. They do
not originate from actual CPSEs, suppliers, catalogues or procurement systems.**
CPSE-A through CPSE-E are fictional names. Technical strings illustrate matching
challenges; they are not procurement specifications or interchangeability approvals.

## Files

- `sample_materials.csv`: 100 records, five columns, UTF-8.
- `sample_materials.xlsx`: the same 100 records in one worksheet, with the same
  headers and order. Codes are text, so leading zeros survive Excel and import.
- `ground_truth_pairs.csv`: 32 explicitly authored pairs (16 equivalent and 16
  conflicting), covering all eight material categories. These are **test labels,
  not AI predictions**. There are no confidence scores or model results.
- `test_materials.csv`: two synthetic smoke-test rows from fictional CPSE-A and
  CPSE-B. These user-supplied demonstration rows are not real CPSE records.
- `extra_materials.csv`: 100 more synthetic demo records (codes 000021-000040),
  same five columns. See [Extra demo data](#extra-demo-data) below.
- `DATASET_METADATA.json`: machine-readable provenance, record counts and label
  semantics for all shipped dataset files. Keep this metadata and guide
  alongside CSV/XLSX copies; CSV headers are left import-compatible.

Each source has 20 records. The 20 families contain bolts (3), nuts (2), bearings
(2), pipes (3), valves (3), pumps (2), motors (2), and electrical components (3).
Each family contributes one record per source. All five columns are populated.

## Deliberate variations

Within a family, CPSE-A has a full description, CPSE-B an abbreviated equivalent,
and CPSE-C an equivalent with changed case, spacing and punctuation. These are
potential duplicate catalogue items across sources; their rows need not be identical.
CPSE-D and CPSE-E alter specified technical attributes. Examples include SS304
versus SS316, SCH40 versus SCH80, PN16 versus PN40, ASME Class 150 versus 300,
thread pitch, bearing seals/clearance, motor voltage/poles, and circuit-breaker
breaking capacity/trip curve. Pressure classes from different systems are not
implicitly treated as equivalent.

UOM variations are intentional: `ea`, `PCS`, `Nos.`, `EA`, and `piece` mean an
individual item in these fixtures. Pipe/cable units include `m`, `metre`, `M`,
`meter`, and `MM`. Here `MM` explicitly means millimetres, requiring conversion:
1 m = 1,000 mm. Equivalent labels refer to the material identity after unit
normalization, not equal quantities or prices. There are no quantity/price fields.

## Ground-truth semantics

Pair references use `(source_cpse, source_material_code)` as a composite key.
Codes deliberately repeat between sources and are not globally unique. Do not use
the backend's auto-generated SQLite IDs as fixture identifiers.

`equivalent` means the author intentionally gave both records the same stated item
specifications under the documented aliases and unit conversions. `conflicting`
means at least one stated attribute differs, and the `reason` identifies it. These
are dataset-design decisions, not field-validated engineering conclusions.

Only listed pairs have explicit evaluation labels. Unlisted pairs are **unlabelled**;
do not interpret omission as equivalence, conflict, or an AI decision. This small
authored subset is for development checks and cannot establish real-world accuracy.
Keep it separate from any training data used for a future evaluation.

## Reproduce and load

From the project root, `.venv\Scripts\python.exe scripts/generate_sample_data.py`
recreates the two CSV files. `scripts/build_sample_workbook.mjs` exports the XLSX
using the artifact-tool runtime available in the authoring environment.

Upload either `sample_materials.csv` **or** `sample_materials.xlsx` through
`POST /api/import`. Both contain the same records. Uploading both adds 200 rows,
because the backend deliberately preserves duplicates. The ground-truth CSV has a
different schema and must not be uploaded as materials. No records are automatically
inserted into your existing SQLite database by dataset generation.

When reading with Pandas, use `dtype=str, keep_default_na=False` for both CSV and
XLSX to preserve identifiers and literal text. Read XLSX with `engine="openpyxl"`.

## Extra demo data

`extra_materials.csv` adds 20 more synthetic item families (100 records, 20 per
fictional source) in the same eight supported categories: bolts, nuts, pipes,
valves, pumps, motors and electrical components (no new bearings, because the
extractor only recognizes bearing models 6205 and 6206). Codes run from 000021 to
000040, so they never collide with `sample_materials.csv`. The model numbers
(for example `CX-32D`) are invented.

The pattern matches the first sample: CPSE-A, B and C write the same item in full,
abbreviated and messy styles; CPSE-D and CPSE-E each change one written
specification. The difference is that most new families state every
specification the matcher requires (thread pitch, rpm, power, a stainless grade,
a model number), so A/B/C produce clean **potential duplicate** suggestions
rather than manual-review cases. Families 000025 (carbon-steel nut, no material
grade) and 000040 (MCB, no model number or power) deliberately stay
review-required. These intentions are documented in
`scripts/generate_extra_sample_data.py`; they are not added to
`ground_truth_pairs.csv`, so the evaluation reports stay reproducible.

For a clean demo database, import `sample_materials.csv` and
`extra_materials.csv` **once each** (200 records), then run normalization and
matching. Importing the same file twice creates exact copies of every record.
