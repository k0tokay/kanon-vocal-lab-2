"""Speaking: the port gives the same `.seg` and score as the experiment's scripts
(run here, in the same environment: pyopenjtalk's accents change between
versions); talk operations and undo; overrides that follow their segments; the
`.talk.json` round trip; the rules of ja-1.2.0 (all off = ja-1.1.4, each one acting)."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from app_core import speak, xmltree
from app_core.project import Project
from app_core.score import SEQUENCES, Score, starts
from app_core.server import SCORE, handle
from app_core.vtl import backend

from .common import KANON, REPO, needs_vtl

SCRIPTS = REPO / "experiments" / "japanese-accent"
TEXTS = [
    "コーヒーを飲みながら、本を読むのが好きです。",
    "きょうは、ふつうの日です。",          # devoiced vowels, fu, kyo
    "ちょっと待って、しんぶんを取ってきます。",  # geminates, moraic nasals
    "雨が降りそうなので、傘を持っていこう。",
]
HAS_MODEL = speak.load_model()[0] is not None


def scripts():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    import accent
    import accent_f0
    return accent, accent_f0


def original_seg(text: str, learned: bool) -> tuple[str, list]:
    """What accent.render writes (the part before synthesis)."""
    accent, accent_f0 = scripts()
    units = accent.parse(text)
    segments, spans = accent.to_segments(units, rate=1.0, japanese=True, palatal_i=False, devoice="keep")
    p = accent.Fujisaki()
    phrases, accents = accent.commands(units, spans, p)
    import numpy as np
    for s in segments:
        s.f0 = list(accent.f0_curve(np.array([s.t0 + r * s.duration for r in (.2, .5, .8)]), phrases, accents, p))
    if learned:
        accent_f0.apply(accent_f0.load(speak.model_path()), units, spans, segments, 218.0)
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "x.seg"
        accent.write_seg(segments, out)
        return out.read_text(), segments


def sentence(text: str, **settings) -> dict:
    s = speak.new_sentence("s1", text)
    s["settings"].update(settings)
    return s


class SameAsScripts(unittest.TestCase):
    def test_seg_rules(self):
        for text in TEXTS:
            with self.subTest(text=text):
                want, _ = original_seg(text, learned=False)
                self.assertEqual(speak.intermediate(sentence(text, f0="rule", rules="ja-1.1.4")).seg_text, want)

    @unittest.skipUnless(HAS_MODEL, "no F0 model (VTL_F0_MODEL)")
    def test_seg_learned(self):
        for text in TEXTS:
            with self.subTest(text=text):
                want, _ = original_seg(text, learned=True)
                i = speak.intermediate(sentence(text, rules="ja-1.1.4"))
                self.assertEqual(i.source, "learned")
                self.assertEqual(i.seg_text, want)

    @needs_vtl
    def test_patched_score(self):
        accent, _ = scripts()
        p = Project()
        p.open_speaker(KANON, "kanon")
        sp = p.speakers["kanon"]
        for text in TEXTS[:3]:
            with self.subTest(text=text):
                seg, segments = original_seg(text, learned=False)
                ges = backend().segments_to_score(sp, seg)
                with tempfile.TemporaryDirectory() as d:
                    path = Path(d) / "x.ges"
                    path.write_text(ges)
                    accent.patch_score(path, segments)
                    want = Score(xmltree.parse(path.read_text())).sequences
                g = speak.Generator().generate(sentence(text, f0="rule", rules="ja-1.1.4"), sp)
                for info in SEQUENCES:
                    a, b = want[info.type], g.base[info.type]
                    self.assertEqual([x[0] for x in a], [x[0] for x in b], info.type)
                    for x, y in zip(a, b):
                        self.assertAlmostEqual(x[2], y[2], places=5)
                        self.assertEqual((x[1], x[3], x[4]), (y[1], y[3], y[4]))


class Rules120(unittest.TestCase):
    """ja-1.2.0 (experiments/ja-natural, dbd51ed): with every rule off it is ja-1.1.4;
    each of the four rules changes what it should and nothing else."""

    TEXTS = ["三時に銀座で会いましょう。", "しんぶんを、ひんやりした部屋で読む。", "ねえ、それ本当なの？", "はい。",
             "ざっと見て、かぜが強い。"]

    def inter(self, text, only=None, **settings):
        """ja-1.2.0 with only the switches in `only` on (None: as adopted)."""
        rules = speak.JA_RULES["ja-1.2.0"] if only is None else speak.JA_RULES_OFF | {k: True for k in only}
        with mock.patch.dict(speak.JA_RULES, {"ja-1.2.0": rules}):
            return speak.intermediate(sentence(text, rules="ja-1.2.0", **settings))

    def test_default_for_new_sentences(self):
        self.assertEqual(speak.new_sentence("s1", "あ")["settings"]["rules"], "ja-1.2.0")

    def test_all_off_is_114(self):
        for text in self.TEXTS + TEXTS:
            for f0 in ("rule", "learned"):
                with self.subTest(text=text, f0=f0):
                    want = speak.intermediate(sentence(text, f0=f0, rules="ja-1.1.4")).seg_text
                    self.assertEqual(self.inter(text, only=(), f0=f0).seg_text, want)

    def test_z_affricate(self):
        names = lambda i: [s.name for s in i.segments]  # noqa: E731
        off, on = self.inter(self.TEXTS[0], only=()), self.inter(self.TEXTS[0], only=("z_affricate",))
        k = names(off).index("z")  # ぎんざ: z after ん
        self.assertEqual(names(on)[k:k + 2], ["d", "z"])
        self.assertAlmostEqual(on.segments[k].duration, 0.4 * off.segments[k].duration)
        self.assertAlmostEqual(on.duration, off.duration)
        # after a pause (ざっと) too; after a vowel (かぜ) not
        i = self.inter(self.TEXTS[4], only=("z_affricate",))
        self.assertEqual([x for x in names(i) if x][:2], ["d", "z"])
        self.assertEqual(names(i).count("z"), 2)
        self.assertEqual(names(i).count("d"), 1)

    def test_nasal_vowel(self):
        off, on = self.inter(self.TEXTS[1], only=()), self.inter(self.TEXTS[1], only=("N_nasal_vowel",))
        diff = [(a.name, b.name, b.tag) for a, b in zip(off.segments, on.segments) if a.name != b.name]
        # しんぶんを: ん before ぶ stays m; ん before を (a vowel) and before や (y) become nasal vowels
        self.assertEqual(diff, [("N", "M", "nasal-vowel"), ("N", "M", "nasal-vowel")])
        self.assertIn(("m", ""), [(s.name, s.tag) for s in on.segments])
        patched = speak.patch_score({"glottal-shape-gestures": (), "lip-gestures": (),
                                     "velic-gestures": (("0.000000", 0.0, 3.0, 0.012, 0),)}, on.segments)
        self.assertIn("0.300000", [g[0] for g in patched["velic-gestures"]])

    def test_question(self):
        text = self.TEXTS[2]
        off, on = self.inter(text, only=(), f0="rule"), self.inter(text, only=("question",), f0="rule")
        last = [s for s in off.segments if s.name][-1]
        self.assertEqual(last.name, "o")  # の
        mora = off.spans[-2][1] - off.spans[-2][0]
        self.assertAlmostEqual(on.duration - off.duration, 0.55 * mora, places=6)
        if HAS_MODEL:
            i = self.inter(text, only=("question",))
            v = [s for s in i.segments if s.name][-1]
            a, b = i.spans[-2]
            centre = v.t0 + (b - v.t0) * 0.5
            rise = 12 * np.log2(i.f0(np.array([b - .01]))[0] / i.f0(np.array([centre]))[0])
            self.assertGreater(rise, 3.0)
            # flat until 65 % of the vowel of の
            t65 = v.t0 + 0.6 * (b - v.t0)
            self.assertLess(abs(12 * np.log2(i.f0(np.array([t65]))[0] / i.f0(np.array([v.t0 + .25 * (b - v.t0)]))[0])), 1.0)
        # a statement is not touched
        self.assertEqual(self.inter(self.TEXTS[0], only=("question",)).seg_text, self.inter(self.TEXTS[0], only=()).seg_text)

    @unittest.skipUnless(HAS_MODEL, "no F0 model (VTL_F0_MODEL)")
    def test_short_range(self):
        def sd(i):
            st = 12 * np.log2(i.f0(np.array([t for _, t in i.points])))
            return st.std()
        text = self.TEXTS[3]
        off, on = self.inter(text, only=()), self.inter(text, only=("short",))
        self.assertGreater(sd(on), sd(off) * 1.2)
        self.assertGreaterEqual(sd(on), 2.4)
        long = TEXTS[0]
        self.assertGreaterEqual(sum(isinstance(u, speak.Mora) for u in speak.parse_cached(long)), 20)
        self.assertEqual(self.inter(long, only=("short",)).seg_text, self.inter(long, only=()).seg_text)

    def test_saved_sentences_keep_their_rules(self):
        t = speak.Talk({"sentences": [
            {"id": "a", "text": "あ", "settings": {"f0": "rule"}},  # saved before ja-1.2.0
            {"id": "b", "text": "あ", "settings": {"rules": "ja-1.1.4"}},
            {"id": "c", "text": "あ", "settings": {"rules": "ja-1.2.0"}}]})
        self.assertEqual([t.sentences[k]["settings"]["rules"] for k in "abc"], ["ja-1.1.4", "ja-1.1.4", "ja-1.2.0"])


class Edits(unittest.TestCase):
    TEXT = TEXTS[0]

    def test_defaults_change_nothing(self):
        a = speak.intermediate(sentence(self.TEXT, f0="rule"))
        b = speak.intermediate(sentence(self.TEXT, f0="rule", mean=None, range=1.0) | {"pitch": {}, "lengths": {}})
        self.assertEqual(a.seg_text, b.seg_text)
        self.assertEqual(a.edited, {"accent": False, "lengths": set(), "pitch": set()})

    def test_lengths(self):
        s = sentence(self.TEXT, f0="rule")
        a = speak.intermediate(s)
        k = 3
        s["lengths"] = {f"{k}:{a.segments[k].name}": 0.2}
        b = speak.intermediate(s)
        self.assertAlmostEqual(b.segments[k].duration, 0.2)
        self.assertAlmostEqual(b.duration - a.duration, 0.2 - a.segments[k].duration)
        self.assertEqual(b.edited["lengths"], {k})
        s["lengths"] = {f"{k}:zz": 0.2}  # not that phoneme: ignored
        self.assertEqual(speak.intermediate(s).seg_text, a.seg_text)

    def test_pitch(self):
        s = sentence(self.TEXT, f0="rule")
        a = speak.intermediate(s)
        k, t = a.points[2]
        moras = [u for u in a.units if isinstance(u, speak.Mora)]
        s["pitch"] = {f"{k}:{speak.mora_key(moras[k])}": 12.0}
        b = speak.intermediate(s)
        self.assertAlmostEqual(float(b.f0(t)) / float(a.f0(t)), 2.0, places=5)
        t0 = a.points[0][1]
        self.assertAlmostEqual(float(b.f0(t0)), float(a.f0(t0)), places=5)

    def test_mean_and_range(self):
        s = sentence(self.TEXT, f0="rule", mean=200.0, range=0.0)
        b = speak.intermediate(s)
        for _, t in b.points:
            self.assertAlmostEqual(float(b.f0(t)), 200.0, places=4)

    def test_no_model_falls_back(self):
        import os
        old = os.environ.get("VTL_F0_MODEL")
        os.environ["VTL_F0_MODEL"] = "/nonexistent/f0-model.pkl"
        try:
            i = speak.intermediate(sentence(self.TEXT))
            self.assertEqual(i.source, "rule")
            self.assertIn("no model", i.why)
        finally:
            if old is None:
                del os.environ["VTL_F0_MODEL"]
            else:
                os.environ["VTL_F0_MODEL"] = old


@needs_vtl
class TalkOps(unittest.TestCase):
    def setUp(self):
        self.p = Project()
        self.p.open_speaker(KANON, "kanon")
        self.t = self.p.new_talk(TEXTS[0])
        self.s = self.p.talks[self.t].order[0]

    def op(self, name, **args):
        return self.p.call(name, {"talk": self.t, **args})

    def sent(self, sid=None):
        return self.p.talks[self.t].sentences[sid or self.s]

    def undo_all(self):
        while self.p.undo():
            pass

    def test_sentences_and_undo(self):
        before = json.dumps(self.p.talks[self.t].to_json(), sort_keys=True)
        b = self.op("talk.add_sentence", text=TEXTS[1], after=self.s)
        c = self.op("talk.add_sentence", text=TEXTS[2])
        self.assertEqual(self.p.talks[self.t].order, [self.s, b, c])
        self.op("talk.move_sentence", sentence=c, index=0)
        self.assertEqual(self.p.talks[self.t].order, [c, self.s, b])
        self.op("talk.set_text", sentence=b, text=TEXTS[3])
        self.op("talk.delete_sentence", sentence=self.s)
        self.assertEqual(self.p.talks[self.t].order, [c, b])
        self.assertEqual(self.sent(b)["text"], TEXTS[3])
        self.undo_all()
        self.assertEqual(json.dumps(self.p.talks[self.t].to_json(), sort_keys=True), before)

    def test_drag_is_one_step(self):
        n = len(self.p.history.done)
        for v in (1.0, 2.0, 3.0):
            self.p.call("talk.set_pitch", {"talk": self.t, "sentence": self.s, "mora": 4, "value": v}, drag="d1")
        self.p.end_drag("d1")
        segs = speak.intermediate(self.sent()).segments
        for x in (0.30, 0.32, 0.35):
            self.p.call("talk.set_boundary", {"talk": self.t, "sentence": self.s, "index": 5,
                                              "time": segs[5].t0 + x * 0.2}, drag="d2")
        self.p.end_drag("d2")
        self.assertEqual(len(self.p.history.done), n + 2)
        self.assertEqual(len(self.sent()["lengths"]), 2)
        self.p.undo()
        self.assertEqual(self.sent()["lengths"], {})
        self.p.undo()
        self.assertEqual(self.sent()["pitch"], {})

    def test_accent(self):
        i = speak.intermediate(self.sent())
        ph = speak.phrases_of(i.units)
        first = ph[1][0]
        self.op("talk.set_accent", sentence=self.s, phrase=first, type=0)
        self.assertEqual(speak.phrases_of(speak.intermediate(self.sent()).units)[1], [first, 0])
        cut = ph[1][0] + 1
        self.assertTrue(self.op("talk.toggle_cut", sentence=self.s, mora=cut))
        self.assertIn(cut, [x[0] for x in speak.phrases_of(speak.intermediate(self.sent()).units)])
        self.assertFalse(self.op("talk.toggle_cut", sentence=self.s, mora=cut))
        with self.assertRaises(ValueError):
            self.op("talk.toggle_cut", sentence=self.s, mora=0)
        self.undo_all()
        self.assertIsNone(self.sent()["accent"])

    def test_text_change_moves_edits(self):
        i = speak.intermediate(self.sent())
        moras = [u for u in i.units if isinstance(u, speak.Mora)]
        k = len(moras) - 2  # near the end: after the change it is somewhere else
        self.op("talk.set_pitch", sentence=self.s, mora=k, value=2.0)
        self.op("talk.set_text", sentence=self.s, text="あの" + TEXTS[0])
        (key, v), = self.sent()["pitch"].items()
        self.assertEqual(int(key.split(":")[0]), k + 2)
        self.assertEqual(v, 2.0)

    def test_settings(self):
        self.op("talk.set_setting", sentence=self.s, key="rate", value=9)
        self.assertEqual(self.sent()["settings"]["rate"], 2.0)
        with self.assertRaises(ValueError):
            self.op("talk.set_setting", sentence=self.s, key="f0", value="vibes")
        self.op("talk.reset", sentence=self.s)
        self.assertEqual(self.sent()["settings"], speak.SETTINGS)

    def test_linked_score_and_reanchoring(self):
        sc = self.p.open_talk_score(self.t, self.s)
        score = self.p.scores[sc]
        segs = speak.intermediate(self.sent()).segments
        velic = score.sequences["velic-gestures"]
        st = starts(velic)
        k = next(j for j, g in enumerate(velic) if g[0] == "0.000000" and j > 0)
        self.p.call("gesture.set", {"score": sc, "sequence": "velic-gestures", "index": k, "value": 0.7})
        edited = score.sequences["velic-gestures"]
        ovs = self.sent()["overrides"]
        self.assertEqual(len(ovs), 1)
        self.assertEqual(ovs[0]["seq"], "velic-gestures")
        t_mid = st[k] + velic[k][2] / 2
        # longer phonemes before the edit: the edited gesture moves with its segments
        j = speak.anchor(st[k], segs)[0] - 1
        self.p.call("talk.set_boundary", {"talk": self.t, "sentence": self.s, "index": j - 1,
                                          "time": segs[j].t0 + 0.002})
        segs2 = speak.intermediate(self.sent()).segments
        shift = segs2[j].t0 - segs[j].t0
        self.assertGreater(abs(shift), 0.001)
        velic2 = score.sequences["velic-gestures"]
        st2 = starts(velic2)
        k2 = next(i for i in range(len(velic2)) if st2[i] <= t_mid + shift < st2[i] + velic2[i][2])
        self.assertEqual(velic2[k2][0], "0.700000")
        _, _, applied, detached = self.p.talk_score(self.t, self.s)
        self.assertEqual((applied, detached), ([0], []))
        # the score follows undo of the sentence, and an undo of the score edit drops the override
        self.p.undo()
        self.assertEqual(score.sequences["velic-gestures"], edited)
        self.p.undo()
        self.assertEqual(self.sent()["overrides"], [])
        self.assertEqual(score.sequences["velic-gestures"], velic)

    def test_detached_override(self):
        sc = self.p.open_talk_score(self.t, self.s)
        score = self.p.scores[sc]
        lip = score.sequences["lip-gestures"]
        k = len(lip) - 2
        self.p.call("gesture.set", {"score": sc, "sequence": "lip-gestures", "index": k, "time_constant": 0.033})
        self.assertEqual(len(self.sent()["overrides"]), 1)
        self.op("talk.set_text", sentence=self.s, text="コーヒーを飲みます。")  # the end is gone
        _, _, applied, detached = self.p.talk_score(self.t, self.s)
        self.assertEqual((applied, detached), ([], [0]))
        # a detached override stays (listed) when the score is edited again
        self.p.call("gesture.set", {"score": sc, "sequence": "velic-gestures", "index": 1, "value": 0.2})
        ovs = self.sent()["overrides"]
        self.assertEqual(len(ovs), 2)
        _, _, applied, detached = self.p.talk_score(self.t, self.s)
        self.assertEqual(len(applied), 1)
        self.assertEqual(len(detached), 1)
        self.op("talk.drop_override", sentence=self.s, index=ovs.index(next(o for o in ovs if o["seq"] == "lip-gestures")))
        self.assertEqual(len(self.sent()["overrides"]), 1)

    def test_drag_makes_the_score_once(self):
        """Dragging a pitch point or a phoneme edge with the sentence's score open: no
        score is made while it moves, one when it ends."""
        sc = self.p.open_talk_score(self.t, self.s)
        b = backend()
        calls = []
        orig = b.segments_to_score
        b.segments_to_score = lambda *a, **k: (calls.append(1), orig(*a, **k))[1]
        try:
            segs = speak.intermediate(self.sent()).segments
            for name, args in (("talk.set_pitch", [{"mora": 4, "value": v} for v in (1.0, 2.0, 3.0, 4.0)]),
                               ("talk.set_boundary", [{"index": 5, "time": segs[5].t0 + x}
                                                      for x in (0.06, 0.07, 0.08, 0.09)])):
                with self.subTest(op=name):
                    calls.clear()
                    before = self.p.scores[sc].sequences
                    for a in args:
                        self.p.call(name, {"talk": self.t, "sentence": self.s, **a}, drag=name)
                    self.assertEqual(len(calls), 0)
                    self.assertEqual(self.p.scores[sc].sequences, before)  # not made again yet
                    self.p.end_drag(name)
                    self.assertEqual(len(calls), 1)
                    text, _, _, _ = self.p.talk_score(self.t, self.s)
                    self.assertEqual(self.p.scores[sc].text(), Score(xmltree.parse(text)).text())
        finally:
            b.segments_to_score = orig
        # undo follows: the score is the sentence's again
        self.p.undo()
        text, _, _, _ = self.p.talk_score(self.t, self.s)
        self.assertEqual(self.p.scores[sc].sequences, Score(xmltree.parse(text)).sequences)

    def test_server_requests(self):
        v = handle(self.p, {"kind": "talk_view", "talk": self.t, "sentence": self.s})
        self.assertGreater(len(v["segments"]), 10)
        self.assertEqual(len(v["moras"]), sum(isinstance(u, speak.Mora) for u in speak.parse_cached(TEXTS[0])))
        self.assertIn(v["f0"]["source"], ("learned", "rule"))
        r = SCORE.sound(self.p, {"talk": self.t, "sentence": self.s})[1]
        self.assertGreater(r["duration"], 2.0)
        self.assertIn("key", r)


class Files(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.d)

    def test_round_trip(self):
        p = Project()
        t = p.new_talk(TEXTS[0])
        s = p.talks[t].order[0]
        p.call("talk.set_pitch", {"talk": t, "sentence": s, "mora": 3, "value": 1.5})
        out = p.save_speaker(t, self.d / "kanon-lines")
        self.assertEqual(out.name, "kanon-lines.talk.json")
        self.assertTrue((self.d / "kanon-lines.talk.meta.json").exists())
        self.assertFalse(p.is_modified(t))
        q = Project()
        t2 = q.open_talk(out)
        self.assertEqual(t2, "kanon-lines")
        self.assertEqual(q.talks[t2].sentences, p.talks[t].sentences)
        self.assertEqual(q.talks[t2].text(), out.read_text())


if __name__ == "__main__":
    unittest.main()
