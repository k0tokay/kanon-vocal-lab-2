"""Speakers with the high-level body-cover glottis (backend/HighLevelBodyCoverGlottis).

    python3 make_high_level.py [out_dir]     -> one speaker per entry of CANDIDATES

Each is fulkhisa-kanon v1.4.1 with a fifth glottis model appended: a copy of its body-cover
glottis (same static parameters and shapes) under the new type, selected, with the static
parameters 18-51 below. The four other models are unchanged (not selected).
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
    34: ("CT from F0", "ct_from_f0", "", 0.0, 1.0, 0.0),
    35: ("CT fixed", "ct_fixed", "", -1.0, 1.0, -1.0),
    36: ("CT table F0 at 0.0", "ct_table_f0_00", "Hz", 30.0, 1500.0, 120.8),
    37: ("CT table F0 at 0.1", "ct_table_f0_01", "Hz", 30.0, 1500.0, 127.1),
    38: ("CT table F0 at 0.2", "ct_table_f0_02", "Hz", 30.0, 1500.0, 182.5),
    39: ("CT table F0 at 0.3", "ct_table_f0_03", "Hz", 30.0, 1500.0, 234.8),
    40: ("CT table F0 at 0.4", "ct_table_f0_04", "Hz", 30.0, 1500.0, 273.4),
    41: ("CT table F0 at 0.5", "ct_table_f0_05", "Hz", 30.0, 1500.0, 299.0),
    42: ("CT table F0 at 0.6", "ct_table_f0_06", "Hz", 30.0, 1500.0, 324.1),
    43: ("CT table F0 at 0.7", "ct_table_f0_07", "Hz", 30.0, 1500.0, 349.0),
    44: ("CT table F0 at 0.8", "ct_table_f0_08", "Hz", 30.0, 1500.0, 360.2),
    45: ("CT table F0 at 0.9", "ct_table_f0_09", "Hz", 30.0, 1500.0, 373.2),
    46: ("CT table F0 at 1.0", "ct_table_f0_10", "Hz", 30.0, 1500.0, 382.3),
    47: ("CT table pressure exponent", "ct_table_pressure_exponent", "", -2.0, 2.0, 0.2),
    48: ("CT table TA slope", "ct_table_ta_slope", "", -4.0, 4.0, 0.24),
    49: ("CT feedback gain", "ct_feedback_gain", "", 0.0, 4.0, 0.0),
    50: ("CT feedback time constant", "ct_feedback_time_constant", "s", 0.005, 2.0, 0.15),
    51: ("CT feedback limit", "ct_feedback_limit", "", 0.0, 1.0, 0.3),
    52: ("Register PCA rise", "register_pca_rise", "", -1.0, 1.0, 0.0),
    53: ("Register pressure rise", "register_pressure_rise", "", -0.9, 2.0, 0.0),
}
KEY = {v[1]: k for k, v in PARAMS.items()}
BASE = {"f0_control": 12}          # static parameters of the body-cover glottis that a candidate may set

PRESSURE = dict(pressure_f0_exponent=1.5)                       # P0 (F0/220)^1.5, consonants >= P0
CHEST = dict(PRESSURE, register_ta_rise=.145)                   # TA .455 -> .60 around 330 Hz (as the .ges control)
# TA .455 -> .53 and the pressure at most 1.8 x: no period doubling around 380 Hz (stability.py)
CHEST2 = dict(PRESSURE, register_ta_rise=.075, pressure_max_ratio=1.8)
# plan 2: the register also with LCA and IA (register_grid.py)
CHEST3 = dict(CHEST2, register_lca_rise=.15, register_ia_rise=.15)
# plan 1: physiological F0 (strain from the posture), CT from the F0 target by the table, slow feedback
PHYS = dict(CHEST2, f0_control=0.0, ct_from_f0=1.0, ct_feedback_gain=1.0, ct_feedback_time_constant=.15)
CANDIDATES = {
    "off": {},                                                  # = v1.4.1
    "pressure": PRESSURE,
    "chest-keep": CHEST,
    "chest-keep-2": CHEST2,
    "chest-keep-3": CHEST3,
    "phys": PHYS,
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
    for abbr, i in BASE.items():
        if abbr in values:
            block, n = re.subn(rf'(<param index="{i}" [^>]*value=")[^"]*(")', rf"\g<1>{values[abbr]:.6f}\2", block, count=1)
            assert n == 1, abbr
    block = re.sub(r'\s*<param index="(1[89]|2\d|3\d|4\d|5[01])" [^>]*/>', "", block)       # no stale extras
    extra = "".join(param_xml(i, values.get(PARAMS[i][1], PARAMS[i][5])) for i in sorted(PARAMS))
    block = block.replace("      </static_params>", extra + "      </static_params>", 1)
    text = re.sub(r'(<glottis_model type="[^"]+" selected=")\d(")', r"\g<1>0\2", text)
    return text[:m.end()] + block + text[m.end():]


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    for name, v in CANDIDATES.items():
        unknown = set(v) - set(KEY) - set(BASE)
        assert not unknown, unknown
        (out / f"{name}.speaker").write_text(make(v))
        print(out / f"{name}.speaker")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "build/speakers/high-level")
