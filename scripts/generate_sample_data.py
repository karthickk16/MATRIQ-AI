"""Recreate authored SYNTHETIC CSV fixtures; no actual CPSE data is used.

Run from the project root, then run build_sample_workbook.mjs for the XLSX.
"""

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
COLUMNS = ["source_cpse", "source_material_code", "description", "category", "uom"]

# Each family has A/B/C equivalent variants and D/E specification conflicts.
# Equivalence is an authored fixture assumption, not an engineering approval.
FAMILIES = [
    ("Bolts", "ea", [
        "Hex bolt M12 x 50 mm SS304 full thread",
        "HEX BLT M12X50 SS 304 FULL THD",
        "  hex bolt  m12 x 50 MM / ss304 / full-thread  ",
        "Hex bolt M12 x 50 mm SS316 full thread",
        "Hex bolt M12 x 60 mm SS304 full thread",
    ], "Stainless steel grade SS304 versus SS316", "Bolt length 50 mm versus 60 mm"),
    ("Bolts", "ea", [
        "Hex bolt M16 x 80 mm carbon steel grade 8.8 zinc plated",
        "HEX BLT M16X80 CS GR8.8 ZN PLTD",
        "hex-bolt; M16 x 80mm; carbon steel; 8.8; zinc plated",
        "Hex bolt M16 x 80 mm carbon steel grade 10.9 zinc plated",
        "Hex bolt M16 x 100 mm carbon steel grade 8.8 zinc plated",
    ], "Strength grade 8.8 versus 10.9", "Bolt length 80 mm versus 100 mm"),
    ("Bolts", "ea", [
        "Socket head cap screw M8 x 30 mm SS304",
        "SHCS M8X30 SS 304",
        "socket head cap screw / m8 x 30mm / ss304",
        "Socket head cap screw M8 x 30 mm SS316",
        "Socket head cap screw M8 x 40 mm SS304",
    ], "Stainless steel grade SS304 versus SS316", "Screw length 30 mm versus 40 mm"),
    ("Nuts", "ea", [
        "Hex nut M12 SS304 pitch 1.75 mm",
        "HEX NUT M12 SS 304 P1.75",
        "  hex NUT; m12; ss304; pitch=1.75mm  ",
        "Hex nut M12 SS316 pitch 1.75 mm",
        "Hex nut M12 SS304 pitch 1.25 mm",
    ], "Stainless steel grade SS304 versus SS316", "Thread pitch 1.75 mm versus 1.25 mm"),
    ("Nuts", "ea", [
        "Hex nut M16 carbon steel class 8 pitch 2 mm zinc plated",
        "HEX NUT M16 CS CL8 P2 ZN PLTD",
        "hex nut / M16 / carbon steel / class 8 / pitch 2mm / zinc plated",
        "Hex nut M16 carbon steel class 10 pitch 2 mm zinc plated",
        "Hex nut M16 carbon steel class 8 pitch 1.5 mm zinc plated",
    ], "Nut strength class 8 versus 10", "Thread pitch 2 mm versus 1.5 mm"),
    ("Bearings", "ea", [
        "Deep groove ball bearing 6205 2RS C3 25 x 52 x 15 mm",
        "DGBB 6205-2RS C3 25X52X15MM",
        "deep-groove ball bearing; 6205 2RS; c3; 25 x 52 x 15 mm",
        "Deep groove ball bearing 6205 ZZ C3 25 x 52 x 15 mm",
        "Deep groove ball bearing 6205 2RS CN 25 x 52 x 15 mm",
    ], "Seal type 2RS versus metal shields ZZ", "Internal clearance C3 versus CN"),
    ("Bearings", "ea", [
        "Deep groove ball bearing 6206 ZZ CN 30 x 62 x 16 mm",
        "DGBB 6206-ZZ CN 30X62X16MM",
        "DEEP GROOVE BALL BEARING / 6206 ZZ / CN / 30x62x16 mm",
        "Deep groove ball bearing 6206 2RS CN 30 x 62 x 16 mm",
        "Deep groove ball bearing 6206 ZZ C3 30 x 62 x 16 mm",
    ], "Metal shields ZZ versus seals 2RS", "Internal clearance CN versus C3"),
    ("Pipes", "m", [
        "Seamless pipe carbon steel ASTM A106 Gr B NPS 2 SCH40 plain ends",
        "SMLS PIPE CS A106 GR.B 2IN SCH 40 PE",
        "seamless PIPE; carbon steel; ASTM A106 grade B; NPS2; sch40; plain ends",
        "Seamless pipe carbon steel ASTM A106 Gr B NPS 2 SCH80 plain ends",
        "Seamless pipe carbon steel ASTM A106 Gr B NPS 3 SCH40 plain ends",
    ], "Pipe wall schedule SCH40 versus SCH80", "Nominal pipe size NPS 2 versus NPS 3"),
    ("Pipes", "m", [
        "Seamless pipe SS304 ASTM A312 TP304 NPS 1 SCH40S plain ends",
        "SMLS PIPE SS 304 A312 TP304 1IN SCH40S PE",
        "seamless pipe / ss304 / ASTM A312 TP304 / NPS1 / sch 40s / plain ends",
        "Seamless pipe SS316 ASTM A312 TP316 NPS 1 SCH40S plain ends",
        "Seamless pipe SS304 ASTM A312 TP304 NPS 1 SCH80S plain ends",
    ], "Stainless steel grade SS304 versus SS316", "Pipe schedule SCH40S versus SCH80S"),
    ("Pipes", "m", [
        "ERW pipe carbon steel ASTM A53 Gr B NPS 4 SCH40 plain ends",
        "ERW PIPE CS A53 GR.B 4IN SCH 40 PE",
        "erw pipe; carbon steel; ASTM A53 grade B; NPS4; sch40; plain ends",
        "ERW pipe carbon steel ASTM A53 Gr B NPS 4 SCH80 plain ends",
        "ERW pipe carbon steel ASTM A53 Gr B NPS 6 SCH40 plain ends",
    ], "Pipe wall schedule SCH40 versus SCH80", "Nominal pipe size NPS 4 versus NPS 6"),
    ("Valves", "ea", [
        "Ball valve SS304 DN25 PN16 full bore threaded BSP female ends",
        "BALL VLV SS 304 DN25 PN 16 FB BSP-F",
        "ball valve / ss304 / dn25 / pn16 / full-bore / BSP female threaded ends",
        "Ball valve SS304 DN25 PN40 full bore threaded BSP female ends",
        "Ball valve SS316 DN25 PN16 full bore threaded BSP female ends",
    ], "Nominal pressure rating PN16 versus PN40", "Stainless steel grade SS304 versus SS316"),
    ("Valves", "ea", [
        "Gate valve cast steel DN50 ASME Class 150 flanged RF ends",
        "GATE VLV CAST STL DN50 CL150 FLGD RF",
        "gate-valve; cast steel; dn50; ASME class 150; flanged raised-face ends",
        "Gate valve cast steel DN50 ASME Class 300 flanged RF ends",
        "Gate valve cast steel DN80 ASME Class 150 flanged RF ends",
    ], "ASME pressure class 150 versus 300", "Nominal valve size DN50 versus DN80"),
    ("Valves", "ea", [
        "Swing check valve SS316 DN40 PN16 flanged RF ends",
        "SWING CHK VLV SS 316 DN40 PN16 FLGD RF",
        "swing check VALVE / ss316 / DN40 / PN 16 / flanged raised-face ends",
        "Swing check valve SS316 DN40 PN25 flanged RF ends",
        "Swing check valve SS304 DN40 PN16 flanged RF ends",
    ], "Nominal pressure rating PN16 versus PN25", "Stainless steel grade SS316 versus SS304"),
    ("Pumps", "ea", [
        "Centrifugal pump SS304 wetted parts flow 10 m3/h head 20 m bare shaft",
        "CENT PUMP SS 304 WETTED Q10 M3/HR H20M BARE SHAFT",
        "centrifugal PUMP; ss304 wetted parts; 10 m3/h; 20m head; bare-shaft",
        "Centrifugal pump SS316 wetted parts flow 10 m3/h head 20 m bare shaft",
        "Centrifugal pump SS304 wetted parts flow 10 m3/h head 30 m bare shaft",
    ], "Wetted material SS304 versus SS316", "Rated head 20 m versus 30 m"),
    ("Pumps", "ea", [
        "External gear pump cast iron flow 5 m3/h differential pressure 6 bar bare shaft",
        "EXT GEAR PUMP CI Q5 M3/HR DP6BAR BARE SHAFT",
        "external gear pump / cast iron / flow 5m3/h / differential pressure 6bar / bare shaft",
        "External gear pump cast iron flow 5 m3/h differential pressure 10 bar bare shaft",
        "External gear pump cast iron flow 8 m3/h differential pressure 6 bar bare shaft",
    ], "Differential pressure 6 bar versus 10 bar", "Rated flow 5 m3/h versus 8 m3/h"),
    ("Motors", "ea", [
        "Induction motor 7.5 kW 415 V 50 Hz 3 phase 4 pole IE3 B3 IP55",
        "IND MTR 7.5KW 415V 50HZ 3PH 4P IE3 B3 IP55",
        "induction MOTOR / 7.5 kW / 415v / 50 Hz / 3-phase / 4-pole / IE3 / B3 / IP55",
        "Induction motor 7.5 kW 415 V 50 Hz 3 phase 2 pole IE3 B3 IP55",
        "Induction motor 7.5 kW 690 V 50 Hz 3 phase 4 pole IE3 B3 IP55",
    ], "Pole count 4 versus 2", "Rated voltage 415 V versus 690 V"),
    ("Motors", "ea", [
        "Induction motor 15 kW 415 V 50 Hz 3 phase 4 pole IE3 B5 IP55",
        "IND MTR 15KW 415V 50HZ 3PH 4P IE3 B5 IP55",
        "induction motor; 15 kW; 415 V; 50Hz; 3ph; 4pole; IE3; B5; IP55",
        "Induction motor 15 kW 415 V 50 Hz 3 phase 4 pole IE2 B5 IP55",
        "Induction motor 15 kW 415 V 50 Hz 3 phase 4 pole IE3 B3 IP55",
    ], "Efficiency class IE3 versus IE2", "Mounting arrangement B5 versus B3"),
    ("Electrical components", "m", [
        "Power cable copper 4 core x 2.5 mm2 XLPE insulated unarmoured 1.1 kV",
        "PWR CBL CU 4C X 2.5 SQMM XLPE UNARMD 1.1KV",
        "power cable / copper / 4-core x 2.5 mm2 / XLPE / unarmoured / 1.1kV",
        "Power cable copper 4 core x 4 mm2 XLPE insulated unarmoured 1.1 kV",
        "Power cable aluminium 4 core x 2.5 mm2 XLPE insulated unarmoured 1.1 kV",
    ], "Conductor area 2.5 mm2 versus 4 mm2", "Conductor material copper versus aluminium"),
    ("Electrical components", "ea", [
        "MCB miniature circuit breaker 32 A 3 pole C curve 10 kA 415 V AC",
        "MCB 32A 3P C-CURVE 10KA 415VAC",
        "miniature circuit breaker / 32 A / 3-pole / curve C / 10kA / 415 V AC",
        "MCB miniature circuit breaker 32 A 3 pole C curve 6 kA 415 V AC",
        "MCB miniature circuit breaker 32 A 3 pole D curve 10 kA 415 V AC",
    ], "Breaking capacity 10 kA versus 6 kA", "Trip curve C versus D"),
    ("Electrical components", "ea", [
        "Contactor AC3 18 A 3 pole coil 230 V AC 50 Hz",
        "CNTR AC-3 18A 3P COIL230VAC 50HZ",
        "contactor / AC3 / 18 A / 3-pole / coil 230v AC / 50 Hz",
        "Contactor AC3 18 A 3 pole coil 24 V DC",
        "Contactor AC3 25 A 3 pole coil 230 V AC 50 Hz",
    ], "Coil supply 230 V AC 50 Hz versus 24 V DC", "AC3 rated current 18 A versus 25 A"),
]


