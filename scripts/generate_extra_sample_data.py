"""Create data/extra_materials.csv: 100 more authored SYNTHETIC records.

No actual CPSE, supplier or catalogue data is used. Model numbers such as
CX-32D are invented. The shipped sample_materials.csv and ground_truth_pairs.csv
are left untouched, because evaluation reports are pinned to them.

Each family has one record per fictional source. CPSE-A, CPSE-B and CPSE-C
describe the same item in different writing styles (full, abbreviated, messy);
CPSE-D and CPSE-E each change one written specification. Unlike the first
sample, most families state every specification the matcher requires (thread
pitch, rpm, power, a stainless grade), so they produce clear duplicate
suggestions. Families 25 and 40 deliberately leave one required specification
unstated, so they always need manual review. Equivalence is an authored fixture
assumption, not an engineering approval.

Run from the project root:  .venv\\Scripts\\python.exe scripts/generate_extra_sample_data.py
"""

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "extra_materials.csv"
COLUMNS = ["source_cpse", "source_material_code", "description", "category", "uom"]
FIRST_CODE = 21  # sample_materials.csv uses codes 000001-000020.
UNITS = {
    "ea": ["ea", "PCS", "Nos.", "EA", "piece"],
    "m": ["m", "metre", "M", "meter", "m"],
}

