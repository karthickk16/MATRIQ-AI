"""Explainable Day 3 scoring; all attributes come from source text unless a
test explicitly injects malformed stored data to exercise defensive behavior.
"""

from copy import deepcopy

import pytest
from pydantic import ValidationError

from backend.services.matching_config import MatchingConfig
from backend.services.matching_engine import allowed_pair, industrial_tokens, retrieve_candidates, score_pair
from backend.services.normalization_service import normalize_material
from backend.services.specification_validation import validate_specifications

FULL_BOLT = "HEX BOLT M12 X 1.75 X 50 MM SS304"


def record(description=FULL_BOLT, category="Bolts", source="CPSE-A", id=1):
    original = {"id": id, "source_cpse": source, "source_material_code": f"{id:06d}",
                "description": description, "category": category, "uom": "PCS"}
    return {**original, **normalize_material(original)}


@pytest.mark.parametrize("text", [FULL_BOLT, "SS304 HEX BOLT M12 X 1.75 X 50 MM", "HEX BLT M12X1.75X50MM SS 304"])
def test_identical_reordered_and_abbreviated_complete_specifications(text):
    rows = [record(), record(text, source="CPSE-B", id=2)]
    candidates = list(retrieve_candidates(rows, MatchingConfig()))
    assert len(candidates) == 1
    result = candidates[0][2]
    assert result["cosine_similarity"] == result["rapidfuzz_similarity"] == result["combined_score"] == 100
    assert result["classification"] == "POTENTIAL_DUPLICATE"
    assert not result["conflicting_attributes"] and not result["missing_or_ambiguous_attributes"]


@pytest.mark.parametrize("category,left,right,attribute", [
    ("Bolts", FULL_BOLT, FULL_BOLT.replace("304", "316"), "material_grade"),
    ("Bolts", FULL_BOLT, FULL_BOLT.replace("M12", "M16"), "thread_diameter"),
    ("Bolts", FULL_BOLT, FULL_BOLT.replace("50 MM", "60 MM"), "length"),
    ("Bolts", FULL_BOLT, FULL_BOLT.replace("1.75", "1.5"), "thread_pitch"),
    ("Pipes", "PIPE SS304 NPS 2 SCH40", "PIPE SS304 NPS 2 SCH80", "schedule"),
    ("Pipes", "PIPE SS304 NPS 2 SCH40", "PIPE SS316 NPS 2 SCH40", "material_grade"),
    ("Pipes", "PIPE SS304 NPS 2 SCH40", "PIPE SS304 NPS 3 SCH40", "nominal_size"),
    ("Valves", "GATE VALVE SS304 DN50 ASME CLASS 150", "GATE VALVE SS304 DN50 ASME CLASS 300", "pressure_class"),
    ("Valves", "GATE VALVE SS304 DN50 PN16", "BALL VALVE SS304 DN50 PN16", "valve_type"),
    ("Bearings", "DGBB 6205 2RS C3", "DGBB 6206 2RS C3", "model_number"),
    ("Bearings", "DGBB 6205 2RS C3", "DGBB 6205 ZZ C3", "seal_suffix"),
    ("Bearings", "DGBB 6205 2RS C3", "DGBB 6205 2RS CN", "clearance_suffix"),
    ("Motors", "MOTOR 7.5 KW 415 V 50 HZ 1440 RPM 3 PH", "MOTOR 11 KW 415 V 50 HZ 1440 RPM 3 PH", "power_rating"),
    ("Motors", "MOTOR 415 V", "MOTOR 230 V", "voltage"),
    ("Motors", "MOTOR 50 HZ", "MOTOR 60 HZ", "frequency"),
    ("Motors", "MOTOR 3 PH", "MOTOR 1 PH", "phase"),
    ("Motors", "MOTOR 1440 RPM", "MOTOR 2880 RPM", "rpm"),
    ("Pumps", "CENT PUMP FLOW 10 M3/H", "EXT GEAR PUMP FLOW 10 M3/H", "pump_type"),
    ("Pumps", "CENT PUMP FLOW 10 M3/H", "CENT PUMP FLOW 12 M3/H", "flow_rate"),
    ("Pumps", "CENT PUMP HEAD 20 M", "CENT PUMP HEAD 30 M", "head"),
    ("Pumps", "CENT PUMP 5 KW", "CENT PUMP 7.5 KW", "power_rating"),
    ("Electrical components", "CONTACTOR 415 V", "CONTACTOR 230 V", "voltage"),
    ("Electrical components", "CONTACTOR 18 A", "CONTACTOR 25 A", "current"),
    ("Electrical components", "CONTACTOR 5 KW", "CONTACTOR 7 KW", "power_rating"),
    ("Electrical components", "CONTACTOR MODEL AX-12.5/4", "CONTACTOR MODEL AX-12.5/5", "model_number"),
])
def test_critical_conflict_overrides_text_score_and_retains_evidence(category, left, right, attribute):
    a, b = record(left, category), record(right, category, "CPSE-B", 2)
    before = deepcopy((a, b))
    result = score_pair(a, b, 100, MatchingConfig())
    assert result["classification"] == "SPECIFICATION_CONFLICT"
    conflict = next(item for item in result["conflicting_attributes"] if item["attribute"] == attribute)
    assert conflict["left"]["value"] != conflict["right"]["value"]
    for side, row in (("left", a), ("right", b)):
        evidence = conflict[side]["evidence"][0]
        assert row["description"][evidence["start"]:evidence["end"]] == evidence["text"]
    assert (a, b) == before


