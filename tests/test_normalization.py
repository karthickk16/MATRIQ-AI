"""Deterministic, conservative engineering rules and original source evidence."""

import csv
from decimal import Decimal
from pathlib import Path

import pytest

from backend.services.attributes import extract_attributes
from backend.services.normalization import normalize_category, normalize_description, normalize_uom
from backend.services.normalization_service import normalize_material
from backend.services.units import convert_quantity, parse_number

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("text,expected", [("1.75", "1.75"), (".5", "0.5"), ("1/2", "0.5"), ("1 1/2", "1.5"), ("00012", "12")])
def test_number_parsing(text, expected):
    assert parse_number(text) == Decimal(expected)


@pytest.mark.parametrize("text", ["1/0", "1,5", "NaN", "Infinity", "-1", "5-10", "1/2/3"])
def test_ambiguous_or_invalid_numeric_notation_is_not_guessed(text):
    with pytest.raises(ValueError):
        parse_number(text)


@pytest.mark.parametrize("value,unit,dimension,expected", [
    ("1/2", "IN", "length", ("12.7", "mm")), ("1.5", "CM", "length", ("15", "mm")),
    ("1.1", "KV", "voltage", ("1100", "V")), ("7500", "W", "power", ("7.5", "kW")),
    ("10", "L/MIN", "flow", ("0.6", "m3/h")), ("2", "L/S", "flow", ("7.2", "m3/h")),
])
def test_explicit_physical_unit_conversions(value, unit, dimension, expected):
    assert convert_quantity(value, unit, dimension) == expected


@pytest.mark.parametrize("value,unit,dimension", [("1", "NPS", "length"), ("150", "CLASS", "pressure"), ("1", "GPM", "flow"), ("1", "MM", "power"), ("0", "MM", "length")])
def test_incompatible_unknown_nominal_and_zero_units_are_rejected(value, unit, dimension):
    with pytest.raises(ValueError):
        convert_quantity(value, unit, dimension)


@pytest.mark.parametrize("uom,expected", [("EA", "ea"), ("Nos.", "ea"), ("PCS", "ea"), ("piece", "ea"), ("metre", "m"), ("MM", "mm"), ("SET", "set"), ("box of 10", None), (None, None)])
def test_uom_aliases_do_not_equate_lengths_or_packaging(uom, expected):
    assert normalize_uom(uom) == expected


@pytest.mark.parametrize("source,expected", [(" bolts ", "Bolts"), ("NUT", "Nuts"), ("piping", "Pipes"), ("electrical", "Electrical components"), ("miscellaneous", None)])
def test_controlled_category_names(source, expected):
    assert normalize_category(source) == expected


def test_unicode_whitespace_fractions_decimals_and_technical_punctuation():
    text = "  Héx\u00a0BOLT\tM12 × 50mm\nSS 304; model AX-12.5/4 ½ IN  "
    result = normalize_description(text, "Bolts")
    assert "HÉX" in result and "M12 X 50 MM" in result
    assert "AX-12.5/4" in result and "1/2 IN" in result and "SS304" in result
    assert normalize_description(result, "Bolts") == result
    assert normalize_description("pipe NPS 1½ SCH 40", "Pipes") == "PIPE NPS 1 1/2 SCH40"


def test_context_aware_abbreviations_and_unknown_tokens():
    assert "PLAIN ENDS" in normalize_description("SMLS PIPE CS 2 IN SCH40 PE", "Pipes")
    cable = normalize_description("PWR CBL CU PE XYZ-42", "Electrical components")
    assert cable == "POWER CABLE COPPER PE XYZ-42"
    assert normalize_description("CS PE XYZ-42", None) == "CS PE XYZ-42"
    assert "CLASS 150" in normalize_description("GATE VLV CL150", "Valves")
    assert "GRADE 8.8" in normalize_description("HEX BLT CS GR8.8", "Bolts")


