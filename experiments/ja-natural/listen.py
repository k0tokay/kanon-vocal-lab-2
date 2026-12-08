"""The listening page: ja-1.1.4 against each allophone rule and all proposed, and the F0 rules.

    build-mac/py.sh experiments/ja-natural/listen.py        -> out/listen.html (+ out/listen/*.wav)

Per sentence only the rules that change its segments get a row. Numbers: results/*.json if present.
"""
from __future__ import annotations

import html
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import render as R          # noqa: E402
import allophones as A      # noqa: E402
import f0_rules as F        # noqa: E402

sys.path.insert(0, str(R.ROOT / "experiments/world-decomposition"))
from common import SENTENCES  # noqa: E402

RULES = {
    "g=fric [ɣ]": {"g": "fric"}, "g=nasal [ŋ]": {"g": "nasal"}, "b=fric [β]": {"b": "fric"},
    "z_affricate [dz]": {"z_affricate": True}, "N_place [Ṽ]": {"N_place": True},
    "N_place+M [ɰ̃]": {"N_place": True, "N_vowel": "M"},
    "N_final [ɯ̃]": {"N_final": "nasal-vowel"}, "r_initial": {"r_initial": True}, "h_voiced [ɦ]": {"h_voiced": True},
}
OWN = {  # our own sentences, one or two rules each
    "g": "鏡の中で、長い影が揺れていた。",
    "z": "残念ながら、象は全部ずっと座っていた。",
    "N": "本当に、恋愛と散歩と新幹線の話をした。",
    "r": "ラジオから、リンゴの歌が流れる。",
    "h": "ひとりで冬の海辺を歩いた。",
    "b": "夕べ、カバンを並べた。",
}
F0_SET = ["はい。", "うん。", "ありがとう。", "そうですか？", "本当に？", "明日は雨が降るらしいよ。",
          "え、そうなの？それ、誰から聞いたの？", "それで、どうしたの？"]


def label(b):
    return " ".join(s.name + (f"/{s.tag}" if s.tag else "") for s in b["segments"] if s.name)


def wav(name, b):
    p = HERE / "out/listen" / f"{name}.wav"
    R.write_wav(p, *R.synth(b))
    return f"listen/{name}.wav"


def row(title, src, seg, diff=None):
    s = html.escape(seg)
    if diff is not None:
        s = " ".join(f"<b>{html.escape(w)}</b>" if w != d else html.escape(w)
                     for w, d in zip(seg.split(), diff.split())) if len(seg.split()) == len(diff.split()) else s
    return f"<tr><td>{html.escape(title)}</td><td><audio controls preload=none src='{src}'></audio></td><td class=seg>{s}</td></tr>"


def main():
    model, why = R.speak.load_model()
    parts = ["<h2>条件異音（話者 noygmae-a-v1-0-0、F0 は学習 F0、規則 ja-1.1.4 に1つずつ足す）</h2>"]
    texts = {f"va{u}": t for u, t in SENTENCES.items()} | {f"own-{k}": t for k, t in OWN.items()}
    for key, text in texts.items():
        base = R.build(text, {})
        bl = label(base)
        rows = [row("ja-1.1.4", wav(f"{key}-base", base), bl)]
        for name, allo in RULES.items():
            b = R.build(text, allo)
            if label(b) != bl:
                rows.append(row(name, wav(f"{key}-{name.split()[0].replace('+', '-')}", b), label(b), bl))
        b = R.build(text, A.ALLO)
        rows.append(row("提案（全部）", wav(f"{key}-proposed", b), label(b), bl))
        parts.append(f"<h3>{html.escape(key)}：{html.escape(text)}</h3><table>{''.join(rows)}</table>")
    parts.append("<h2>F0 の句末規則（疑問の上昇、短い文の振れ幅）。条件異音は提案のもの</h2>")
    off = F.F0_RULES | {"question": False, "short": False}
    for i, text in enumerate(F0_SET):
        rows = []
        for name, p in (("学習 F0 そのまま", off), ("＋句末規則", F.F0_RULES)):
            b = R.build(text, A.ALLO, f0_fn=lambda u, s, g, p=p: F.learned_f0(text, u, s, g, model, p), lengthen=p)
            rows.append(row(name, wav(f"f0-{i}-{'on' if p is F.F0_RULES else 'off'}", b), label(b)))
        parts.append(f"<h3>{html.escape(text)}</h3><table>{''.join(rows)}</table>")
    res = HERE / "results/compare-allo.json"
    if res.exists():
        parts.append("<p>数値は README（results/compare-allo.json）。</p>")
    page = ("<!doctype html><meta charset=utf-8><title>ja-natural 聴き比べ</title>"
            "<style>body{font-family:sans-serif;margin:16px;max-width:1100px}td{padding:2px 8px;vertical-align:middle}"
            ".seg{font-family:monospace;font-size:12px}b{color:#c40}</style>"
            "<h1>日本語の条件異音と句末の F0</h1><p>太字＝ja-1.1.4 から変わった分節。"
            "分節名は VTL の SAMPA、/ の後はタグ（fric-g＝[ɣ]、nasal-vowel＝鼻母音、tap-firm、h-voiced）。</p>"
            + "".join(parts))
    (HERE / "out/listen.html").write_text(page, encoding="utf-8")
    print(HERE / "out/listen.html")


if __name__ == "__main__":
    main()