@pytest.mark.parametrize("text,category", [("HEX BOLT M12 SS304", "Bolts"), ("MOTOR", "Motors"),
                                          ("BOLT M12 SS304/316", "Bolts"), ("XYZ MATERIAL", None)])
def test_unknown_or_ambiguous_attributes_cannot_become_duplicates(text, category):
    a, b = record(text, category), record(text, category, "B", 2)
    result = score_pair(a, b, 100, MatchingConfig())
    assert result["classification"] == "REVIEW_REQUIRED"
    assert result["missing_or_ambiguous_attributes"]


def test_nominal_size_and_pressure_designation_systems_are_not_equated():
    for category, left, right in [
        ("Pipes", "PIPE SS304 NPS 2 SCH40", "PIPE SS304 DN50 SCH40"),
        ("Pipes", "PIPE SS304 NPS 2 SCH40", "PIPE SS304 OD 50.8 MM SCH40"),
        ("Valves", "BALL VALVE DN50 PN16 SS304", "BALL VALVE DN50 ASME CLASS 150 SS304"),
    ]:
        result = score_pair(record(left, category), record(right, category, "B", 2), 100, MatchingConfig())
        assert result["classification"] == "REVIEW_REQUIRED"
        assert result["missing_or_ambiguous_attributes"]
        assert not result["conflicting_attributes"]


def test_no_automatic_equivalence_between_standards_or_material_grades():
    result = score_pair(record("PIPE ASTM A106 GRADE B NPS 2 SCH40", "Pipes"),
                        record("PIPE ASTM A53 GRADE B NPS 2 SCH40", "Pipes", "B", 2), 100, MatchingConfig())
    assert result["classification"] == "SPECIFICATION_CONFLICT"
    assert any(x["attribute"] == "material_standard" for x in result["conflicting_attributes"])


def test_explicit_unit_conversion_and_incompatible_units_require_review():
    a = record("HEX BOLT M12 PITCH 1.75 MM LENGTH 50 MM SS304")
    b = record("HEX BOLT M12 PITCH 1.75 MM LENGTH 5 CM SS304", source="B", id=2)
    assert not validate_specifications(a, b)["conflicting_attributes"]
    # Simulate an older canonical representation retaining the written cm unit.
    b["extracted_attributes"]["length"].update(value="5", unit="cm")
    assert not validate_specifications(a, b)["missing_or_ambiguous_attributes"]
    b["extracted_attributes"]["length"]["unit"] = "kg"
    result = score_pair(a, b, 100, MatchingConfig())
    assert result["classification"] == "REVIEW_REQUIRED"
    assert any(x["reason"] == "incompatible_or_unsupported_units" for x in result["missing_or_ambiguous_attributes"])


def test_unsubstantiated_attribute_is_unknown_instead_of_conflicting():
    a, b = record(), record(source="B", id=2)
    b["extracted_attributes"]["material_grade"].update(value="SS316", evidence=[])
    result = score_pair(a, b, 100, MatchingConfig())
    assert result["classification"] == "REVIEW_REQUIRED" and not result["conflicting_attributes"]


def test_model_codes_decimals_and_fraction_tokens_remain_whole():
    assert industrial_tokens("AX-12.5/4 M12 1.75 1/2 SS304 3") == ["AX-12.5/4", "M12", "1.75", "1/2", "SS304", "3"]


