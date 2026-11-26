"""Category-aware regex extraction. Every candidate carries original evidence.

An attribute with distinct values is ambiguous: its value is null, with all
observed candidates retained. Unknown attributes are omitted, never guessed.
"""

import json
import re

from backend.services.normalization import category_family, normalized_trace, resolve_category
from backend.services.units import NUMBER, UNITS, convert_quantity, decimal_text, parse_number


class AttributeCollector:
    def __init__(self, trace, category=None):
        self.trace = trace
        self.category = category
        self.candidates = {}
        self.warnings = []

    def add(self, name, value, unit, match, *, allow_protected=False, **qualifiers):
        evidence = self.trace.evidence(match)
        if name != "model_number" and not allow_protected and any(start < evidence["end"] and end > evidence["start"] for start, end in self.trace.protected):
            return
        candidate = {"value": value, "unit": unit, **qualifiers, "evidence": [evidence]}
        group = self.candidates.setdefault(name, [])
        signature = {key: val for key, val in candidate.items() if key != "evidence"}
        for existing in group:
            if {key: val for key, val in existing.items() if key != "evidence"} == signature:
                if candidate["evidence"][0] not in existing["evidence"]:
                    existing["evidence"].extend(candidate["evidence"])
                return
        group.append(candidate)

    def literal(self, name, pattern, value=None, unit=None, **qualifiers):
        for match in re.finditer(pattern, self.trace.text):
            result = value(match) if callable(value) else value if value is not None else match.group(0)
            self.add(name, result, unit, match, **qualifiers)

    def quantities(self, name, dimension, pattern=None):
        aliases = sorted([u for u, definition in UNITS.items() if definition[0] == dimension], key=len, reverse=True)
        pattern = pattern or rf"(?<![\w.,/-])(?P<number>{NUMBER})\s*(?P<unit>{'|'.join(re.escape(u) for u in aliases)})\b"
        for match in re.finditer(pattern, self.trace.text):
            if self.ambiguous_number(match, "number", name):
                continue
            if dimension in ("voltage", "frequency", "current", "power") and "/" in match['number']:
                self.warnings.append(f"slash_separated_rating_requires_review:{name}")
                continue
            try:
                value, unit = convert_quantity(match['number'], match['unit'], dimension)
                self.add(name, value, unit, match)
            except ValueError:
                self.warnings.append(f"invalid_numeric_value:{name}")

    def ambiguous_number(self, match, group, name):
        """Never take the tail of a range, tolerance or comma expression alone."""
        before = self.trace.text[max(0, match.start(group) - 80):match.start(group)]
        after = self.trace.text[match.end(group):]
        if re.search(r"\d\s*(?:,|-|TO|±|\+/-)\s*$", before) or re.match(r"\s*,\s*\d", after):
            self.warnings.append(f"ambiguous_numeric_notation:{name}")
            return True
        return False

    def finish(self):
        attributes = {}
        for name, candidates in self.candidates.items():
            if len(candidates) == 1:
                attributes[name] = {**candidates[0], "ambiguous": False}
            else:
                attributes[name] = {"value": None, "unit": None, "ambiguous": True, "candidates": candidates}
                self.warnings.append(f"ambiguous_attribute:{name}")
        return {"attributes": attributes, "warnings": sorted(set(self.warnings))}


def _materials(collector):
    collector.literal("material_grade", r"\bSS\s*(?:304L?|316L?)\b", lambda m: re.sub(r"\s+", "", m[0]))
    collector.literal("material_type", r"\b(?:SS\s*(?:304L?|316L?)|STAINLESS STEEL)\b", "STAINLESS STEEL")
    for name in ("CARBON STEEL", "CAST STEEL", "CAST IRON", "COPPER", "ALUMINIUM"):
        collector.literal("material_type", r"\b" + name + r"\b", name)
    collector.literal("material_standard", r"\b(?:ASTM\s+)?A(?:106|312|53)\b", lambda m: m[0])
    collector.literal("standard_grade", r"\bTP(?:304L?|316L?)\b")
    collector.literal("material_grade", r"\bGRADE\s*\.?\s*(B|8\.8|10\.9)\b", lambda m: m[1])
    for match in re.finditer(r"\bSS\s*(304L?|316L?)\s*/\s*(304L?|316L?)\b", collector.trace.text):
        for group in (1, 2):
            collector.add("material_grade", "SS" + match[group], None, match)


