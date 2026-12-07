# MATRIQ AI Day 3: matching, conflicts, approvals, CNMC and procurement

Day 3 completes flow-chart steps 4 to 14 on top of the Day 1 import and Day 2
normalization. Original material rows, IDs and Day 1/Day 2 API responses are
unchanged; every Day 3 table is additive (`backend/services/day3_schema.py`).

## Run the full demo (PowerShell)

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --reload
```

1. Open <http://127.0.0.1:8000/#import> and import `data/sample_materials.csv`.
2. **/04 AI Matching → Run matching.** Pending records are normalized first, then scored.
3. **/05 Conflicts** shows blocked look-alikes (SS304 vs SS316, Class 150 vs 300, 2RS vs ZZ …).
4. **/06 Approvals**: approve the manual queue (bulk or one by one), then *Issue codes for unique items*.
5. **/07 CNMC**: upload `data/sample_inventory.csv` for price, joint-buying and idle-stock insights.
   Click any CNMC for its legacy code map and audit trail. The dashboard has a legacy-code lookup.

## How a pair is scored

```
final = 0.30 · semantic + 0.50 · attribute + 0.20 · evidence
```

| Part | Meaning |
| --- | --- |
| semantic | Cosine similarity of description embeddings. Default: local TF-IDF word + character n-grams (offline, free, deterministic). `MATRIQ_EMBEDDINGS=openai` + `OPENAI_API_KEY` switches to OpenAI embeddings. |
| attribute | Share of the attributes **both** records state (from Day 2 extraction) that agree. Designation systems are kept: `DN 50` ≠ `NPS 50`, `PN 16` ≠ `CLASS 150`. `CL150` = `ASME Class 150`. |
| evidence | How much of the spec both records actually state, plus UOM and model-number agreement. |

Candidate search is top-K (8) nearest neighbours **inside the same category**, so a
bearing is never compared with a cable.

| Route | Rule |
| --- | --- |
| Auto mapping | final ≥ 97 % **and** nothing stated on only one side. Still audited and reversible. |
| Manual review | final ≥ 90 % and every critical attribute stated by both records. |
| Expert review | below 90 %, or a critical attribute stated by only one record, or an ambiguous Day 2 value. |
| Blocked | any critical attribute differs. Score is capped at 89 %. Approving needs a written justification. |

All extracted attributes are critical except `material_type` when both records also
state `material_grade`. A second, extractor-independent check flags mutually
exclusive words (copper/aluminium, XLPE/PVC, seamless/ERW, flanged/threaded …).

## Results on the authored ground truth

`python scripts/evaluate_matching.py` (temporary database, writes
`test-results/day3/matching-evaluation.json`):

| Check | Result |
| --- | --- |
| Labelled equivalent pairs found and not blocked | **16 of 16** |
| Labelled conflicting pairs blocked with the conflict named | **16 of 16** |
| All 60 same-item pairs (CPSE A/B/C × 20 items) found as candidates | 60 of 60 |
| Auto-mapped pairs that were wrong | 0 of 17 |
| Manual-review pairs that were wrong | 0 of 25 |
| Expert-review pairs | 24 (18 same item, 6 different item: genuinely incomplete records) |

These numbers come from a 100-record synthetic dataset; they show the rules behave
as designed, not accuracy on real CPSE data.

## CNMC format

`CNMC-<FAMILY>-<serial>-<check digit>`, e.g. `CNMC-VLV-000012-4`. Families: FST, PIP,
VLV, BRG, MTR, PMP, ELC, GEN. Each original record keeps its own CPSE code; the
`legacy_code_map` table links it to one CNMC (many-to-one). When two CNMC families
are approved together, the older code survives and the other is marked `merged`.
The master's standard description and attributes are rebuilt from the family's
consensus on every change (version bump), and every action lands in `audit_log`.

## New APIs

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/matching/config` | Weights, thresholds, top-K, embedding backend |
| POST | `/api/matching/run` | Steps 4-9, then auto-maps ≥ 97 % pairs (`{"top_k": 8, "auto_approve": true}`) |
| GET | `/api/matching/candidates` | Filter by `status`, `route`; paginated |
| GET | `/api/matching/candidates/{id}` | One pair with both records and the attribute check |
| POST | `/api/matching/candidates/{id}/decision` | `{"action": "approve"|"reject", "reviewer", "comment"}` |
| POST | `/api/matching/candidates/bulk` | Same, for up to 1,000 ids |
| POST | `/api/cnmc/finalize` | Give unique items (no open candidate) their own CNMC |
| GET | `/api/cnmc`, `/api/cnmc/{code}` | Master list; detail with legacy codes and history |
| GET | `/api/legacy-map` | Every CPSE code → CNMC |
| GET | `/api/lookup?cpse=&code=` | ERP integration: legacy code → CNMC → equivalents |
| POST | `/api/inventory/import` | CSV: `source_cpse, source_material_code, plant, unit_price, stock_qty, annual_demand, last_issue_date` |
| GET | `/api/procurement/insights` | Joint procurement, price spread, savings, idle stock transfers. `null` totals without inventory. |
| GET | `/api/overview`, `/api/audit` | Dashboard counts; audit trail |

`/api/stats` now reports `ai_matches` and `conflicts` once matching has run (still
`null` before, as Day 1 tests expect).

## Frontend

Redesigned in a cyber-brutalist style (near-black, acid lime, monospace, numbered
sections, HUD readouts, hazard stripes). Every Day 1/2 element ID and behaviour is
preserved; both browser suites pass. Day 3 screens live in `frontend/day3.js`
and write API values with `textContent` only.