# (category, unit, [A, B, C, D, E], what D changes, what E changes)
FAMILIES = [
    ("Bolts", "ea", [
        "Hex bolt M10 x 1.5 x 40 mm SS316 full thread",
        "HEX BLT M10X1.5X40MM SS 316 FULL THD",
        "hex bolt / m10 x 1.5 x 40 MM / ss316 / full-thread",
        "Hex bolt M10 x 1.5 x 40 mm SS304 full thread",
        "Hex bolt M10 x 1.5 x 50 mm SS316 full thread",
    ], "Stainless steel grade SS316 versus SS304", "Bolt length 40 mm versus 50 mm"),
    ("Bolts", "ea", [
        "Hex bolt M20 x 2.5 x 100 mm carbon steel grade 8.8 hot dip galvanized",
        "HEX BLT M20X2.5X100MM CS GR8.8 HOT DIP GALV",
        "hex-bolt; M20 x 2.5 x 100mm; carbon steel; grade 8.8; hot-dip galvanized",
        "Hex bolt M20 x 2.5 x 100 mm carbon steel grade 10.9 hot dip galvanized",
        "Hex bolt M20 x 2.5 x 120 mm carbon steel grade 8.8 hot dip galvanized",
    ], "Strength grade 8.8 versus 10.9", "Bolt length 100 mm versus 120 mm"),
    ("Bolts", "ea", [
        "Socket head cap screw M6 x 1 x 20 mm SS316",
        "SHCS M6X1X20MM SS 316",
        "socket head cap screw / m6 x 1 x 20 mm / ss316",
        "Socket head cap screw M6 x 1 x 20 mm SS304",
        "Socket head cap screw M6 x 1 x 25 mm SS316",
    ], "Stainless steel grade SS316 versus SS304", "Screw length 20 mm versus 25 mm"),
    ("Nuts", "ea", [
        "Hex nut M10 SS316 pitch 1.5 mm",
        "HEX NUT M10 SS 316 P1.5",
        "  hex NUT; m10; ss316; pitch=1.5mm  ",
        "Hex nut M10 SS304 pitch 1.5 mm",
        "Hex nut M10 SS316 pitch 1.25 mm",
    ], "Stainless steel grade SS316 versus SS304", "Thread pitch 1.5 mm versus 1.25 mm"),
    # No stainless grade is written, so these always need manual review.
    ("Nuts", "ea", [
        "Hex nut M20 carbon steel class 10 pitch 2.5 mm hot dip galvanized",
        "HEX NUT M20 CS CL10 P2.5 HOT DIP GALV",
        "hex nut / M20 / carbon steel / class 10 / pitch 2.5mm / hot-dip galvanized",
        "Hex nut M20 carbon steel class 8 pitch 2.5 mm hot dip galvanized",
        "Hex nut M20 carbon steel class 10 pitch 1.5 mm hot dip galvanized",
    ], "Nut strength class 10 versus 8", "Thread pitch 2.5 mm versus 1.5 mm"),
    ("Pipes", "m", [
        "Seamless pipe SS316 ASTM A312 TP316 NPS 2 SCH10S plain ends",
        "SMLS PIPE SS 316 ASTM A312 TP316 NPS2 SCH10S PE",
        "seamless pipe / ss316 / ASTM A312 TP316 / NPS 2 / sch10s / plain ends",
        "Seamless pipe SS304 ASTM A312 TP304 NPS 2 SCH10S plain ends",
        "Seamless pipe SS316 ASTM A312 TP316 NPS 2 SCH40S plain ends",
    ], "Stainless steel grade SS316 versus SS304", "Pipe schedule SCH10S versus SCH40S"),
    ("Pipes", "m", [
        "Seamless pipe carbon steel ASTM A106 Gr B NPS 6 SCH80 plain ends",
        "SMLS PIPE CS ASTM A106 GR.B NPS6 SCH80 PE",
        "seamless PIPE; carbon steel; ASTM A106 grade B; NPS 6; sch80; plain ends",
        "Seamless pipe carbon steel ASTM A106 Gr B NPS 6 SCH160 plain ends",
        "Seamless pipe carbon steel ASTM A106 Gr B NPS 8 SCH80 plain ends",
    ], "Pipe wall schedule SCH80 versus SCH160", "Nominal pipe size NPS 6 versus NPS 8"),
    ("Pipes", "m", [
        "ERW pipe carbon steel ASTM A53 Gr B NPS 3 SCH40 plain ends",
        "ERW PIPE CS ASTM A53 GR.B NPS3 SCH40 PE",
        "erw pipe; carbon steel; ASTM A53 grade B; NPS 3; sch40; plain ends",
        "ERW pipe carbon steel ASTM A53 Gr B NPS 3 SCH80 plain ends",
        "ERW pipe carbon steel ASTM A53 Gr B NPS 2 SCH40 plain ends",
    ], "Pipe wall schedule SCH40 versus SCH80", "Nominal pipe size NPS 3 versus NPS 2"),
    ("Valves", "ea", [
        "Butterfly valve SS316 DN100 PN16 wafer type",
        "BUTTERFLY VLV SS 316 DN100 PN 16 WAFER",
        "butterfly valve / ss316 / dn100 / pn16 / wafer type",
        "Butterfly valve SS316 DN100 PN10 wafer type",
        "Butterfly valve SS316 DN150 PN16 wafer type",
    ], "Nominal pressure rating PN16 versus PN10", "Nominal valve size DN100 versus DN150"),
    ("Valves", "ea", [
        "Globe valve SS304 DN25 PN40 flanged RF ends",
        "GLOBE VLV SS 304 DN25 PN40 FLGD RF",
        "globe-valve; ss304; dn25; pn 40; flanged raised-face ends",
        "Globe valve SS316 DN25 PN40 flanged RF ends",
        "Globe valve SS304 DN25 PN16 flanged RF ends",
    ], "Stainless steel grade SS304 versus SS316", "Nominal pressure rating PN40 versus PN16"),
    ("Valves", "ea", [
        "Ball valve SS316 DN50 PN40 full bore flanged RF ends",
        "BALL VLV SS 316 DN50 PN 40 FB FLGD RF",
        "ball valve / ss316 / dn50 / pn40 / full-bore / flanged raised-face ends",
        "Ball valve SS316 DN50 PN25 full bore flanged RF ends",
        "Ball valve SS316 DN40 PN40 full bore flanged RF ends",
    ], "Nominal pressure rating PN40 versus PN25", "Nominal valve size DN50 versus DN40"),
    ("Valves", "ea", [
        "Gate valve SS316 DN80 ASME Class 300 flanged RF ends",
        "GATE VLV SS 316 DN80 ASME CL300 FLGD RF",
        "gate-valve; ss316; dn80; ASME class 300; flanged raised-face ends",
        "Gate valve SS316 DN80 ASME Class 150 flanged RF ends",
        "Gate valve SS316 DN100 ASME Class 300 flanged RF ends",
    ], "ASME pressure class 300 versus 150", "Nominal valve size DN80 versus DN100"),
    ("Pumps", "ea", [
        "Centrifugal pump SS316 wetted parts flow 25 m3/h head 40 m 5.5 kW",
        "CENT PUMP SS 316 WETTED 25 M3/H 40M HEAD 5.5KW",
        "centrifugal PUMP; ss316 wetted parts; 25 m3/h; 40m head; 5.5 kW",
        "Centrifugal pump SS304 wetted parts flow 25 m3/h head 40 m 5.5 kW",
        "Centrifugal pump SS316 wetted parts flow 25 m3/h head 50 m 5.5 kW",
    ], "Wetted material SS316 versus SS304", "Rated head 40 m versus 50 m"),
    ("Pumps", "ea", [
        "Centrifugal pump cast iron flow 50 m3/h head 32 m 7.5 kW",
        "CENT PUMP CI 50 M3/H 32M HEAD 7.5KW",
        "centrifugal pump / cast iron / 50 m3/h / 32 m head / 7.5 kW",
        "Centrifugal pump cast iron flow 60 m3/h head 32 m 7.5 kW",
        "Centrifugal pump cast iron flow 50 m3/h head 32 m 11 kW",
    ], "Rated flow 50 m3/h versus 60 m3/h", "Power 7.5 kW versus 11 kW"),
    ("Motors", "ea", [
        "Induction motor 3.7 kW 415 V 50 Hz 3 phase 4 pole 1440 rpm IE2 B3 IP55",
        "IND MTR 3.7KW 415V 50HZ 3 PHASE 4 POLE 1440RPM IE2 B3 IP55",
        "induction motor / 3.7 kW / 415v / 50 Hz / 3 phase / 4 pole / 1440 rpm / IE2 / B3 / IP55",
        "Induction motor 3.7 kW 415 V 50 Hz 3 phase 6 pole 960 rpm IE2 B3 IP55",
        "Induction motor 3.7 kW 415 V 50 Hz 3 phase 4 pole 1440 rpm IE3 B3 IP55",
    ], "Pole count and speed 4 pole 1440 rpm versus 6 pole 960 rpm", "Efficiency class IE2 versus IE3"),
    ("Motors", "ea", [
        "Induction motor 30 kW 415 V 50 Hz 3 phase 4 pole 1475 rpm IE3 B3 IP55",
        "IND MTR 30KW 415V 50HZ 3 PHASE 4 POLE 1475RPM IE3 B3 IP55",
        "induction MOTOR; 30 kW; 415 V; 50Hz; 3 phase; 4 pole; 1475 rpm; IE3; B3; IP55",
        "Induction motor 30 kW 415 V 50 Hz 3 phase 4 pole 1475 rpm IE3 B3 IP65",
        "Induction motor 37 kW 415 V 50 Hz 3 phase 4 pole 1475 rpm IE3 B3 IP55",
    ], "Ingress protection IP55 versus IP65", "Rated power 30 kW versus 37 kW"),
    ("Motors", "ea", [
        "Induction motor 1.5 kW 415 V 50 Hz 3 phase 2 pole 2880 rpm IE3 B5 IP55",
        "IND MTR 1.5KW 415V 50HZ 3 PHASE 2 POLE 2880RPM IE3 B5 IP55",
        "induction motor / 1.5 kW / 415 v / 50 hz / 3 phase / 2 pole / 2880 rpm / IE3 / B5 / IP55",
        "Induction motor 1.5 kW 415 V 50 Hz 3 phase 2 pole 2880 rpm IE3 B3 IP55",
        "Induction motor 2.2 kW 415 V 50 Hz 3 phase 2 pole 2880 rpm IE3 B5 IP55",
    ], "Mounting arrangement B5 versus B3", "Rated power 1.5 kW versus 2.2 kW"),
    ("Electrical components", "ea", [
        "Contactor AC3 32 A 15 kW 3 pole coil 24 V DC Model No. CX-32D",
        "CNTR AC3 32A 15KW 3P COIL 24V DC MODEL NO. CX-32D",
        "contactor / AC3 / 32 A / 15 kW / 3-pole / coil 24 v DC / model no. CX-32D",
        "Contactor AC3 32 A 15 kW 3 pole coil 230 V AC Model No. CX-32A",
        "Contactor AC3 40 A 18.5 kW 3 pole coil 24 V DC Model No. CX-40D",
    ], "Coil supply 24 V DC versus 230 V AC", "Rated current and power 32 A 15 kW versus 40 A 18.5 kW"),
    ("Electrical components", "ea", [
        "Contactor AC3 9 A 4 kW 3 pole coil 230 V AC 50 Hz Model No. CX-09A",
        "CNTR AC3 9A 4KW 3P COIL 230V AC 50HZ MODEL NO. CX-09A",
        "contactor; AC3; 9 A; 4 kW; 3-pole; coil 230 V AC; 50 Hz; model no. CX-09A",
        "Contactor AC3 12 A 5.5 kW 3 pole coil 230 V AC 50 Hz Model No. CX-12A",
        "Contactor AC3 9 A 4 kW 3 pole coil 230 V AC 60 Hz Model No. CX-09A6",
    ], "Rated current and power 9 A 4 kW versus 12 A 5.5 kW", "Coil frequency 50 Hz versus 60 Hz"),
    # No model number or power is written, so these always need manual review.
    ("Electrical components", "ea", [
        "MCB miniature circuit breaker 16 A 1 pole B curve 6 kA 230 V AC",
        "MCB 16A 1P B-CURVE 6KA 230V AC",
        "miniature circuit breaker / 16 A / 1-pole / curve B / 6kA / 230 V AC",
        "MCB miniature circuit breaker 16 A 1 pole C curve 6 kA 230 V AC",
        "MCB miniature circuit breaker 16 A 1 pole B curve 10 kA 230 V AC",
    ], "Trip curve B versus C", "Breaking capacity 6 kA versus 10 kA"),
]


def records():
    rows = []
    for offset, (category, unit, descriptions, _, _) in enumerate(FAMILIES):
        for source_index, description in enumerate(descriptions):
            rows.append(dict(zip(COLUMNS, [
                f"CPSE-{'ABCDE'[source_index]}", f"{FIRST_CODE + offset:06d}", description,
                category, UNITS[unit][source_index],
            ])))
    return rows


def main():
    rows = records()
    pd.DataFrame(rows, columns=COLUMNS).to_csv(OUTPUT, index=False, encoding="utf-8")
    print(f"Created {len(rows)} synthetic material records in {OUTPUT.relative_to(ROOT)}.")


if __name__ == "__main__":
    main()