@pytest.mark.parametrize("category,text,expected", [
    ("Bolts", "HEX BLT M12 X 50 mm SS 304 PITCH 1.75 mm", {"product_type": "HEX BOLT", "thread_diameter": "12", "length": "50", "thread_pitch": "1.75", "material_grade": "SS304"}),
    ("Pipes", "SMLS PIPE CS ASTM A106 GR.B NPS 1/2 SCH 80 OD 21.3 mm", {"nominal_size": "0.5", "schedule": "SCH80", "material_type": "CARBON STEEL", "material_grade": "B", "outside_diameter": "21.3"}),
    ("Valves", "GATE VLV SS316 DN50 ASME CL300", {"valve_type": "GATE VALVE", "nominal_size": "50", "pressure_class": "300", "material_grade": "SS316"}),
    ("Bearings", "DGBB 6205-2RS C3 25X52X15MM", {"bearing_type": "DEEP GROOVE BALL BEARING", "model_number": "6205", "seal_suffix": "2RS", "clearance_suffix": "C3", "dimensions": ["25", "52", "15"]}),
    ("Motors", "IND MTR 7.5kW 415V 50Hz 1450 RPM 3PH 4P", {"power_rating": "7.5", "voltage": "415", "frequency": "50", "rpm": "1450", "phase": "3"}),
    ("Pumps", "CENT PUMP Q10 M3/HR H20M 2.2KW", {"pump_type": "CENTRIFUGAL PUMP", "flow_rate": "10", "head": "20000", "power_rating": "2.2"}),
    ("Electrical components", "MCB 32A 10KA 415VAC MODEL AX-12.5/4", {"component_type": "MINIATURE CIRCUIT BREAKER", "current": "32", "breaking_capacity": "10000", "voltage": "415", "model_number": "AX-12.5/4"}),
])
def test_category_specific_attributes_with_original_evidence(category, text, expected):
    result = extract_attributes(text, category)
    for name, value in expected.items():
        attribute = result["attributes"][name]
        assert attribute["value"] == value, (name, attribute)
        assert not attribute["ambiguous"]
        for evidence in attribute["evidence"]:
            assert evidence["field"] == "description"
            assert evidence["text"] == text[evidence["start"]:evidence["end"]]
            assert evidence["text"]


