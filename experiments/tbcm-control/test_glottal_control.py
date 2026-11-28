"""Checks of glottal_control (numpy only):  python -m pytest test_glottal_control.py  or  python test_glottal_control.py"""
import math
import glottal_control as gc

GES = """<gestural_score>
  <gesture_sequence type="glottal-shape-gestures" unit="">
    <gesture value="voiceless-plosive" slope="0.000000" duration_s="0.100000" time_constant_s="0.010000" neutral="0" /><gesture value="modal" slope="0.000000" duration_s="0.600000" time_constant_s="0.010000" neutral="0" /></gesture_sequence>
  <gesture_sequence type="f0-gestures" unit="st">
    <gesture value="%.6f" slope="%.6f" duration_s="0.700000" time_constant_s="0.005000" neutral="0" /></gesture_sequence>
  <gesture_sequence type="lung-pressure-gestures" unit="dPa">
    <gesture value="0.000000" slope="0.000000" duration_s="0.050000" time_constant_s="0.020000" neutral="0" /><gesture value="8000.000000" slope="0.000000" duration_s="0.650000" time_constant_s="0.010000" neutral="0" /></gesture_sequence>
</gestural_score>""" % (12 * math.log2(200), (12 * math.log2(450) - 12 * math.log2(200)) / .7)


def total(gs):
    return sum(g[2] for g in gs)


def test_lengths_and_off():
    s = gc.read_ges(GES)
    for name, p in gc.CANDIDATES.items():
        o = gc.control(s, p)
        for t in s:
            assert abs(total(o[t]) - total(s[t])) < 1e-4, (name, t)
    assert gc.control(s, gc.CANDIDATES["off"]) == s


def test_pressure_and_register():
    s = gc.read_ges(GES)
    o = gc.control(s, {})
    ps = [float(g[0]) for g in o["lung-pressure-gestures"]]
    assert ps[0] == 0.0 and max(ps) > 8000 * (400 / 220) ** 1.5 * .9      # rises with F0, onset ramp kept
    names = [g[0] for g in o["glottal-shape-gestures"]]
    assert names[0] == "voiceless-plosive" and names[1] == "modal" and names[-1] == "modal-ta600"
    assert all(n == "modal" or n.startswith("modal-ta") for n in names[1:])


def test_roundtrip():
    s = gc.read_ges(GES)
    o = gc.control(s, {})
    assert gc.read_ges(gc.write_ges(GES, o)) == o


if __name__ == "__main__":
    test_lengths_and_off(); test_pressure_and_register(); test_roundtrip(); print("ok")