def _nominal_sizes(collector):
    for match in re.finditer(rf"\bNPS\s*({NUMBER})(?![\d.,/])", collector.trace.text):
        try:
            # A nominal inch designation is NOT an actual inch diameter.
            value = decimal_text(parse_number(match[1]))
            collector.add("nominal_size", value, None, match, system="NPS", meaning="nominal_designation")
        except ValueError:
            collector.warnings.append("invalid_numeric_value:nominal_size")
    collector.literal("nominal_size", r"\bDN\s*(\d+)\b", lambda m: m[1], system="DN", meaning="nominal_designation")
    # Unqualified inch sizes are retained separately instead of being called NPS.
    if not re.search(r"\bNPS\b", collector.trace.text):
        for match in re.finditer(rf"(?<![\w./-])({NUMBER})\s*(?:IN\b|\")", collector.trace.text):
            collector.add("unspecified_size", match[1], "in", match, meaning="size_role_unspecified")
            collector.warnings.append("inch_size_not_explicitly_identified_as_nominal_or_actual")


def extract_fasteners(collector):
    for pattern, value in [
        (r"\bHEX[- ]+BOLT\b", "HEX BOLT"),
        (r"\bSOCKET[- ]+HEAD[- ]+CAP[- ]+SCREW\b", "SOCKET HEAD CAP SCREW"),
        (r"\bHEX[- ]+NUT\b", "HEX NUT"),
    ]:
        collector.literal("product_type", pattern, value)
    if "product_type" not in collector.candidates:
        collector.literal("product_type", r"\b(?:BOLT|NUT|SCREW)\b")
    collector.literal("thread_diameter", r"\bM(\d+(?:\.\d+)?)(?![\w.,])", lambda m: decimal_text(parse_number(m[1])), unit="mm", meaning="metric_nominal_thread_diameter")
    # P1.75 and explicit PITCH are metric-thread pitch designations in this context.
    for match in re.finditer(rf"\b(?:PITCH\s*[=:]?\s*|P)({NUMBER})\s*(MM|CM|IN)?\b", collector.trace.text):
        if collector.ambiguous_number(match, 1, "thread_pitch"):
            continue
        unit = match[2]
        if not unit and not re.search(r"\bM\d", collector.trace.text):
            collector.warnings.append("thread_pitch_unit_missing")
            continue
        try:
            value, unit = convert_quantity(match[1], unit or "MM", "length")
            collector.add("thread_pitch", value, unit, match)
        except ValueError:
            collector.warnings.append("invalid_numeric_value:thread_pitch")
    # Only a physical unit at the end makes a two-part metric dimension a length.
    for match in re.finditer(rf"\bM\d+(?:\.\d+)?\s*X\s*({NUMBER})(?:\s*X\s*({NUMBER}))?\s*(MM|CM|IN)\b", collector.trace.text):
        if collector.category == "Nuts":
            continue
        try:
            value, unit = convert_quantity(match[2] or match[1], match[3], "length")
            collector.add("length", value, unit, match)
            if match[2]:
                pitch, pitch_unit = convert_quantity(match[1], "MM", "length")
                collector.add("thread_pitch", pitch, pitch_unit, match)
        except ValueError:
            collector.warnings.append("invalid_fastener_dimensions")
    collector.quantities("length", "length", rf"\bLENGTH\s*[=:]?\s*(?P<number>{NUMBER})\s*(?P<unit>MM|CM|M|IN)\b")
    if re.search(r"\bM\d+(?:\.\d+)?\s*X\s*\d", collector.trace.text) and "length" not in collector.candidates:
        collector.warnings.append("unqualified_metric_dimension_not_assumed_to_be_length_or_pitch")
    collector.literal("strength_class", r"\b(?:GRADE|CLASS)\s*(8\.8|10\.9|8|10)\b", lambda m: m[1])


def extract_pipes(collector):
    collector.literal("product_type", r"\bSEAMLESS PIPE\b", "SEAMLESS PIPE")
    collector.literal("product_type", r"\bELECTRIC RESISTANCE WELDED PIPE\b", "ELECTRIC RESISTANCE WELDED PIPE")
    _nominal_sizes(collector)
    collector.literal("schedule", r"\bSCH(\d+S?)\b", lambda m: "SCH" + m[1])
    for match in re.finditer(r"\bSCH(\d+S?)\s*/\s*(\d+S?)\b", collector.trace.text):
        for group in (1, 2):
            collector.add("schedule", "SCH" + match[group], None, match)
    # OD is physical; it is never inferred from NPS or DN.
    collector.quantities("outside_diameter", "length", rf"\b(?:OD|OUTSIDE DIAMETER)\s*[=:]?\s*(?P<number>{NUMBER})\s*(?P<unit>MM|CM|IN)\b")


