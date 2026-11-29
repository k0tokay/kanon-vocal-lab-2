"""Bit identity of the glottis models against another build of ges_probe.

    python3 check_identity.py OLD_PROBE [ges ...]

For v1.4.1 with each of its four glottis models selected, the new build/ges_probe and OLD_PROBE
(built from an earlier backend) must write the same bytes. The high-level body-cover glottis with
its default static parameters must also give the bytes of the body-cover glottis of the old build.
"""
import re, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPK = HERE.parents[1] / "speakers/fulkhisa-kanon/fulkhisa-kanon-v1-4-1.speaker"
NEW = HERE / "build/ges_probe"
GES = [HERE / "build/diag/learned-fulkhisa-kanon-v1-4-1" / f"{k}.ges" for k in ("tenki", "ame")]
TYPES = ["Geometric glottis 2025", "Geometric glottis 2019", "Triangular glottis", "Triangular body-cover glottis"]
HL = "High-level body-cover glottis"


def select(text, name):
    return re.sub(r'(<glottis_model type="([^"]+)" selected=")\d(")',
                  lambda m: m.group(1) + ("1" if m.group(2) == name else "0") + m.group(3), text)


def with_high_level(text):
    """Appends a copy of the body-cover glottis as the high-level one, selected, default extras."""
    m = re.search(r'    <glottis_model type="Triangular body-cover glottis".*?</glottis_model>\n', text, re.S)
    block = m.group(0).replace('type="Triangular body-cover glottis"', f'type="{HL}"')
    text = select(text, HL)
    block = block.replace('selected="0"', 'selected="1"')
    return text[:m.end()] + block + text[m.end():]


def run(probe, spk, ges, out):
    subprocess.run([str(probe), str(spk), str(ges), str(out)], check=True, capture_output=True)
    return Path(out).read_bytes()


def main(old, ges):
    base = SPK.read_text()
    ok = True
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        for g in ges:
            for t in TYPES:
                spk = d / "s.speaker"
                spk.write_text(select(base, t))
                # GG2025 gives one of two outputs from run to run (rand() in the backend):
                # identical when some run of one build equals some run of the other.
                tries = 4 if t == TYPES[0] else 1
                olds, news = set(), set()
                for _ in range(tries):
                    olds.add(run(old, spk, g, d / "a.f32"))
                    news.add(run(NEW, spk, g, d / "b.f32"))
                    if olds & news:
                        break
                a = next(iter(olds))
                same = bool(olds & news)
                ok &= same
                print(f"{g.stem:6} {t:30} {'identical' if same else 'DIFFERENT'} ({len(a)} bytes)")
            spk = d / "h.speaker"
            spk.write_text(with_high_level(base))
            tb = d / "t.speaker"
            tb.write_text(select(base, TYPES[3]))
            a, b = run(old, tb, g, d / "a.f32"), run(NEW, spk, g, d / "b.f32")
            same = a == b
            ok &= same
            print(f"{g.stem:6} {HL + ' (defaults)':30} {'identical' if same else 'DIFFERENT'} to the old body-cover glottis")
    return ok


if __name__ == "__main__":
    sys.exit(0 if main(Path(sys.argv[1]), [Path(a) for a in sys.argv[2:]] or GES) else 1)
