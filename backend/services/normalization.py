"""Deterministic text rules with an offset map back to the original description."""

from dataclasses import dataclass
import re
import unicodedata

from backend.services.units import NUMBER

NORMALIZATION_VERSION = "2.0.1"

CATEGORY_ALIASES = {
    "BOLT": "Bolts", "BOLTS": "Bolts", "SCREW": "Bolts", "SCREWS": "Bolts",
    "NUT": "Nuts", "NUTS": "Nuts", "FASTENER": "Fasteners", "FASTENERS": "Fasteners",
    "PIPE": "Pipes", "PIPES": "Pipes", "PIPING": "Pipes",
    "VALVE": "Valves", "VALVES": "Valves", "BEARING": "Bearings", "BEARINGS": "Bearings",
    "MOTOR": "Motors", "MOTORS": "Motors", "ELECTRIC MOTORS": "Motors",
    "PUMP": "Pumps", "PUMPS": "Pumps", "ELECTRICAL": "Electrical components",
    "ELECTRICAL COMPONENT": "Electrical components", "ELECTRICAL COMPONENTS": "Electrical components",
}
UOM_ALIASES = {
    **dict.fromkeys(["EA", "EACH", "NO", "NOS", "PC", "PCS", "PIECE", "PIECES"], "ea"),
    "M": "m", "METRE": "m", "METRES": "m", "METER": "m", "METERS": "m",
    "MM": "mm", "MILLIMETRE": "mm", "MILLIMETER": "mm", "CM": "cm",
    "KG": "kg", "KILOGRAM": "kg", "G": "g", "L": "L", "LITRE": "L", "LITER": "L",
    "SET": "set", "SETS": "set",
}
PRODUCT_HINTS = {
    "Bolts": r"\b(?:BOLT|BLT|SCREW|SHCS)S?\b",
    "Nuts": r"\bNUTS?\b", "Pipes": r"\bPIPES?\b",
    "Valves": r"\b(?:VALVE|VLV)S?\b", "Bearings": r"\b(?:BEARING|DGBB)S?\b",
    "Motors": r"\b(?:MOTOR|MTR)S?\b", "Pumps": r"\bPUMPS?\b",
    "Electrical components": r"\b(?:CABLE|CBL|MCB|CIRCUIT[- ]BREAKER|CONTACTOR|CNTR)S?\b",
}
ABBREVIATIONS = {
    "Fasteners": {"BLT": "BOLT", "SHCS": "SOCKET HEAD CAP SCREW", "THD": "THREAD", "CS": "CARBON STEEL", "GR": "GRADE", "CL": "CLASS", "ZN": "ZINC", "PLTD": "PLATED"},
    "Pipes": {"SMLS": "SEAMLESS", "CS": "CARBON STEEL", "ERW": "ELECTRIC RESISTANCE WELDED", "GR": "GRADE", "PE": "PLAIN ENDS"},
    "Valves": {"VLV": "VALVE", "CHK": "CHECK", "STL": "STEEL", "FB": "FULL BORE", "FLGD": "FLANGED", "RF": "RAISED FACE", "CL": "CLASS"},
    "Bearings": {"DGBB": "DEEP GROOVE BALL BEARING"},
    "Motors": {"IND": "INDUCTION", "MTR": "MOTOR"},
    "Pumps": {"CENT": "CENTRIFUGAL", "EXT": "EXTERNAL", "CI": "CAST IRON"},
    "Electrical components": {"PWR": "POWER", "CBL": "CABLE", "CU": "COPPER", "UNARMD": "UNARMOURED", "SQMM": "MM2", "CNTR": "CONTACTOR"},
}


def category_family(category: str | None) -> str | None:
    return "Fasteners" if category in ("Bolts", "Nuts", "Fasteners") else category


def normalize_category(value: str | None) -> str | None:
    key = " ".join(unicodedata.normalize("NFC", value or "").upper().split())
    return CATEGORY_ALIASES.get(key)


def normalize_uom(value: str | None) -> str | None:
    key = " ".join(unicodedata.normalize("NFC", value or "").upper().split()).rstrip(".")
    return UOM_ALIASES.get(key)