def main():
    DATA.mkdir(exist_ok=True)
    records = []
    for family_number, (category, unit, descriptions, _, _) in enumerate(FAMILIES, 1):
        units = ["ea", "PCS", "Nos.", "EA", "piece"] if unit == "ea" else ["m", "metre", "MM", "M", "meter"]
        for source_index, description in enumerate(descriptions):
            records.append(dict(zip(COLUMNS, [
                f"CPSE-{'ABCDE'[source_index]}", f"{family_number:06d}", description,
                category, units[source_index],
            ])))
    pd.DataFrame(records, columns=COLUMNS).to_csv(DATA / "sample_materials.csv", index=False, encoding="utf-8")

    # A deliberately small, balanced evaluation subset, covering all 8 categories.
    pairs = []
    for family_number in (1, 4, 6, 8, 11, 14, 16, 19):
        category, _, _, conflict_d, conflict_e = FAMILIES[family_number - 1]
        for right, label, reason in [
            ("B", "equivalent", "Same authored item specifications; abbreviation and unit-alias normalization required"),
            ("D", "conflicting", conflict_d),
            ("C", "equivalent", "Same authored item specifications; case, spacing, punctuation and UOM normalization required"),
            ("E", "conflicting", conflict_e),
        ]:
            pairs.append({
                "pair_id": f"PAIR-{len(pairs) + 1:03d}",
                "left_source_cpse": "CPSE-A", "left_source_material_code": f"{family_number:06d}",
                "right_source_cpse": f"CPSE-{right}", "right_source_material_code": f"{family_number:06d}",
                "authored_label": label, "reason": reason, "category": category,
                "label_origin": "synthetic_author_design_not_ai_prediction",
            })
    pd.DataFrame(pairs).to_csv(DATA / "ground_truth_pairs.csv", index=False, encoding="utf-8")
    print(f"Created {len(records)} synthetic material records and {len(pairs)} authored ground-truth pairs.")


if __name__ == "__main__":
    main()
