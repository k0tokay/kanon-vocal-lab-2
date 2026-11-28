"""Glottis control in the generation settings: off leaves the generated score as it
was (byte for byte), the lung pressure following the F0 (k = 1, 2; the length kept,
steps of 20 ms, the value p0 (F0/ref)^k), the hook for `.ges` -> `.ges` controls,
the settings' checks, and a compare of one speaker under two settings."""

import shutil
import tempfile
import unittest
from pathlib import Path

from app_core import glottis_control as gc
from app_core import speak, xmltree
from app_core.project import Project
from app_core.score import Score
from app_core.server import handle

from .common import KANON, needs_vtl

TEXT = "コーヒーを飲みながら、本を読むのが好きです。"


def sentence(**settings):
    s = speak.new_sentence("s1", TEXT)
    s["settings"] |= settings
    return s


def total(seq) -> float:
    return sum(g[2] for g in seq)


@needs_vtl
class ControlTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = Project()
        p.open_speaker(KANON, "kanon")
        cls.sp = p.speakers["kanon"]
        cls.off = speak.GENERATOR.final(sentence(), cls.sp)[0]

    def score(self, **settings) -> Score:
        return Score(xmltree.parse(speak.GENERATOR.final(sentence(**settings), self.sp)[0]))

    def test_off_is_the_same_score(self):
        self.assertEqual(gc.apply(self.off, speak.settings_of(sentence())), self.off)
        # a sentence saved before these settings existed
        s = sentence()
        for k in ("pressure", "pressure_ref", "glottis"):
            del s["settings"][k]
        self.assertEqual(speak.GENERATOR.final(s, self.sp)[0], self.off)

    def test_pressure_follows_f0(self):
        base = Score(xmltree.parse(self.off))
        p0 = base.sequences["lung-pressure-gestures"]
        for mode, k in (("f0", 1.0), ("f0sq", 2.0)):
            sc = self.score(pressure=mode, pressure_ref=200.0)
            p = sc.sequences["lung-pressure-gestures"]
            self.assertGreater(len(p), len(p0))
            self.assertAlmostEqual(total(p), total(p0), places=4)
            for t in ("f0-gestures", "vowel-gestures", "glottal-shape-gestures"):
                self.assertEqual(sc.sequences[t], base.sequences[t])
            f = gc.f0_at(base.sequences["f0-gestures"])
            v0 = max(float(g[0]) for g in p0)
            t = 0.0
            for g in p:
                if g[3] == gc.STEP_TAU and float(g[0]) > 0:
                    want = v0 * (f(t + g[2] / 2) / 200.0) ** k
                    self.assertAlmostEqual(float(g[0]), min(want, 16000.0), delta=5e-4 * want)  # step times are rounded to 1 us
                t += g[2]
        a = [float(g[0]) for g in self.score(pressure="f0", pressure_ref=200.0).sequences["lung-pressure-gestures"]]
        b = [float(g[0]) for g in self.score(pressure="f0sq", pressure_ref=200.0).sequences["lung-pressure-gestures"]]
        self.assertGreater(max(b) - min(x for x in b if x > 0), max(a) - min(x for x in a if x > 0))

    def test_hook(self):
        seen = []

        def mark(text: str) -> str:
            seen.append(text)
            return text.replace('type="f0-gestures"', 'type="f0-gestures" ', 1)
        gc.register("test-mark", mark)
        self.addCleanup(gc.CONTROLS.pop, "test-mark")
        out = speak.GENERATOR.final(sentence(glottis="test-mark"), self.sp)[0]
        self.assertEqual(seen, [self.off])
        self.assertNotEqual(out, self.off)
        with self.assertRaises(ValueError):
            speak.check_setting("glottis", "nothing")


class SettingsTest(unittest.TestCase):
    def test_checks(self):
        self.assertEqual(speak.check_setting("pressure", "f0sq"), "f0sq")
        self.assertEqual(speak.check_setting("pressure_ref", 9999), 600.0)
        with self.assertRaises(ValueError):
            speak.check_setting("pressure", "f0^3")
        with self.assertRaises(KeyError):
            speak.check_setting("loudness", 1)

    def test_talk_operation(self):
        p = Project()
        p.open_speaker(KANON, "kanon")
        t = p.new_talk(TEXT)
        sid = p.talks[t].order[0]
        p.call("talk.set_setting", {"talk": t, "sentence": sid, "key": "pressure", "value": "f0"})
        self.assertEqual(p.talks[t].sentences[sid]["settings"]["pressure"], "f0")
        p.undo()
        self.assertEqual(p.talks[t].sentences[sid]["settings"]["pressure"], "off")


@needs_vtl
class CompareSettingsTest(unittest.TestCase):
    """One speaker, two conditions that differ only in a glottis setting."""

    def test_same_speaker_two_settings(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d)
        k = d / "kanon.speaker"
        shutil.copy(KANON, k)
        p = Project()
        p.open_speaker(k, "kanon")
        c = p.new_compare()
        p.call("compare.add_condition", {"compare": c, "speaker": "kanon", "settings": {"pressure": "f0sq"}})
        conds = p.compares[c].conditions
        self.assertEqual([x["speaker"] for x in conds], [conds[0]["speaker"]] * 2)
        self.assertEqual(conds[1]["settings"]["pressure"], "f0sq")
        req = {"compare": c, "sentence": "r1"}
        a = handle(p, {"kind": "compare_sound", **req, "condition": "A"})
        b = handle(p, {"kind": "compare_sound", **req, "condition": "B"})
        self.assertNotEqual(a["key"], b["key"])
        va = handle(p, {"kind": "compare_view", **req, "condition": "A"})
        vb = handle(p, {"kind": "compare_view", **req, "condition": "B"})
        self.assertEqual(va["segments"], vb["segments"])  # the same timing
        p.call("compare.set_condition", {"compare": c, "condition": "B", "key": "pressure", "value": "off"})
        self.assertEqual(handle(p, {"kind": "compare_sound", **req, "condition": "B"})["key"], a["key"])


if __name__ == "__main__":
    unittest.main()