def resolve_category(description: str, category: str | None) -> tuple[str | None, list[str]]:
    """Trust a known source category; flag contradictory product words."""
    source = normalize_category(category)
    text = unicodedata.normalize("NFC", description).upper()
    hints = [name for name, pattern in PRODUCT_HINTS.items() if re.search(pattern, text)]
    warnings = []
    if category and source is None:
        warnings.append("unrecognized_source_category")
    if source:
        if hints and (category_family(source) not in {category_family(hint) for hint in hints}
                      or source in ("Bolts", "Nuts") and any(hint in ("Bolts", "Nuts") and hint != source for hint in hints)):
            warnings.append("category_description_mismatch")
        if len({category_family(hint) for hint in hints}) > 1:
            warnings.append("multiple_product_families_in_description")
        return source, warnings
    if len(hints) == 1:
        return hints[0], warnings
    warnings.append("ambiguous_category" if hints else "unknown_category")
    return None, warnings


@dataclass
class TrackedText:
    """Each normalized character remembers its original source character range."""
    source: str
    text: str
    offsets: list[tuple[int, int]]
    protected: tuple[tuple[int, int], ...] = ()

    def replace(self, pattern: str, replacement) -> None:
        parts, offsets, last = [], [], 0
        for match in re.finditer(pattern, self.text):
            mapped = self.offsets[match.start():match.end()]
            if any(start < max(p[1] for p in mapped) and end > min(p[0] for p in mapped) for start, end in self.protected):
                continue
            parts.append(self.text[last:match.start()])
            offsets.extend(self.offsets[last:match.start()])
            value = replacement(match) if callable(replacement) else match.expand(replacement)
            span = self.offsets[match.start():match.end()]
            original = (min(p[0] for p in span), max(p[1] for p in span))
            parts.append(value)
            offsets.extend([original] * len(value))
            last = match.end()
        parts.append(self.text[last:])
        offsets.extend(self.offsets[last:])
        self.text, self.offsets = "".join(parts), offsets

    def evidence(self, match) -> dict:
        span = self.offsets[match.start():match.end()]
        start, end = min(p[0] for p in span), max(p[1] for p in span)
        return {"field": "description", "text": self.source[start:end], "start": start, "end": end,
                "normalized_text": match.group(0)}