def test_idempotence_and_evidence_for_every_synthetic_record():
    with (ROOT / "data/sample_materials.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 100
    for row in rows:
        before = row.copy()
        result = normalize_material(row)
        assert row == before
        assert result == normalize_material(row)
        assert normalize_description(result["normalized_description"], result["normalized_category"]) == result["normalized_description"]
        assert result["extracted_attributes"], row
        for attribute in result["extracted_attributes"].values():
            for candidate in attribute.get("candidates", [attribute]):
                for evidence in candidate["evidence"]:
                    assert evidence["text"] == row["description"][evidence["start"]:evidence["end"]]


def test_different_grades_schedules_pressure_classes_and_standards_remain_distinct():
    for category, a, b, attribute in [
        ("Bolts", "HEX BOLT M12 SS304", "HEX BOLT M12 SS316", "material_grade"),
        ("Pipes", "PIPE NPS 2 SCH40", "PIPE NPS 2 SCH80", "schedule"),
        ("Pipes", "PIPE NPS 2 SCH40", "PIPE NPS 2 SCH40S", "schedule"),
        ("Valves", "GATE VALVE ASME CLASS 150", "GATE VALVE ASME CLASS 300", "pressure_class"),
        ("Valves", "GATE VALVE PN16", "GATE VALVE ASME CLASS 150", "pressure_class"),
    ]:
        assert extract_attributes(a, category)["attributes"][attribute] != extract_attributes(b, category)["attributes"][attribute]
    attr = extract_attributes("GATE VALVE CLASS 150", "Valves")["attributes"]["pressure_class"]
    assert attr["unit"] is None and attr["system"] == "CLASS_STANDARD_UNSPECIFIED"


def test_ambiguous_grade_and_voltage_preserve_all_observed_candidates():
    grade = extract_attributes("HEX BOLT SS304 / SS316", "Bolts")
    assert grade["attributes"]["material_grade"]["value"] is None
    assert {c["value"] for c in grade["attributes"]["material_grade"]["candidates"]} == {"SS304", "SS316"}
    assert "ambiguous_attribute:material_grade" in grade["warnings"]
    voltage = extract_attributes("MOTOR 230/400 V", "Motors")
    assert {c["value"] for c in voltage["attributes"]["voltage"]["candidates"]} == {"230", "400"}


def test_equivalent_explicit_quantities_do_not_become_ambiguous():
    result = extract_attributes("MOTOR 1.1 kV 1100 V", "Motors")
    assert result["attributes"]["voltage"]["value"] == "1100"
    assert len(result["attributes"]["voltage"]["evidence"]) == 2


def test_nominal_designations_are_not_physical_diameters_or_pressure_measurements():
    pipe = extract_attributes("PIPE NPS 2 SCH40", "Pipes")["attributes"]
    assert pipe["nominal_size"]["system"] == "NPS"
    assert pipe["nominal_size"]["unit"] is None
    assert "outside_diameter" not in pipe
    unlabeled = extract_attributes("PIPE 2 IN SCH40", "Pipes")
    assert "nominal_size" not in unlabeled["attributes"] and unlabeled["warnings"]
    valve = extract_attributes("BALL VALVE DN25 PN16", "Valves")["attributes"]
    assert valve["nominal_size"]["system"] == "DN"
    assert valve["pressure_class"]["unit"] is None and "pressure" not in valve


def test_missing_attributes_and_unitless_fastener_length_are_not_invented():
    motor = extract_attributes("IND MTR 4P 50HZ", "Motors")["attributes"]
    assert "rpm" not in motor and "power_rating" not in motor and "voltage" not in motor
    bolt = extract_attributes("HEX BOLT M12X50 SS304", "Bolts")
    assert "length" not in bolt["attributes"] and "thread_pitch" not in bolt["attributes"]
    assert bolt["warnings"]
    assert extract_attributes("UNKNOWN XYZ", None)["attributes"] == {}
    nut = extract_attributes("HEX NUT M12 X 1.75 MM", "Nuts")
    assert "length" not in nut["attributes"]
    assert "thread_pitch" not in nut["attributes"]
    assert nut["warnings"]


def test_explicit_metric_three_part_dimensions_and_physical_fraction_length():
    attrs = extract_attributes("BOLT M12 x 1.75 x 50 mm", "Bolts")["attributes"]
    assert attrs["length"]["value"] == "50" and attrs["thread_pitch"]["value"] == "1.75"
    attrs = extract_attributes("BOLT M12 LENGTH 1/2 IN", "Bolts")["attributes"]
    assert attrs["length"]["value"] == "12.7"


def test_source_category_conflict_is_flagged_without_extracting_wrong_family():
    result = extract_attributes("HEX BOLT M12 SS304", "Pipes")
    assert "category_description_mismatch" in result["warnings"]
    assert result["attributes"] == {}


def test_model_codes_are_not_split_or_mistaken_for_ratings():
    for model in ["AX12X50", "AB12M", "230V", "ZX-12.5/4"]:
        text = "CONTACTOR MODEL " + model
        normalized = normalize_description(text, "Electrical components")
        assert normalized == text
        attributes = extract_attributes(text, "Electrical components")["attributes"]
        assert attributes["model_number"]["value"] == model
        assert "voltage" not in attributes


def test_explicit_full_bearing_model_retains_its_written_suffix():
    attributes = extract_attributes("DGBB MODEL 6205-2RS C3", "Bearings")["attributes"]
    assert attributes["model_number"]["value"] == "6205-2RS"
    assert not attributes["model_number"]["ambiguous"]
    assert attributes["seal_suffix"]["value"] == "2RS"
    assert attributes["clearance_suffix"]["value"] == "C3"
    assert "dimensions" not in attributes


def test_safe_si_prefix_case_and_no_decimal_comma_guess():
    milli = extract_attributes("CONTACTOR 25mA", "Electrical components")["attributes"]["current"]
    mega = extract_attributes("CONTACTOR 25MA", "Electrical components")["attributes"]["current"]
    assert milli["value"] == "0.025" and mega["value"] == "25000000"
    result = extract_attributes("MOTOR 7,5 kW", "Motors")
    assert "power_rating" not in result["attributes"]
    assert "decimal_comma_or_list_ambiguous" in result["warnings"]
    for unit in ["ma", "Ma", "mv", "Mv", "mw", "Mw"]:
        text = "CONTACTOR 25" + unit
        normalized = normalize_description(text, "Electrical components")
        assert normalize_description(normalized, "Electrical components") == normalized
        attrs = extract_attributes(text, "Electrical components")
        assert "current" not in attrs["attributes"] and "voltage" not in attrs["attributes"] and "power_rating" not in attrs["attributes"]
        assert "ambiguous_si_prefix_casing" in attrs["warnings"]
