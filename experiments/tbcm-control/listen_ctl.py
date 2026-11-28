"""Listening page for the pressure and register control: glides and sentences.

    ./run.sh listen_ctl.py      -> results/listen-ctl.html (AAC embedded; needs reg_eval.py and ctl_eval.py logs)
"""
from pathlib import Path
import numpy as np
import diag, flips, listen

HERE = Path(__file__).resolve().parent
GLIDES = [("modal-k0", "v1.4.1 そのまま(肺圧一定，TA .455)"),
          ("modal", "肺圧 ∝ F0^1.5 のみ"),
          ("chest-keep", "肺圧 ＋ 地声を保つ(330 Hz から TA .455 → .60)"),
          ("chest-hold", "肺圧 ＋ 地声を保つ・弱め(380 Hz から TA → .55)"),
          ("falsetto", "参考：裏声へ(330 Hz から TA → .15)")]
SENT = [("base", "v1.4.1 そのまま"), ("k1.5", "肺圧 ∝ F0^1.5"),
        ("k1.5-chestkeep", "肺圧 ＋ 地声を保つ"), ("k1.5-chesthold", "肺圧 ＋ 地声を保つ・弱め")]


def main():
    h = [f'<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
         f'<title>TBCM 声区の制御</title><style>{listen.CSS}</style></head><body><h1>嘉音 TBCM：肺圧と声区の制御</h1>'
         '<p>すべて合成です(v1.4.1-register ＋ TA の段)．採否は聴いて決めてください．文は音量をそろえています．'
         'グライドは 150 → 480 Hz → 150 Hz を 3 秒で往復し，1 本ごとに音量をそろえています．</p>']
    h.append('<h2>グライド</h2><div class="w"><table><thead><tr><th></th><th>/a/</th><th>/i/</th></tr></thead><tbody>')
    for n, label in GLIDES:
        cells = [listen.audio(diag.load(diag.OUT / f"reg-{n}" / f"glide-{v}-150-480.f32")["audio"]) for v in ("a", "i")]
        h.append(f"<tr><th>{label}<small>{n}</small></th>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
    h.append("</tbody></table></div>")
    for sh, title in (("", "文(学習 F0)"), ("+5st", "文，F0 を 5 半音上げたもの(高い声の試験)")):
        h.append(f'<h2>{title}</h2><div class="w"><table><thead><tr><th></th>' +
                 "".join(f"<th>{t}</th>" for t in flips.MORE.values()) + "</tr></thead><tbody>")
        for n, label in SENT:
            d = diag.OUT / "ctl" / f"{n}{sh}"
            cells = [listen.audio(diag.load(d / f"{k}.f32")["audio"]) for k in flips.MORE]
            h.append(f"<tr><th>{label}<small>{n}{sh}</small></th>" + "".join(f"<td>{c}</td>" for c in cells) + "</tr>")
        h.append("</tbody></table></div>")
    h.append('<p><small>作り方は experiments/tbcm-control/README.md の「肺圧と声区の制御」．</small></p></body></html>')
    (HERE / "results/listen-ctl.html").write_text("\n".join(h))


if __name__ == "__main__":
    main()
