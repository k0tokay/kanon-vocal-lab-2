"""noygmae-b v1.1.0: the high-level body-cover glottis with the register parameters of the L2 design
(local notes, 2026-12-04): a chest point, a falsetto point reached by the register rises, and a lung
pressure that follows F0.

    python3 make_noygmae_b.py   -> speakers/noygmae-b/noygmae-b-v1-1-0.speaker

From noygmae-b v1.0.0 chest-keep-3 (not the manual edit):
- modal shape = P3: LCA .65, IA .684, PCA 0, TA .40, 800 Pa.
- pressure 800 Pa x (F0 / 228 Hz)^1.3 (= 900 Pa x (F0/250)^1.3, about 1.3 x the pressure where the
  voice stops), ratio .4 to 3.
- falsetto (the upper register) = TA + .30, LCA + .10 (TA .70, LCA .75): falsetto on /a/ /i/ /u/ from
  200 to 450 Hz (sweep, 2026-12-05; /a/ breaks near 400 Hz; above 450 Hz the voice stops).
  The falsetto is taken on the high-TA side (the user's sense of the muscles, as in space.chestness).
- break 300 Hz (the user's /a/ glide), width 1 st, hysteresis 2 st, time constant 20 ms.
- PCA and pressure rise 0 (the new parameters 52, 53; for tuning by ear).
"""
import re
from pathlib import Path
import make_high_level as H

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "speakers/noygmae-b/noygmae-b-v1-0-0-chest-keep-3.speaker"
DST = ROOT / "speakers/noygmae-b/noygmae-b-v1-1-0.speaker"
MODAL = {2: .65, 3: .684, 4: 0.0, 6: .40, 1: 8000.0}           # control_param index -> value
STATIC = dict(pressure_f0_exponent=1.3, pressure_reference_f0=228.0, pressure_min_ratio=.4,
              pressure_max_ratio=3.0, register_ta_rise=.30, register_break_f0=300.0, register_width=1.0,
              register_hysteresis=2.0, register_time_constant=.02, register_lca_rise=.10, register_ia_rise=0.0,
              register_pca_rise=0.0, register_pressure_rise=0.0)


def main():
    text = SRC.read_text()
    m = re.search(rf'<glottis_model type="{H.TYPE}".*?</glottis_model>', text, re.S)
    block = m.group(0)
    s = re.search(r'<shape name="modal">.*?</shape>', block, re.S)
    shape = s.group(0)
    for k, v in MODAL.items():
        shape = re.sub(rf'(<control_param index="{k}" value=")[^"]*(")', rf"\g<1>{v:.6f}\2", shape)
    block = block[:s.start()] + shape + block[s.end():]
    for abbr, v in STATIC.items():
        i = H.KEY[abbr]
        pat = rf'<param index="{i}" [^>]*/>\n'
        if re.search(pat, block):
            block = re.sub(rf'(<param index="{i}" [^>]*value=")[^"]*(")', rf"\g<1>{v:.6f}\2", block)
        else:                                   # a parameter the old file does not have: add it at the end
            end = block.index("</static_params>")
            line_start = block.rfind("\n", 0, end) + 1
            block = block[:line_start] + H.param_xml(i, v) + block[line_start:]
    DST.write_text(text[:m.start()] + block + text[m.end():])
    print(DST)


if __name__ == "__main__":
    main()