def normalized_trace(description: str, category: str | None = None) -> TrackedText:
    """Normalize spelling/spacing without removing technical separators."""
    if not isinstance(description, str) or not description.strip():
        raise ValueError("A nonempty description is required")
    chars, spans = [], []
    fractions = {"½": "1/2", "¼": "1/4", "¾": "3/4", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8"}
    index = 0
    while index < len(description):
        end = index + 1
        while end < len(description) and unicodedata.combining(description[end]):
            end += 1
        value = unicodedata.normalize("NFC", description[index:end])
        if value in fractions:
            value = (" " if index and description[index - 1].isdigit() else "") + fractions[value]
        value = value.translate(str.maketrans({"²": "2", "³": "3", "×": " X ", "✕": " X ", "–": "-", "—": "-", "−": "-", "‑": "-", "’": "'", "“": '"', "”": '"'}))
        chars.append(value)
        spans.extend([(index, end)] * len(value))
        index = end
    protected = tuple(m.span(1) for m in re.finditer(r"\b(?:MODEL(?:\s+NO\.?)?|P/N)\s*[:=#]?\s*([A-Z0-9][A-Z0-9./-]*)", description, re.IGNORECASE))
    trace = TrackedText(description, "".join(chars), spans, protected)
    # Preserve case-sensitive SI prefixes BEFORE uppercasing everything else.
    prefixes = {"mA": "MILLIAMPERE", "MA": "MEGAAMPERE", "mV": "MILLIVOLT", "MV": "MEGAVOLT", "mW": "MILLIWATT", "MW": "MEGAWATT"}
    trace.replace(r"(?<![\w./-])(" + NUMBER + r")\s*(mA|MA|mV|MV|mW|MW)\b", lambda m: m[1] + " " + prefixes[m[2]])
    # 'ma'/'Ma' is neither the written mA nor MA symbol. Preserve that unknown
    # casing, otherwise uppercasing it would create a new, false mega-unit rule
    # on the next normalization pass.
    unclear_units = [m.span(1) for m in re.finditer(r"(?<![\w./-])" + NUMBER + r"\s*(ma|Ma|mv|Mv|mw|Mw)\b", description)]
    upper, upper_spans = [], []
    for char, span in zip(trace.text, trace.offsets):
        value = char if any(start <= span[0] and span[1] <= end for start, end in unclear_units) else char.upper()
        upper.append(value)
        upper_spans.extend([span] * len(value))
    trace.text, trace.offsets = "".join(upper), upper_spans
    chosen = normalize_category(category) or resolve_category(description, None)[0]
    family = category_family(chosen)
    if family in ("Fasteners", "Pipes"):
        trace.replace(r"\bGR(?=\d)", "GRADE ")
    if family in ("Fasteners", "Valves"):
        trace.replace(r"\bCL(?=\d)", "CLASS ")
    for short, full in ABBREVIATIONS.get(family, {}).items():
        trace.replace(r"\b" + short + r"\b\.?", full + " ")
    trace.replace(r"\b(?:SS|STAINLESS\s+STEEL)\s*[- ]?\s*(304L?|316L?)\b", r"SS\1")
    if family == "Pipes":
        trace.replace(r"\b(?:SCH(?:EDULE)?)\s*[- ]?\s*(\d+S?)\b", r"SCH\1")
        trace.replace(r"\bNPS\s*(\d+(?:\s+\d+/\d+|/\d+|\.\d+)?)\b", r"NPS \1")
    if family == "Valves":
        trace.replace(r"\b(?:PN)\s*[- ]?\s*(\d+)\b", r"PN\1")
        trace.replace(r"\b(?:CLASS)\s*[- ]?\s*(\d+)\b", r"CLASS \1")
    if family in ("Pipes", "Valves"):
        trace.replace(r"\bDN\s*[- ]?\s*(\d+)\b", r"DN\1")
    if family == "Motors":
        trace.replace(r"\b(\d+)\s*-?\s*PH(?:ASE)?\b", r"\1 PHASE")
        trace.replace(r"\b(\d+)\s*-?\s*P(?:OLE)?\b", r"\1 POLE")
    if family == "Pumps":
        trace.replace(r"\bQ(?=\d)", "FLOW ")
        trace.replace(r"\bH(?=\d)", "HEAD ")
    if family == "Electrical components":
        trace.replace(r"\bMCB\b(?!\s+MINIATURE)", "MINIATURE CIRCUIT BREAKER")
    trace.replace(r"\bM3\s*/\s*(?:HR|HOUR|H)\b", "M3/H")
    trace.replace(r"\bL\s*/\s*(?:MINUTE|MIN)\b", "L/MIN")
    trace.replace(r"\bL\s*/\s*(?:SECOND|SEC|S)\b", "L/S")
    trace.replace(r"\bMILLIMET(?:ER|RE)S?\b", "MM")
    trace.replace(r"\bCENTIMET(?:ER|RE)S?\b", "CM")
    trace.replace(r"\bMET(?:ER|RE)S?\b", "M")
    trace.replace(r"\bINCH(?:ES)?\b", "IN")
    trace.replace(r"(?<=\d)\s*(KV|V)(AC|DC)\b", r" \1 \2")
    prefix = r"M?" if family == "Fasteners" else ""
    # Only standalone dimensions, never an embedded model token such as AX12X50.
    trace.replace(r"(?<![\w./-])(" + prefix + NUMBER + r"(?:\s*X\s*" + NUMBER + r")+)",
                  lambda match: re.sub(r"\s*X\s*", " X ", match[1]))
    # Only standalone quantities: AB12M is an identifier, not 12 metres.
    trace.replace(r"(?<![\w./-])(" + NUMBER + r")\s*(MM2|M3/H|L/MIN|L/S|MM|CM|KW|KV|KA|KHZ|HZ|RPM|BAR|KPA|MPA|IN|M|V|W|A)(?=\b)", r"\1 \2")
    trace.replace(r"\s*;\s*", " ; ")
    trace.replace(r"\s+", " ")
    trace.replace(r"^ +| +$", "")
    return trace


def normalize_description(description: str, category: str | None = None) -> str:
    return normalized_trace(description, category).text
