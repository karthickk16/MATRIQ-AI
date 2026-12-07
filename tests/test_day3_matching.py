"""Day 3 matching, review, CNMC and procurement tests. Temporary databases only."""

import csv
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.services import matching
from backend.services.cnmc import check_digit
from backend.services.normalization_service import normalize_material

ROOT = Path(__file__).resolve().parents[1]


def material(description, category=None, uom="ea"):
    n = normalize_material({"description": description, "category": category, "uom": uom})
    return {"description": description, "normalized_description": n["normalized_description"],
            "category": n["normalized_category"], "uom": n["normalized_uom"], "attributes": n["extracted_attributes"]}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("MATRIQ_DB_PATH", str(tmp_path / "day3.db"))
    with TestClient(app, raise_server_exceptions=False) as connection:
        yield connection


def load_sample(client, inventory=True):
    with open(ROOT / "data" / "sample_materials.csv", "rb") as handle:
        assert client.post("/api/import", files={"file": ("sample_materials.csv", handle)}).status_code == 201
    assert client.post("/api/normalize").json()["successful"] == 100
    if inventory:
        with open(ROOT / "data" / "sample_inventory.csv", "rb") as handle:
            assert client.post("/api/inventory/import", files={"file": ("inv.csv", handle)}).status_code == 201
    return client.post("/api/matching/run").json()


# ---------------------------------------------------------------- scoring rules

def test_critical_conflict_is_blocked_even_when_wording_is_identical():
    left = material("Gate valve cast steel DN50 ASME Class 150 flanged RF ends", "Valves")
    right = material("Gate valve cast steel DN50 ASME Class 300 flanged RF ends", "Valves")
    result = matching.score_pair(left, right, semantic=0.99)
    assert result.relation == "conflict" and result.route == "expert"
    assert result.final <= matching.CONFLICT_CAP
    assert [c["attribute"] for c in result.conflicts] == ["pressure_class"]


def test_exclusive_terms_catch_conflicts_the_extractor_does_not_structure():
    left = material("Power cable copper 4 core x 2.5 mm2 XLPE insulated unarmoured 1.1 kV")
    right = material("Power cable aluminium 4 core x 2.5 mm2 XLPE insulated unarmoured 1.1 kV")
    result = matching.score_pair(left, right, semantic=0.95)
    assert result.relation == "conflict"
    clash = {c["attribute"]: c for c in result.conflicts}
    assert clash["conductor"]["left"] == "COPPER" and clash["conductor"]["right"] == "ALUMINIUM"
    assert clash["conductor"]["source"] == "description terms"


def test_equivalent_spelling_variants_agree_on_every_stated_attribute():
    left = material("Induction motor 7.5 kW 415 V 50 Hz 3 phase 4 pole IE3 B3 IP55", "Motors")
    right = material("IND MTR 7.5KW 415V 50HZ 3PH 4P IE3 B3 IP55", "Motors")
    result = matching.score_pair(left, right, semantic=0.9)
    assert not result.conflicts and not result.missing
    assert result.attribute == 1.0


def test_missing_critical_attribute_never_reaches_auto_or_manual():
    left = material("Hex bolt M12 x 50 mm SS304 full thread", "Bolts")
    right = material("HEX BLT M12X50 SS 304 FULL THD", "Bolts")
    result = matching.score_pair(left, right, semantic=1.0)
    assert result.missing and result.route == "expert" and result.relation == "similar"


def test_ambiguous_values_are_reported_missing_not_counted_as_agreement():
    values, ambiguous = matching.comparable_attributes({"material_grade": {"value": None, "ambiguous": True}})
    assert values == {} and ambiguous == ["material_grade"]


def test_check_digit_is_deterministic():
    assert check_digit("VLV000001") == check_digit("VLV000001")
    assert check_digit("VLV000001") != check_digit("VLV000002")


# ---------------------------------------------------------------- ground truth

