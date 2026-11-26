"""Exact, deliberately small unit vocabulary; nominal sizes are never converted."""

from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction
import re

NUMBER = r"(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?|\.\d+)"
# Unit aliases have already been capitalized by description normalization.
# (physical dimension, canonical unit, multiplier)
UNITS = {
    "MM": ("length", "mm", "1"), "CM": ("length", "mm", "10"),
    "M": ("length", "mm", "1000"), "IN": ("length", "mm", "25.4"),
    "W": ("power", "kW", "0.001"), "KW": ("power", "kW", "1"),
    "MILLIWATT": ("power", "kW", "0.000001"), "MEGAWATT": ("power", "kW", "1000"),
    "V": ("voltage", "V", "1"), "KV": ("voltage", "V", "1000"),
    "MILLIVOLT": ("voltage", "V", "0.001"), "MEGAVOLT": ("voltage", "V", "1000000"),
    "A": ("current", "A", "1"), "KA": ("current", "A", "1000"),
    "MILLIAMPERE": ("current", "A", "0.001"), "MEGAAMPERE": ("current", "A", "1000000"),
    "HZ": ("frequency", "Hz", "1"), "KHZ": ("frequency", "Hz", "1000"),
    "RPM": ("speed", "rpm", "1"),
    "M3/H": ("flow", "m3/h", "1"), "L/MIN": ("flow", "m3/h", "0.06"),
    "L/S": ("flow", "m3/h", "3.6"),
    "BAR": ("pressure", "bar", "1"), "KPA": ("pressure", "bar", "0.01"),
    "MPA": ("pressure", "bar", "10"),
    "MM2": ("area", "mm2", "1"),
}


def parse_number(text: str) -> Decimal:
    """Parse decimals, fractions and mixed fractions, without float rounding."""
    text = text.strip()
    if not re.fullmatch(NUMBER, text):
        raise ValueError("Unsupported numeric notation")
    try:
        with localcontext() as context:
            context.prec = 28
            if "/" in text:
                parts = text.split()
                fraction = Fraction(parts[-1])
                return Decimal(parts[0]) + Decimal(fraction.numerator) / Decimal(fraction.denominator) if len(parts) == 2 else Decimal(fraction.numerator) / Decimal(fraction.denominator)
            return Decimal(text)
    except (InvalidOperation, ZeroDivisionError, ValueError) as exc:
        raise ValueError("Invalid numeric value") from exc


def decimal_text(value: Decimal) -> str:
    """JSON values use decimal strings to avoid binary floating-point artifacts."""
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def convert_quantity(value: str, unit: str, dimension: str) -> tuple[str, str]:
    """Convert only explicit physical quantities in the requested dimension."""
    definition = UNITS.get(unit)
    if not definition or definition[0] != dimension:
        raise ValueError("Unsupported or incompatible unit")
    number = parse_number(value)
    if number <= 0:
        raise ValueError("Technical ratings and dimensions must be positive")
    with localcontext() as context:
        context.prec = 28
        return decimal_text(number * Decimal(definition[2])), definition[1]
