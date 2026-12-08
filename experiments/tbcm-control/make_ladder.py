"""Add the register shapes of glottal_control to a speaker: copies of "modal" with only TA
changed, named modal-ta010 .. modal-ta800 (steps of .05).

    ./run.sh make_ladder.py in.speaker out.speaker
"""
import re, sys
from pathlib import Path
import variants


def main(src, dst, tas=tuple(round(.05 * k, 2) for k in range(2, 17))):
    t = Path(src).read_text()
    i, j = variants.tbcm_block(t)
    b = t[i:j]
    m = re.search(r'(<shape name="modal">)(.*?)(</shape>)', b, re.S)
    body = m.group(2)
    new = ""
    for ta in tas:
        name = f"modal-ta{int(round(1000 * ta)):03d}"
        if f'<shape name="{name}">' in b:
            continue
        nb = re.sub(r'(<control_param index="%d" value=")[-\d.]+(")' % variants.IDX["ta"], r'\g<1>%.6f\g<2>' % ta, body)
        new += f'<shape name="{name}">{nb}</shape>\n'
    k = b.rindex("</shape>") + len("</shape>")
    b = b[:k] + "\n" + new.rstrip("\n") + b[k:]
    Path(dst).write_text(t[:i] + b + t[j:])


if __name__ == "__main__":
    main(*sys.argv[1:3])
