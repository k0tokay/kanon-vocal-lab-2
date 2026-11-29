"""Speakers with the high-level body-cover glottis (backend/HighLevelBodyCoverGlottis).

    python3 make_high_level.py [out_dir]     -> one speaker per entry of CANDIDATES

Each is fulkhisa-kanon v1.4.1 with a fifth glottis model appended: a copy of its body-cover
glottis (same static parameters and shapes) under the new type, selected, with the static
parameters 18-33 below. The four other models are unchanged (not selected).
"""
import re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SRC = ROOT / "speakers/fulkhisa-kanon/fulkhisa-kanon-v1-4-1.speaker"
TYPE = "High-level body-cover glottis"

# index: (name, abbr, unit, min, max, default) as in the C++ constructors
PARAMS = {
    18: ("F0 correction gain", "f0_correction", "", 0.0, 1.0, 0.3),
    19: ("Pressure F0 exponent", "pressure_f0_exponent", "", 0.0, 4.0, 0.0),
    20: ("Pressure reference F0", "pressure_reference_f0", "Hz", 50.0, 1000.0, 220.0),
    21: ("Pressure F0 smoothing", "pressure_f0_smoothing", "s", 0.001, 1.0, 0.05),
    22: ("Pressure min ratio", "pressure_min_ratio", "", 0.1, 1.0, 0.5),
    23: ("Pressure max ratio", "pressure_max_ratio", "", 1.0, 4.0, 2.5),
    24: ("Consonant pressure floor", "consonant_pressure_floor", "", 0.0, 2.0, 1.0),
    25: ("Register TA rise", "register_ta_rise", "", -1.0, 1.0, 0.0),
    26: ("Register break F0", "register_break_f0", "Hz", 100.0, 1000.0, 330.0),
    27: ("Register width", "register_width", "st", 0.1, 12.0, 2.0),
    28: ("Register hysteresis", "register_hysteresis", "st", 0.0, 12.0, 0.0),
    29: ("Register time constant", "register_time_constant", "s", 0.001, 0.5, 0.02),
    30: ("Consonant adduction", "consonant_adduction", "", 0.0, 2.0, 1.0),
    31: ("Consonant width", "consonant_width", "", 0.01, 1.0, 0.1),
    32: ("Register LCA rise", "register_lca_rise", "", -1.0, 1.0, 0.0),
    33: ("Register IA rise", "register_ia_rise", "", -1.0, 1.0, 0.0),
}
KEY = {v[1]: k for k, v in PARAMS.items()}

PRESSURE = dict(pressure_f0_exponent=1.5)                       # P0 (F0/220)^1.5, consonants >= P0
CHEST = dict(PRESSURE, register_ta_rise=.145)                   # TA .455 -> .60 around 330 Hz (as the .ges control)
# TA .455 -> .53 and the pressure at most 1.8 x: no period doubling around 380 Hz (stability.py)
CHEST2 = dict(PRESSURE, register_ta_rise=.075, pressure_max_ratio=1.8)
CANDIDATES = {
    "off": {},                                                  # = v1.4.1
    "pressure": PRESSURE,
    "chest-keep": CHEST,
    "chest-keep-2": CHEST2,
}


def param_xml(i, value):
    name, abbr, unit, lo, hi, default = PARAMS[i]
    return (f'        <param index="{i}" name="{name}" abbr="{abbr}" unit="{unit}" min="{lo:.6f}" '
            f'max="{hi:.6f}" default="{default:.6f}" value="{value:.6f}"/>\n')


def make(values: dict, src: Path = SRC) -> str:
    text = src.read_text()
    m = re.search(r'    <glottis_model type="Triangular body-cover glottis".*?</glottis_model>\n', text, re.S)
    block = m.group(0).replace('type="Triangular body-cover glottis"', f'type="{TYPE}"')
    block = re.sub(r'selected="\d"', 'selected="1"', block, count=1)
    block = re.sub(r'\s*<param index="(1[89]|2\d|3[0-3])" [^>]*/>', "", block)       # no stale extras
    extra = "".join(param_xml(i, values.get(PARAMS[i][1], PARAMS[i][5])) for i in sorted(PARAMS))
    block = block.replace("      </static_params>", extra + "      </static_params>", 1)
    text = re.sub(r'(<glottis_model type="[^"]+" selected=")\d(")', r"\g<1>0\2", text)
    return text[:m.end()] + block + text[m.end():]


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    for name, v in CANDIDATES.items():
        unknown = set(v) - set(KEY)
        assert not unknown, unknown
        (out / f"{name}.speaker").write_text(make(v))
        print(out / f"{name}.speaker")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "build/speakers/high-level")