def test_every_authored_ground_truth_pair_is_handled_correctly(client):
    load_sample(client, inventory=False)
    items = client.get("/api/matching/candidates", params={"limit": 500}).json()["items"]
    by_codes = {}
    for c in items:
        key = frozenset([(c["left"]["source_cpse"], c["left"]["source_material_code"]),
                         (c["right"]["source_cpse"], c["right"]["source_material_code"])])
        by_codes[key] = c
    with open(ROOT / "data" / "ground_truth_pairs.csv", encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            key = frozenset([(row["left_source_cpse"], row["left_source_material_code"]),
                             (row["right_source_cpse"], row["right_source_material_code"])])
            candidate = by_codes.get(key)
            assert candidate is not None, row["pair_id"]
            if row["authored_label"] == "equivalent":
                assert candidate["status"] in ("auto_approved", "pending"), row["pair_id"]
            else:
                assert candidate["status"] == "blocked", row["pair_id"]
                assert candidate["conflicts"], row["pair_id"]


def test_no_auto_or_manual_route_ever_pairs_different_items(client):
    load_sample(client, inventory=False)
    items = client.get("/api/matching/candidates", params={"limit": 500}).json()["items"]
    for c in items:
        same_item = c["left"]["source_material_code"] == c["right"]["source_material_code"] and \
            {c["left"]["source_cpse"], c["right"]["source_cpse"]} <= {"CPSE-A", "CPSE-B", "CPSE-C"}
        if c["route"] in ("auto", "manual"):
            assert same_item, (c["left"]["description"], c["right"]["description"])


# ---------------------------------------------------------------- workflow API

def test_review_cnmc_lookup_and_procurement_flow(client):
    run = load_sample(client)
    assert run["auto_approved"] == run["auto"] > 0 and run["blocked_conflicts"] > 0
    manual = client.get("/api/matching/candidates", params={"status": "pending", "route": "manual"}).json()["items"]
    decided = client.post("/api/matching/candidates/bulk",
                          json={"ids": [c["id"] for c in manual], "action": "approve", "reviewer": "qa"}).json()
    assert not decided["errors"]
    codes = {d["cnmc_code"] for d in decided["done"]}
    assert all(code.startswith("CNMC-") and len(code.split("-")) == 4 for code in codes)

    detail = client.get(f"/api/cnmc/{sorted(codes)[0]}").json()
    assert len({m["source_cpse"] for m in detail["members"]}) >= 2
    assert detail["history"]

    member = detail["members"][0]
    lookup = client.get("/api/lookup", params={"cpse": member["source_cpse"], "code": member["source_material_code"]}).json()
    assert lookup["cnmc_code"] == detail["code"] and lookup["equivalents"]

    assert client.post("/api/cnmc/finalize").json()["created"] > 0
    overview = client.get("/api/overview").json()
    assert overview["active_cnmcs"] < overview["materials_mapped"]
    assert client.get("/api/stats").json()["ai_matches"] == run["candidates"]

    insights = client.get("/api/procurement/insights").json()
    assert insights["inventory_loaded"] and insights["joint_procurement"]
    assert insights["totals"]["potential_savings"] >= 0


def test_blocked_pair_needs_written_justification(client):
    load_sample(client, inventory=False)
    blocked = client.get("/api/matching/candidates", params={"status": "blocked", "limit": 1}).json()["items"][0]
    url = f"/api/matching/candidates/{blocked['id']}/decision"
    assert client.post(url, json={"action": "approve"}).status_code == 409
    assert client.post(url, json={"action": "reject", "reviewer": "qa"}).json()["status"] == "rejected"
    assert client.post(url, json={"action": "reject"}).status_code == 409  # already decided


def test_human_decisions_survive_a_rerun(client):
    load_sample(client, inventory=False)
    pending = client.get("/api/matching/candidates", params={"status": "pending", "limit": 1}).json()["items"][0]
    client.post(f"/api/matching/candidates/{pending['id']}/decision", json={"action": "reject"})
    client.post("/api/matching/run")
    statuses = client.get("/api/matching/candidates", params={"status": "rejected"}).json()
    assert statuses["total"] == 1


def test_procurement_reports_null_without_inventory(client):
    load_sample(client, inventory=False)
    insights = client.get("/api/procurement/insights").json()
    assert insights["inventory_loaded"] is False and insights["totals"]["potential_savings"] is None


def test_inventory_import_rejects_bad_rows(client):
    bad = "source_cpse,source_material_code,unit_price\nCPSE-A,000001,-5\n"
    assert client.post("/api/inventory/import", files={"file": ("inv.csv", bad)}).status_code == 400
    assert client.post("/api/inventory/import", files={"file": ("inv.xlsx", b"x")}).status_code == 415


def test_unknown_candidate_and_cnmc_are_404(client):
    assert client.get("/api/matching/candidates/999").status_code == 404
    assert client.get("/api/cnmc/CNMC-XXX-000001-0").status_code == 404
    assert client.post("/api/matching/candidates/999/decision", json={"action": "approve"}).status_code == 404


def test_designation_system_is_part_of_the_compared_value():
    dn = material("Gate valve cast steel DN50 ASME Class 150 flanged RF ends", "Valves")
    nps = material("Gate valve cast steel NPS 50 ASME Class 150 flanged RF ends", "Valves")
    assert matching.comparable_attributes(dn["attributes"])[0]["nominal_size"] == "DN 50"
    assert matching.score_pair(dn, nps, semantic=0.99).relation == "conflict"
    short = material("GATE VLV CAST STL DN50 CL150 FLGD RF", "Valves")
    assert not matching.score_pair(dn, short, semantic=0.9).conflicts  # CL150 == ASME Class 150