def extract_valves(collector):
    for name in ("BALL", "GATE", "SWING CHECK", "CHECK", "BUTTERFLY", "GLOBE"):
        # Avoid counting CHECK VALVE again inside SWING CHECK VALVE.
        prefix = r"(?<!SWING )" if name == "CHECK" else ""
        collector.literal("valve_type", prefix + r"\b" + name.replace(" ", r"[- ]+") + r"[- ]+VALVE\b", name + " VALVE")
    _nominal_sizes(collector)
    collector.literal("pressure_class", r"\bPN(\d+)\b", lambda m: m[1], system="PN", meaning="rating_designation_not_measured_pressure")
    for match in re.finditer(r"\b(ASME\s+)?CLASS\s*(\d+)\b", collector.trace.text):
        collector.add("pressure_class", match[2], None, match, system="ASME" if match[1] else "CLASS_STANDARD_UNSPECIFIED", meaning="rating_designation_not_measured_pressure")
        if not match[1]:
            collector.warnings.append("pressure_class_standard_not_explicit")
    for match in re.finditer(r"\b(ASME\s+)?CLASS\s*(\d+)\s*/\s*(\d+)\b", collector.trace.text):
        for group in (2, 3):
            collector.add("pressure_class", match[group], None, match, system="ASME" if match[1] else "CLASS_STANDARD_UNSPECIFIED", meaning="rating_designation_not_measured_pressure")


def extract_bearings(collector):
    collector.literal("bearing_type", r"\bDEEP[- ]+GROOVE[- ]+BALL[- ]+BEARING\b", "DEEP GROOVE BALL BEARING")
    explicit_model = r"\b(?:MODEL(?:\s+NO\.?)?|P/N)\s*[:=#]?\s*([A-Z0-9][A-Z0-9./-]*)"
    if re.search(explicit_model, collector.trace.text):
        collector.literal("model_number", explicit_model, lambda m: m[1])
    else:
        collector.literal("model_number", r"\b(?:6205|6206)\b")
    for match in re.finditer(r"\b(?:6205|6206)-(2RS|ZZ)\b", collector.trace.text):
        collector.add("seal_suffix", match[1], None, match, allow_protected=True)
    collector.literal("seal_suffix", r"\b(?:2RS|ZZ)\b")
    collector.literal("clearance_suffix", r"\b(?:C3|CN)\b")
    for match in re.finditer(rf"(?<![\w.,/-])(?P<sequence>{NUMBER}(?:\s*X\s*{NUMBER}){{2,}})\s*(?P<unit>MM|CM|IN)\b", collector.trace.text):
        try:
            values = [convert_quantity(number, match["unit"], "length")[0] for number in re.split(r"\s*X\s*", match["sequence"])]
            # Store the explicit sequence, not an assumed manufacturer interpretation.
            collector.add("dimensions", values, "mm", match, order="as_written")
            if len(values) != 3:
                collector.warnings.append("nonstandard_bearing_dimension_count")
        except ValueError:
            collector.warnings.append("invalid_bearing_dimensions")


def _electrical_ratings(collector):
    for name, dimension in [("power_rating", "power"), ("voltage", "voltage"), ("frequency", "frequency")]:
        collector.quantities(name, dimension)
    # 230/400 V explicitly supplies two values; do not discard the first.
    for match in re.finditer(rf"(?<![\w./-])({NUMBER})\s*/\s*({NUMBER})\s*(V|KV)\b", collector.trace.text):
        for group in (1, 2):
            try:
                value, unit = convert_quantity(match[group], match[3], "voltage")
                collector.add("voltage", value, unit, match)
            except ValueError:
                collector.warnings.append("invalid_numeric_value:voltage")
    collector.literal("supply_type", r"\b(?:AC|DC)\b")
    collector.literal("supply_type", r"\bV(AC|DC)\b", lambda m: m[1])


def extract_motors(collector):
    collector.literal("product_type", r"\bINDUCTION MOTOR\b", "INDUCTION MOTOR")
    _electrical_ratings(collector)
    collector.quantities("rpm", "speed")
    collector.literal("phase", r"\b(1|3)\s+PHASE\b", lambda m: m[1])
    collector.literal("poles", r"\b(\d+)\s+POLE\b", lambda m: m[1])
    collector.literal("efficiency_class", r"\bIE[1-5]\b")
    collector.literal("mounting", r"\bB[35]\b")
    collector.literal("ingress_protection", r"\bIP\d{2}\b")


