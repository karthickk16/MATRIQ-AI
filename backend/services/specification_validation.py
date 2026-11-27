"""Compare written specifications, never text scores or inferred equivalences."""

from decimal import Decimal, InvalidOperation

from backend.services.normalization import category_family
from backend.services.units import convert_quantity

# Required for a duplicate suggestion. Optional fields are checked if either
# record contains them, so a known extra specification cannot be ignored.
REQUIRED = {
    "Fasteners": ("product_type", "material_grade", "thread_diameter", "length", "thread_pitch"),
    "Pipes": ("material_type", "nominal_size", "material_grade", "schedule"),
    "Valves": ("valve_type", "nominal_size", "pressure_class", "material_grade"),
    "Bearings": ("bearing_type", "model_number", "seal_suffix", "clearance_suffix"),
    "Motors": ("power_rating", "voltage", "frequency", "rpm", "phase"),
    "Pumps": ("pump_type", "flow_rate", "head", "power_rating"),
    "Electrical components": ("component_type", "voltage", "current", "power_rating", "model_number"),
}
OPTIONAL = {
    "Fasteners": ("material_type", "strength_class"),
    "Pipes": ("product_type", "material_standard", "standard_grade", "outside_diameter"),
    "Valves": ("material_type", "material_standard", "standard_grade"),
    "Bearings": ("dimensions",),
    "Motors": ("product_type", "poles", "efficiency_class", "mounting", "ingress_protection", "supply_type"),
    "Pumps": ("material_grade", "material_type", "differential_pressure"),
    "Electrical components": ("frequency", "supply_type", "breaking_capacity", "conductor_area", "core_count", "pole_count", "trip_curve", "utilization_category"),
}
DIMENSIONS = {
    "thread_diameter": "length", "length": "length", "thread_pitch": "length",
    "outside_diameter": "length", "head": "length", "power_rating": "power",
    "voltage": "voltage", "frequency": "frequency", "rpm": "speed",
    "flow_rate": "flow", "current": "current", "breaking_capacity": "current",
    "differential_pressure": "pressure", "conductor_area": "area",
}


def reliable_category(record):
    category = record.get("normalized_category")
    warnings = record.get("normalization_warnings", [])
    if category_family(category) not in REQUIRED or any(w in warnings for w in (
        "category_description_mismatch", "multiple_product_families_in_description")):
        return None
    return category


def valid_evidence(attribute, record):
    """A selected value needs exact nonempty source snippets, not fabricated data."""
    evidence = attribute.get("evidence")
    source = record.get("description", "")
    return bool(evidence) and all(
        isinstance(e, dict) and e.get("field") == "description"
        and type(e.get("start")) is int and type(e.get("end")) is int
        and 0 <= e["start"] < e["end"] <= len(source)
        and source[e["start"]:e["end"]] == e.get("text") for e in evidence
    )


def canonical_value(name, attribute):
    """Physical quantities can convert; designations and model codes cannot."""
    value, unit = attribute["value"], attribute.get("unit")
    if name in DIMENSIONS:
        aliases = {"mA": "MILLIAMPERE", "mV": "MILLIVOLT", "mW": "MILLIWATT"}
        normalized_unit = aliases.get(unit, str(unit).upper())
        return convert_quantity(str(value), normalized_unit, DIMENSIONS[name])
    if name == "dimensions":
        if not isinstance(value, list) or attribute.get("order") != "as_written":
            raise ValueError("Dimension order is unknown")
        return tuple(convert_quantity(str(v), str(unit).upper(), "length")[0] for v in value), "mm"
    # Categorical designations must not gain a physical unit.
    if unit is not None or not isinstance(value, str):
        raise ValueError("Unsupported designation or unit")
    if name in ("phase", "poles", "core_count", "pole_count"):
        return str(Decimal(value).normalize()), None
    return value, None


def validate_specifications(left, right, *, evidence_validator=valid_evidence):
    left_attrs, right_attrs = left["extracted_attributes"], right["extracted_attributes"]
    lc, rc = reliable_category(left), reliable_category(right)
    family = category_family(lc or rc)
    required = set(REQUIRED.get(family, ()))
    if lc == rc == "Nuts":
        required.discard("length")
    names = required | {name for name in OPTIONAL.get(family, ()) if name in left_attrs or name in right_attrs}
    # Even an unknown category must not hide written material-grade differences.
    names |= {name for name in ("material_grade", "material_type", "material_standard", "standard_grade")
              if name in left_attrs or name in right_attrs}
    result = {"matching_attributes": [], "conflicting_attributes": [], "missing_or_ambiguous_attributes": []}

    def unknown(name, reason, a=None, b=None):
        result["missing_or_ambiguous_attributes"].append({"attribute": name, "reason": reason, "left": a, "right": b})

    if lc is None or rc is None or lc != rc:
        unknown("category", "unknown_or_different_category", lc, rc)
    for name in sorted(names):
        a, b = left_attrs.get(name), right_attrs.get(name)
        if not a or not b or a.get("value") is None or b.get("value") is None or a.get("ambiguous") or b.get("ambiguous"):
            unknown(name, "missing_or_ambiguous", a, b)
            continue
        if not evidence_validator(a, left) or not evidence_validator(b, right):
            unknown(name, "invalid_or_missing_source_evidence", a, b)
            continue
        if name == "material_standard" and any(not str(item.get("value", "")).startswith("ASTM ") for item in (a, b)):
            unknown(name, "unqualified_standard_requires_review", a, b)
            continue
        if name == "product_type" and a["value"] != b["value"] and any(item["value"] in ("BOLT", "NUT", "SCREW") for item in (a, b)):
            unknown(name, "product_subtype_unspecified", a, b)
            continue
        if name == "valve_type" and a["value"] != b["value"] and {a["value"], b["value"]} == {"CHECK VALVE", "SWING CHECK VALVE"}:
            unknown(name, "valve_subtype_unspecified", a, b)
            continue
        # Nominal NPS/DN and ASME/PN/class designations require the same meaning.
        if any(a.get(key) != b.get(key) for key in ("system", "meaning", "order")):
            unknown(name, "incompatible_attribute_meaning", a, b)
            continue
        try:
            av, au = canonical_value(name, a)
            bv, bu = canonical_value(name, b)
        except (ValueError, TypeError, InvalidOperation):
            unknown(name, "incompatible_or_unsupported_units", a, b)
            continue
        if au != bu:
            unknown(name, "incompatible_units", a, b)
            continue
        entry = {"attribute": name, "left": a, "right": b, "comparison_unit": au,
                 "left_comparison_value": av, "right_comparison_value": bv}
        target = "matching_attributes" if av == bv else "conflicting_attributes"
        result[target].append({**entry, "reason": "equal_explicit_values" if av == bv else "different_explicit_values"})
    if not left.get("normalized_uom") or not right.get("normalized_uom") or left["normalized_uom"] != right["normalized_uom"]:
        unknown("uom", "missing_or_incompatible_uom", left.get("normalized_uom"), right.get("normalized_uom"))
    for side, record in (("left", left), ("right", right)):
        if record.get("normalization_warnings"):
            unknown("normalization_warnings", side + "_requires_review", record.get("normalization_warnings") if side == "left" else None,
                    record.get("normalization_warnings") if side == "right" else None)
    return result