@pytest.mark.parametrize("texts", [[], ["MOTOR"], ["", ""], ["...", "---"]])
def test_empty_single_record_and_empty_vocabulary_are_safe(texts):
    rows = [record("MOTOR", "Motors", str(i), i + 1) for i in range(len(texts))]
    for row, text in zip(rows, texts):
        row["normalized_description"] = text
    candidates = list(retrieve_candidates(rows, MatchingConfig()))
    assert len(candidates) == (1 if len(rows) == 2 else 0)
    assert all(result["combined_score"] == 0 and result["classification"] == "LOW_SIMILARITY" for _, _, result in candidates)


def test_category_blocking_and_controlled_unknown_fallback():
    config = MatchingConfig()
    a, b = record(), record("MOTOR 7.5 KW", "Motors", "B", 2)
    assert not allowed_pair(a, b, config)
    b["normalized_category"] = None
    assert allowed_pair(a, b, config)
    assert len(list(retrieve_candidates([a, b], config))) == 1
    b["source_cpse"] = " cpse-a "
    assert not allowed_pair(a, b, config)
    assert allowed_pair(a, b, MatchingConfig(include_within_source=True))
    assert not allowed_pair(a, a, MatchingConfig(include_within_source=True))


def test_top_k_retrieval_unique_pairs_and_limits():
    rows = [record(source=str(i), id=i + 1) for i in range(12)]
    candidates = list(retrieve_candidates(rows, MatchingConfig(top_k=1)))
    pairs = [(a["id"], b["id"]) for a, b, _ in candidates]
    assert len(pairs) == len(set(pairs)) <= 2 * len(rows)
    assert all(a < b for a, b in pairs)
    with pytest.raises(ValueError, match="pair limit"):
        list(retrieve_candidates(rows, MatchingConfig(max_pairs=1)))


def test_weights_and_thresholds_are_configurable_similarity_not_probability():
    a, b = record(), record("UNRELATED MATERIAL", None, "B", 2)
    result = score_pair(a, b, 80, MatchingConfig(cosine_weight=1.0, rapidfuzz_weight=0.0))
    assert result["combined_score"] == 80 and result["classification"] == "REVIEW_REQUIRED"
    assert result["explanation"]["score_meaning"] == "similarity_not_probability"
    low = score_pair(a, b, 64, MatchingConfig(cosine_weight=1.0, rapidfuzz_weight=0.0))
    assert low["classification"] == "LOW_SIMILARITY"


@pytest.mark.parametrize("options", [{"cosine_weight": 0.2}, {"high_threshold": 60}, {"top_k": 0},
                                    {"cosine_weight": float("nan")}, {"include_within_source": "yes"}, {"fake_confidence": 90}])
def test_invalid_configurations_are_rejected(options):
    with pytest.raises(ValidationError):
        MatchingConfig(**options)


def test_fuzzy_retrieval_survives_zero_cosine_overlap():
    a, b = record("MOTOR", "Motors"), record("MTR", "Motors", "B", 2)
    # Use a text typo outside the normalization dictionary to force zero TF-IDF overlap.
    b["normalized_description"] = "MOTRO"
    candidates = list(retrieve_candidates([a, b], MatchingConfig(top_k=1)))
    assert len(candidates) == 1
    assert candidates[0][2]["cosine_similarity"] == 0
    assert candidates[0][2]["rapidfuzz_similarity"] > 0


def test_sparse_retrieval_never_converts_corpus_to_dense(monkeypatch):
    from scipy.sparse import csr_matrix
    def forbid(*args, **kwargs):
        raise AssertionError("Dense allocation is not allowed")
    monkeypatch.setattr(csr_matrix, "toarray", forbid)
    monkeypatch.setattr(csr_matrix, "todense", forbid)
    rows = [record(source=str(i), id=i + 1) for i in range(30)]
    assert list(retrieve_candidates(rows, MatchingConfig(top_k=2)))


@pytest.mark.parametrize("category,left,right,reason", [
    ("Pipes", "PIPE ASTM A106 GRADE B NPS 2 SCH40", "PIPE A106 GRADE B NPS 2 SCH40", "unqualified_standard_requires_review"),
    ("Bolts", FULL_BOLT, FULL_BOLT.replace("HEX BOLT", "BOLT"), "product_subtype_unspecified"),
    ("Valves", "CHECK VALVE DN50 PN16 SS304", "SWING CHECK VALVE DN50 PN16 SS304", "valve_subtype_unspecified"),
])
def test_unqualified_standard_and_generic_subtype_require_review(category, left, right, reason):
    result = score_pair(record(left, category), record(right, category, "B", 2), 100, MatchingConfig())
    assert result["classification"] == "REVIEW_REQUIRED"
    assert any(item["reason"] == reason for item in result["missing_or_ambiguous_attributes"])
    assert not result["conflicting_attributes"]