def extract_pumps(collector):
    collector.literal("pump_type", r"\bCENTRIFUGAL PUMP\b", "CENTRIFUGAL PUMP")
    collector.literal("pump_type", r"\bEXTERNAL GEAR PUMP\b", "EXTERNAL GEAR PUMP")
    collector.quantities("flow_rate", "flow")
    collector.quantities("head", "length", rf"\bHEAD\s*[=:]?\s*(?P<number>{NUMBER})\s*(?P<unit>MM|CM|M)\b")
    # Common explicit wording: '20 m head'.
    collector.quantities("head", "length", rf"(?<![\w./-])(?P<number>{NUMBER})\s*(?P<unit>MM|CM|M)\s+HEAD\b")
    collector.quantities("power_rating", "power")
    collector.quantities("differential_pressure", "pressure", rf"\b(?:DIFFERENTIAL PRESSURE|DP)\s*(?P<number>{NUMBER})\s*(?P<unit>BAR|KPA|MPA)\b")


def extract_electrical(collector):
    for name in ("POWER CABLE", "MINIATURE CIRCUIT BREAKER", "CONTACTOR"):
        collector.literal("component_type", r"\b" + name + r"\b", name)
    _electrical_ratings(collector)
    # kA adjacent to circuit breakers is not silently labelled rated current.
    collector.quantities("current", "current", rf"(?<![\w./-])(?P<number>{NUMBER})\s*(?P<unit>A|MILLIAMPERE|MEGAAMPERE)\b")
    ka_pattern = rf"(?<![\w.,/-])(?P<number>{NUMBER})\s*(?P<unit>KA)\b"
    if re.search(r"\b(?:MINIATURE CIRCUIT BREAKER|BREAKING CAPACITY)\b", collector.trace.text):
        collector.quantities("breaking_capacity", "current", ka_pattern)
    elif re.search(ka_pattern, collector.trace.text):
        collector.warnings.append("current_rating_role_unspecified")
    collector.literal("model_number", r"\b(?:MODEL(?:\s+NO\.?)?|P/N)\s*[:=#]?\s*([A-Z0-9][A-Z0-9./-]*)", lambda m: m[1])
    collector.literal("trip_curve", r"\b([BCD])[- ]+CURVE\b", lambda m: m[1])
    collector.literal("trip_curve", r"\bCURVE\s+([BCD])\b", lambda m: m[1])
    collector.literal("utilization_category", r"\bAC-?3\b", lambda m: m[0].replace("-", ""))
    collector.quantities("conductor_area", "area")
    collector.literal("core_count", r"\b(\d+)\s*(?:CORE|C)\b", lambda m: m[1])
    collector.literal("pole_count", r"\b(\d+)[- ]*(?:POLE|P)\b", lambda m: m[1])


EXTRACTORS = {"Fasteners": extract_fasteners, "Pipes": extract_pipes, "Valves": extract_valves,
              "Bearings": extract_bearings, "Motors": extract_motors, "Pumps": extract_pumps,
              "Electrical components": extract_electrical}


def extract_attributes(description: str, category: str | None = None) -> dict:
    chosen, warnings = resolve_category(description, category)
    collector = AttributeCollector(normalized_trace(description, chosen), chosen)
    collector.warnings.extend(warnings)
    if re.search(r"\d\s*,\s*\d", description):
        collector.warnings.append("decimal_comma_or_list_ambiguous")
    if re.search(r"(?<![\w./-])" + NUMBER + r"\s*(?:ma|Ma|mv|Mv|mw|Mw)\b", description):
        collector.warnings.append("ambiguous_si_prefix_casing")
    if re.search(r"\b(?:\d+\s*)?\d+/0\b", description):
        collector.warnings.append("invalid_fraction_denominator")
    family = category_family(chosen)
    if family in EXTRACTORS and "category_description_mismatch" not in warnings:
        _materials(collector)
        EXTRACTORS[family](collector)
    if not collector.candidates:
        collector.warnings.append("no_supported_attributes_found")
    result = collector.finish()
    # Verify that extraction has not created any unserializable or NaN values.
    json.dumps(result, allow_nan=False)
    return result
